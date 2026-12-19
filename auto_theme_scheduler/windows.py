from __future__ import annotations

import ctypes
import time as time_module
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

import winreg

from .core import Mode
from .errors import (
    AlreadyRunningError,
    DaemonControlError,
    ThemeApplyError,
)

THEMES_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
APPS_LIGHT_VALUE = "AppsUseLightTheme"
SYSTEM_LIGHT_VALUE = "SystemUsesLightTheme"

WM_SETTINGCHANGE = 0x001A
SMTO_ABORTIFHUNG = 0x0002
HWND_BROADCAST = 0xFFFF
IMMERSIVE_COLOR_SET = "ImmersiveColorSet"

DAEMON_MUTEX_NAME = r"Local\AutoThemeSchedulerMutex"
STOP_EVENT_NAME = r"Local\AutoThemeSchedulerStop"
ERROR_ALREADY_EXISTS = 183
ERROR_FILE_NOT_FOUND = 2
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102


@dataclass(frozen=True, slots=True)
class ThemeSnapshot:
    apps_light: bool | None
    system_light: bool | None

    @property
    def mode(self) -> str:
        if self.apps_light is None and self.system_light is None:
            return "unknown"
        if self.apps_light is True and self.system_light is True:
            return "light"
        if self.apps_light is False and self.system_light is False:
            return "dark"
        return "mixed"

    def matches(self, mode: Mode) -> bool:
        expected = mode == "light"
        return self.apps_light is expected and self.system_light is expected


@dataclass(frozen=True, slots=True)
class ApplyResult:
    mode: Mode
    changed: bool
    broadcast_ok: bool
    previous: ThemeSnapshot
    after: ThemeSnapshot


class RegistryThemeStore:
    """Reads and writes the per-user Windows light/dark theme switches."""

    def __init__(
        self,
        subkey: str = THEMES_SUBKEY,
        app_value: str = APPS_LIGHT_VALUE,
        system_value: str = SYSTEM_LIGHT_VALUE,
    ) -> None:
        self._subkey = subkey
        self._app_value = app_value
        self._system_value = system_value

    def read(self) -> ThemeSnapshot:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, self._subkey, 0, winreg.KEY_READ
            ) as key:
                return ThemeSnapshot(
                    apps_light=self._read_light_value(key, self._app_value),
                    system_light=self._read_light_value(key, self._system_value),
                )
        except FileNotFoundError:
            return ThemeSnapshot(None, None)
        except OSError as exc:
            raise ThemeApplyError(
                f"cannot read theme registry {self._subkey}: {exc}"
            ) from exc

    def write(self, mode: Mode) -> None:
        value = 1 if mode == "light" else 0
        try:
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, self._subkey, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.SetValueEx(key, self._app_value, 0, winreg.REG_DWORD, value)
                winreg.SetValueEx(key, self._system_value, 0, winreg.REG_DWORD, value)
        except OSError as exc:
            raise ThemeApplyError(
                f"cannot write theme registry {self._subkey}: {exc}"
            ) from exc

    @staticmethod
    def _read_light_value(key: object, name: str) -> bool | None:
        try:
            value, _value_type = winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            return None
        if value not in (0, 1) or isinstance(value, bool):
            raise ThemeApplyError(
                f"theme registry value {name!r} is not a 0/1 DWORD: {value!r}"
            )
        return bool(value)


def broadcast_setting_change(timeout_ms: int = 1000) -> bool:
    """Tell top-level windows to re-read the immersive color settings.

    A hung window causes SendMessageTimeoutW to return 0. That is reported as
    False instead of raising: the registry change still took effect, and the
    scheduler will not retry until the registry differs again.
    """
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    send_message = user32.SendMessageTimeoutW
    send_message.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        ctypes.c_void_p,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    send_message.restype = ctypes.c_size_t

    payload = ctypes.c_wchar_p(IMMERSIVE_COLOR_SET)
    result = ctypes.c_size_t()
    sent = send_message(
        wintypes.HWND(HWND_BROADCAST),
        WM_SETTINGCHANGE,
        wintypes.WPARAM(0),
        ctypes.cast(payload, ctypes.c_void_p),
        SMTO_ABORTIFHUNG,
        timeout_ms,
        ctypes.byref(result),
    )
    return bool(sent)


def apply_theme(
    store: RegistryThemeStore,
    mode: Mode,
    broadcast: Callable[[], bool] | None = None,
) -> ApplyResult:
    before = store.read()
    if before.matches(mode):
        return ApplyResult(mode, False, True, before, before)

    store.write(mode)
    after = store.read()
    if not after.matches(mode):
        raise ThemeApplyError(
            f"theme registry did not switch to {mode} "
            f"(apps={after.apps_light!r}, system={after.system_light!r})"
        )

    broadcast_result = (broadcast or broadcast_setting_change)()
    return ApplyResult(mode, True, bool(broadcast_result), before, after)


def _kernel32() -> ctypes.WinDLL:
    return ctypes.WinDLL("kernel32", use_last_error=True)


def _create_mutex(name: str) -> tuple[int | None, int]:
    kernel32 = _kernel32()
    create_mutex = kernel32.CreateMutexW
    create_mutex.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    create_mutex.restype = wintypes.HANDLE
    handle = create_mutex(None, False, name)
    return handle, ctypes.get_last_error()


def _close_handle(handle: int) -> None:
    kernel32 = _kernel32()
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    close_handle(handle)


def is_daemon_running(name: str = DAEMON_MUTEX_NAME) -> bool:
    handle, error = _create_mutex(name)
    if not handle:
        raise DaemonControlError(
            f"cannot inspect scheduler mutex: {ctypes.WinError(error)}"
        )
    try:
        return error == ERROR_ALREADY_EXISTS
    finally:
        _close_handle(handle)


class SingleInstance:
    """Per-session mutex that keeps one scheduler process alive."""

    def __init__(self, name: str = DAEMON_MUTEX_NAME) -> None:
        self._name = name
        self._handle: int | None = None

    def __enter__(self) -> "SingleInstance":
        handle, error = _create_mutex(self._name)
        if not handle:
            raise DaemonControlError(
                f"cannot create scheduler mutex: {ctypes.WinError(error)}"
            )
        if error == ERROR_ALREADY_EXISTS:
            _close_handle(handle)
            raise AlreadyRunningError("Auto Theme Scheduler is already running.")
        self._handle = handle
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self._handle is not None:
            _close_handle(self._handle)
            self._handle = None


class StopEvent:
    """Manual-reset named event used to ask a running scheduler to exit."""

    def __init__(self, name: str = STOP_EVENT_NAME) -> None:
        self._name = name
        kernel32 = _kernel32()
        create_event = kernel32.CreateEventW
        create_event.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        create_event.restype = wintypes.HANDLE
        handle = create_event(None, True, False, name)
        if not handle:
            raise DaemonControlError(
                f"cannot create scheduler stop event: {ctypes.WinError(ctypes.get_last_error())}"
            )
        self._handle: int | None = handle

    def wait(self, timeout_seconds: float) -> bool:
        if self._handle is None:
            raise DaemonControlError("scheduler stop event is already closed")
        kernel32 = _kernel32()
        wait_for_single = kernel32.WaitForSingleObject
        wait_for_single.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        wait_for_single.restype = wintypes.DWORD

        deadline = time_module.monotonic() + max(0.0, timeout_seconds)
        while True:
            remaining = deadline - time_module.monotonic()
            if remaining <= 0:
                result = wait_for_single(self._handle, 0)
                if result == WAIT_OBJECT_0:
                    return True
                if result == WAIT_TIMEOUT:
                    return False
                raise DaemonControlError(
                    f"waiting for scheduler stop event failed: {ctypes.WinError(ctypes.get_last_error())}"
                )

            # Short slices let Python handle Ctrl+C and stop commands promptly.
            slice_ms = max(1, min(500, int(remaining * 1000)))
            result = wait_for_single(self._handle, slice_ms)
            if result == WAIT_OBJECT_0:
                return True
            if result == WAIT_TIMEOUT:
                continue
            raise DaemonControlError(
                f"waiting for scheduler stop event failed: {ctypes.WinError(ctypes.get_last_error())}"
            )

    def close(self) -> None:
        if self._handle is not None:
            _close_handle(self._handle)
            self._handle = None

    def __enter__(self) -> "StopEvent":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()


def signal_daemon_stop(name: str = STOP_EVENT_NAME) -> bool:
    kernel32 = _kernel32()
    open_event = kernel32.OpenEventW
    open_event.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    open_event.restype = wintypes.HANDLE
    handle = open_event(EVENT_MODIFY_STATE, False, name)
    if not handle:
        error = ctypes.get_last_error()
        if error == ERROR_FILE_NOT_FOUND:
            return False
        raise DaemonControlError(
            f"cannot open scheduler stop event: {ctypes.WinError(error)}"
        )

    try:
        set_event = kernel32.SetEvent
        set_event.argtypes = [wintypes.HANDLE]
        set_event.restype = wintypes.BOOL
        if not set_event(handle):
            raise DaemonControlError(
                f"cannot signal scheduler stop event: {ctypes.WinError(ctypes.get_last_error())}"
            )
    finally:
        _close_handle(handle)
    return True


def wait_for_daemon_exit(
    timeout_seconds: float = 5.0, name: str = DAEMON_MUTEX_NAME
) -> bool:
    deadline = time_module.monotonic() + max(0.0, timeout_seconds)
    while time_module.monotonic() < deadline:
        if not is_daemon_running(name):
            return True
        time_module.sleep(0.05)
    return not is_daemon_running(name)


def stop_daemon(
    *,
    timeout: float = 5.0,
    mutex_name: str = DAEMON_MUTEX_NAME,
    stop_event_name: str = STOP_EVENT_NAME,
) -> bool:
    """Signal a running scheduler and wait for its mutex to disappear.

    Returns False when no scheduler was running. Raises DaemonControlError when
    a scheduler exists but does not stop before the timeout.
    """
    if not is_daemon_running(mutex_name):
        return False

    deadline = time_module.monotonic() + max(0.0, timeout)
    signalled = False
    while time_module.monotonic() < deadline:
        if signal_daemon_stop(stop_event_name):
            signalled = True
            break
        if not is_daemon_running(mutex_name):
            return True
        time_module.sleep(0.05)

    if not signalled:
        if not is_daemon_running(mutex_name):
            return True
        raise DaemonControlError(
            "the scheduler is running but did not accept a stop signal"
        )

    remaining = max(0.0, deadline - time_module.monotonic())
    if not wait_for_daemon_exit(remaining, mutex_name):
        raise DaemonControlError(
            f"the scheduler did not stop within {timeout:g} seconds"
        )
    return True
