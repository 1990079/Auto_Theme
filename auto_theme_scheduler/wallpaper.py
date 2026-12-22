from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass, replace
from pathlib import Path

from .config import (
    SUPPORTED_BACKGROUND_EXTENSIONS,
    BackgroundConfig,
    BackgroundMode,
    ScheduleConfig,
    load_config,
    save_config,
)
from .core import Mode
from .errors import WallpaperError

SPI_GETDESKWALLPAPER = 0x0073
SPI_SETDESKWALLPAPER = 0x0014
SPIF_UPDATEINIFILE = 0x0001
SPIF_SENDWININICHANGE = 0x0002
WALLPAPER_BUFFER_CHARS = 32768


@dataclass(frozen=True, slots=True)
class WallpaperResult:
    mode: Mode
    path: str
    changed: bool
    previous: str


def resolve_background_path(path: str | os.PathLike[str]) -> str:
    """Return a validated absolute image path or raise a user-facing error."""
    raw = os.path.expanduser(os.path.expandvars(str(path).strip()))
    if not raw:
        raise WallpaperError("background image path must not be empty")
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise WallpaperError(f"background image path must be absolute: {candidate}")
    if candidate.suffix.lower() not in SUPPORTED_BACKGROUND_EXTENSIONS:
        raise WallpaperError(
            f"unsupported background image type {candidate.suffix or '(none)'}; "
            "use PNG, JPG, JPEG, or BMP"
        )
    if not candidate.is_file():
        raise WallpaperError(f"background image does not exist: {candidate}")
    return str(candidate.resolve())


def _path_key(path: str) -> str:
    if not path:
        return ""
    try:
        return os.path.normcase(str(Path(path).resolve(strict=False)))
    except OSError:
        return os.path.normcase(os.path.abspath(path))


def apply_wallpaper(
    wallpaper: "WindowsWallpaper",
    mode: Mode,
    backgrounds: BackgroundConfig,
) -> WallpaperResult | None:
    """Switch the desktop background for ``mode`` when one is configured.

    Modes without an image are deliberately left alone, so clearing one
    background does not unexpectedly restore an unrelated old wallpaper.
    """
    configured = backgrounds.for_mode(mode)
    if not configured:
        return None
    target = resolve_background_path(configured)
    previous = wallpaper.current()
    if _path_key(previous) == _path_key(target):
        return WallpaperResult(mode, target, False, previous)
    wallpaper.set(target)
    return WallpaperResult(mode, target, True, previous)


def set_mode_background(
    config_path: str | os.PathLike[str],
    mode: BackgroundMode,
    path: str | os.PathLike[str] | None,
) -> ScheduleConfig:
    """Persist one mode's background image without changing the location revision."""
    if mode not in ("light", "dark"):
        raise WallpaperError("background mode must be 'light' or 'dark'")
    config = load_config(config_path)
    raw = "" if path is None else str(path).strip()
    target = resolve_background_path(raw) if raw else ""
    updates = {"light": config.backgrounds.light, "dark": config.backgrounds.dark}
    updates[mode] = target
    updated = replace(
        config,
        backgrounds=BackgroundConfig(light=updates["light"], dark=updates["dark"]),
    )
    save_config(config_path, updated)
    return updated


class WindowsWallpaper:
    """Sets the current user's desktop background through Windows shell APIs."""

    @staticmethod
    def _api():
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        function = user32.SystemParametersInfoW
        function.argtypes = [
            wintypes.UINT,
            wintypes.UINT,
            wintypes.LPVOID,
            wintypes.UINT,
        ]
        function.restype = wintypes.BOOL
        return function

    def current(self) -> str:
        function = self._api()
        buffer = ctypes.create_unicode_buffer(WALLPAPER_BUFFER_CHARS)
        if not function(
            SPI_GETDESKWALLPAPER,
            len(buffer),
            ctypes.cast(buffer, ctypes.c_void_p),
            0,
        ):
            error = ctypes.get_last_error()
            raise WallpaperError(
                f"cannot read the current desktop background: {ctypes.WinError(error)}"
            )
        return buffer.value

    def set(self, path: str | os.PathLike[str]) -> None:
        target = resolve_background_path(path)
        function = self._api()
        buffer = ctypes.create_unicode_buffer(target)
        if not function(
            SPI_SETDESKWALLPAPER,
            0,
            ctypes.cast(buffer, ctypes.c_void_p),
            SPIF_UPDATEINIFILE | SPIF_SENDWININICHANGE,
        ):
            error = ctypes.get_last_error()
            raise WallpaperError(
                f"Windows did not accept background {target}: {ctypes.WinError(error)}"
            )
        after = self.current()
        if _path_key(after) != _path_key(target):
            raise WallpaperError(
                f"Windows did not switch the desktop background to {target}"
            )
