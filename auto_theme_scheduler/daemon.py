from __future__ import annotations

import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from .config import load_config
from .core import mode_for_solar_time, next_transition
from .errors import AutoThemeError, ConfigError, DaemonControlError
from .locations import resolve_location
from .schedule import (
    LocationResolver,
    SolarSchedule,
    build_solar_schedule,
    describe_solar_schedule,
)
from .solar import SolarTimes, local_now
from .wallpaper import WindowsWallpaper, apply_wallpaper
from .windows import RegistryThemeStore, StopEvent, apply_theme

logger = logging.getLogger(__name__)

LOG_FILENAME = "auto-theme.log"
LOG_MAX_BYTES = 512 * 1024
LOG_BACKUP_COUNT = 2
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

Broadcast = Callable[[], bool]


def log_path_for_config(config_path: str | os.PathLike[str]) -> Path:
    return Path(config_path).parent / LOG_FILENAME


def configure_logging(
    log_path: str | os.PathLike[str],
    *,
    verbose: bool = False,
) -> logging.Logger:
    target = Path(log_path)
    package_logger = logging.getLogger("auto_theme_scheduler")
    for handler in list(package_logger.handlers):
        package_logger.removeHandler(handler)
        handler.close()
    package_logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    package_logger.propagate = False

    formatter = logging.Formatter(LOG_FORMAT)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            target,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
    except OSError as exc:
        raise DaemonControlError(f"cannot open log file {target}: {exc}") from exc
    file_handler.setFormatter(formatter)
    package_logger.addHandler(file_handler)

    if verbose:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        package_logger.addHandler(console_handler)

    return package_logger


def _wait_seconds(
    now: datetime,
    times: SolarTimes,
    check_interval_seconds: int,
) -> float:
    next_at = next_transition(now, times)
    if next_at is None:
        return float(check_interval_seconds)
    return max(
        1.0,
        min(
            float(check_interval_seconds),
            (next_at - now).total_seconds(),
        ),
    )


def run_daemon(
    config_path: str | os.PathLike[str],
    *,
    store: RegistryThemeStore,
    stop: StopEvent,
    logger: logging.Logger | None = None,
    now_fn: Callable[[], datetime] = local_now,
    broadcast: Broadcast | None = None,
    resolver: LocationResolver = resolve_location,
    initial_schedule: SolarSchedule | None = None,
    wallpaper: WindowsWallpaper | None = None,
) -> int:
    log = logger or logging.getLogger(__name__)
    path = config_path
    try:
        config = load_config(path)
    except ConfigError as exc:
        log.error("cannot load config: %s", exc)
        return 1

    if initial_schedule is not None:
        schedule = initial_schedule
    else:
        try:
            schedule = build_solar_schedule(
                config.location,
                now_fn(),
                resolver=resolver,
            )
        except AutoThemeError as exc:
            log.error("cannot calculate solar schedule; scheduler not started: %s", exc)
            return 1

    log.info("scheduler started; %s; config=%s", describe_solar_schedule(schedule), path)
    last_reload_error: str | None = None
    desktop = wallpaper or WindowsWallpaper()

    while True:
        now = now_fn()
        try:
            reloaded = load_config(path)
        except ConfigError as exc:
            message = str(exc)
            if message != last_reload_error:
                log.error("config reload failed; keeping previous schedule: %s", exc)
                last_reload_error = message
        else:
            last_reload_error = None
            if reloaded != config:
                location_changed = (
                    reloaded.location != config.location
                    or reloaded.location_revision != config.location_revision
                )
                config = reloaded
                if location_changed:
                    try:
                        schedule = build_solar_schedule(
                            config.location,
                            now,
                            resolver=resolver,
                        )
                    except AutoThemeError as exc:
                        log.error(
                            "location change failed; keeping previous solar schedule: %s",
                            exc,
                        )
                    else:
                        log.info(
                            "location changed; solar schedule recalculated; %s",
                            describe_solar_schedule(schedule),
                        )
                else:
                    log.info(
                        "config reloaded; checked every %ss",
                        config.check_interval_seconds,
                    )

        try:
            result = apply_theme(
                store,
                mode_for_solar_time(now, schedule.times),
                broadcast=broadcast,
            )
        except AutoThemeError as exc:
            log.error("theme update failed: %s", exc)
        else:
            if result.changed:
                log.info(
                    "theme set to %s (broadcast %s)",
                    result.mode,
                    "ok" if result.broadcast_ok else "failed",
                )
            try:
                background_result = apply_wallpaper(
                    desktop, result.mode, config.backgrounds
                )
            except AutoThemeError as exc:
                log.error("desktop background update failed: %s", exc)
            else:
                if background_result is not None and background_result.changed:
                    log.info(
                        "desktop background set to %s for %s",
                        background_result.path,
                        background_result.mode,
                    )

        if stop.wait(
            _wait_seconds(now, schedule.times, config.check_interval_seconds)
        ):
            log.info("scheduler stopped")
            return 0
