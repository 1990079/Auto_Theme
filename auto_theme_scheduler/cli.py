from __future__ import annotations

import argparse
import sys
import time as time_module
from datetime import datetime
from pathlib import Path
from subprocess import Popen
from typing import Callable, Sequence

from .config import (
    LocationConfig,
    ScheduleConfig,
    default_config_path,
    load_config,
    save_config,
)
from .core import mode_for_solar_time, next_transition
from .daemon import configure_logging, log_path_for_config, run_daemon
from .errors import (
    AlreadyRunningError,
    AutoThemeError,
    ConfigError,
    StartupError,
)
from .locations import (
    CITIES,
    find_city,
    location_description,
)
from .schedule import (
    SolarSchedule,
    build_solar_schedule,
    schedule_description,
)
from .solar import local_now
from .startup import (
    LAUNCHER_FILENAME,
    build_startup_command,
    daemon_command,
    pythonw_executable,
    read_startup_command,
    remove_startup_command,
    spawn_daemon,
    write_startup_command,
    write_startup_launcher,
)
from .windows import (
    RegistryThemeStore,
    SingleInstance,
    StopEvent,
    apply_theme,
    is_daemon_running,
    stop_daemon,
)

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
# Automatic location can take up to 25 seconds to time out; leave headroom so
# a slow lookup does not make 'install' report a healthy scheduler as dead.
STARTUP_POLL_SECONDS = 30.0
STARTUP_POLL_INTERVAL_SECONDS = 0.1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="auto_theme.py",
        description=(
            "Switch Windows light/dark mode at local sunrise and sunset."
        ),
    )
    parser.add_argument(
        "--config",
        default=str(default_config_path()),
        help="path to config.json (default: %(default)s)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="log debug details to the console when running the scheduler",
    )

    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show location, solar times, current theme, and install state")
    apply_parser = commands.add_parser("apply", help="apply the scheduled mode now")
    apply_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would happen without changing the registry",
    )
    commands.add_parser("run", help="run the scheduler in the foreground")
    commands.add_parser("install", help="install per-user autostart and start the scheduler")
    commands.add_parser("uninstall", help="remove autostart and stop the scheduler")
    commands.add_parser("stop", help="stop the running scheduler")

    location_parser = commands.add_parser(
        "location",
        help="choose automatic Windows location or a manual location",
    )
    location_commands = location_parser.add_subparsers(
        dest="location_command",
        required=True,
    )
    location_commands.add_parser(
        "auto",
        help="use Windows location; detected at each scheduler startup and location change",
    )
    set_parser = location_commands.add_parser("set", help="set a manual location")
    set_parser.add_argument(
        "--city",
        help="city name or alias from 'location list'",
    )
    set_parser.add_argument(
        "--lat",
        type=float,
        help="latitude in degrees, -90 to 90",
    )
    set_parser.add_argument(
        "--lng",
        type=float,
        help="longitude in degrees, -180 to 180",
    )
    set_parser.add_argument(
        "--label",
        help="display name for the selected location",
    )
    location_commands.add_parser(
        "list",
        help="list the built-in cities available to 'location set --city'",
    )
    return parser


def _print_location_schedule(schedule: SolarSchedule) -> None:
    print(f"location: {location_description(schedule.location)}")
    print(f"schedule: {schedule_description(schedule.times)}")
    print(f"solar times: computed for {schedule.times.day.isoformat()}")


def _status(config_path: Path, config: ScheduleConfig, now: datetime) -> int:
    schedule = build_solar_schedule(config.location, now)
    snapshot = RegistryThemeStore().read()
    due = mode_for_solar_time(now, schedule.times)
    next_at = next_transition(now, schedule.times)
    startup_command = read_startup_command()
    startup_text = (
        f"enabled ({startup_command})" if startup_command else "not registered"
    )

    print(f"config: {config_path}")
    _print_location_schedule(schedule)
    print(f"now: {now:%Y-%m-%d %H:%M:%S %z}".rstrip())
    print(f"current theme: {snapshot.mode}")
    print(f"scheduled mode: {due}")
    if next_at is None:
        print("next switch: none")
    else:
        next_mode = mode_for_solar_time(next_at, schedule.times)
        print(f"next switch: {next_at:%Y-%m-%d %H:%M:%S} ({next_mode})")
    print(f"startup: {startup_text}")
    print(f"daemon: {'running' if is_daemon_running() else 'not running'}")
    print(f"log file: {log_path_for_config(config_path)}")
    return 0


def _apply(config: ScheduleConfig, now: datetime, *, dry_run: bool) -> int:
    schedule = build_solar_schedule(config.location, now)
    store = RegistryThemeStore()
    due = mode_for_solar_time(now, schedule.times)

    print(f"location: {location_description(schedule.location)}")
    print(f"schedule: {schedule_description(schedule.times)}")
    print(f"scheduled mode: {due}")

    if dry_run:
        snapshot = store.read()
        print(f"current theme: {snapshot.mode}")
        if snapshot.matches(due):
            print(f"theme already matches {due} (no change)")
        else:
            print(f"theme would change: {snapshot.mode} -> {due} (registry not modified)")
        return 0

    result = apply_theme(store, due)
    if result.changed:
        print(f"theme changed: {result.previous.mode} -> {result.mode}")
    else:
        print(f"theme already matches {result.mode} (no change)")
    if not result.broadcast_ok:
        print(
            "warning: registry changed, but Windows did not acknowledge the "
            "settings broadcast; some apps may need a restart",
            file=sys.stderr,
        )
    return 0


def _run(
    config_path: Path,
    *,
    verbose: bool,
    now_fn: Callable[[], datetime],
) -> int:
    if is_daemon_running():
        print("scheduler is already running", file=sys.stderr)
        return 0
    logger = configure_logging(log_path_for_config(config_path), verbose=verbose)
    try:
        config = load_config(config_path)
    except AutoThemeError as exc:
        logger.error("cannot load config: %s", exc)
        raise
    try:
        initial_schedule = build_solar_schedule(config.location, now_fn())
    except AutoThemeError as exc:
        logger.error("cannot calculate solar schedule; scheduler not started: %s", exc)
        raise
    try:
        with SingleInstance():
            with StopEvent() as stop:
                return run_daemon(
                    config_path,
                    store=RegistryThemeStore(),
                    stop=stop,
                    logger=logger,
                    now_fn=now_fn,
                    initial_schedule=initial_schedule,
                )
    except AlreadyRunningError:
        print("scheduler is already running", file=sys.stderr)
        return 0
    except KeyboardInterrupt:
        logger.info("scheduler interrupted; stopping")
        return 0


def _wait_until_running(
    timeout: float = STARTUP_POLL_SECONDS,
    *,
    process: Popen | None = None,
) -> bool:
    deadline = time_module.monotonic() + timeout
    while time_module.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            return False
        if is_daemon_running():
            return True
        time_module.sleep(STARTUP_POLL_INTERVAL_SECONDS)
    return is_daemon_running()


def _install(config_path: Path) -> int:
    load_config(config_path)
    launcher_path = config_path.parent / LAUNCHER_FILENAME
    startup_written = False
    launcher_written = False

    if stop_daemon():
        print("stopped existing scheduler")

    try:
        write_startup_launcher(launcher_path, PACKAGE_ROOT)
        launcher_written = True
        pythonw = pythonw_executable()
        write_startup_command(
            build_startup_command(pythonw, launcher_path, config_path)
        )
        startup_written = True
        process = spawn_daemon(daemon_command(pythonw, launcher_path, config_path))
        if not _wait_until_running(process=process):
            raise StartupError(
                "the scheduler process did not start; check "
                f"{log_path_for_config(config_path)}"
            )
    except Exception:
        if startup_written:
            try:
                remove_startup_command()
            except AutoThemeError:
                pass
        if launcher_written:
            try:
                launcher_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    print(f"config: {config_path}")
    print(
        f"startup: registered "
        f"({build_startup_command(pythonw, launcher_path, config_path)})"
    )
    print(f"scheduler: running (pid {process.pid})")
    print(f"log file: {log_path_for_config(config_path)}")
    return 0


def _uninstall(config_path: Path) -> int:
    removed_startup = remove_startup_command()
    stopped = stop_daemon()

    launcher_path = config_path.parent / LAUNCHER_FILENAME
    removed_launcher = False
    try:
        launcher_path.unlink()
        removed_launcher = True
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise StartupError(
            f"cannot remove startup launcher at {launcher_path}: {exc}"
        ) from exc

    print(
        "startup: removed" if removed_startup else "startup: was not registered"
    )
    print("scheduler: stopped" if stopped else "scheduler: was not running")
    print(
        "launcher: removed"
        if removed_launcher
        else "launcher: was not present"
    )
    print("config and logs: kept")
    return 0


def _stop() -> int:
    if stop_daemon():
        print("scheduler: stopped")
    else:
        print("scheduler: was not running")
    return 0


def _location_set(
    config_path: Path,
    config: ScheduleConfig,
    now: datetime,
    *,
    city_query: str | None,
    latitude: float | None,
    longitude: float | None,
    label: str | None,
) -> int:
    city_parts_given = latitude is not None or longitude is not None
    if city_query is not None and city_parts_given:
        raise ConfigError("location set accepts either --city or --lat/--lng, not both")
    if city_query is not None:
        city = find_city(city_query)
        latitude = city.latitude
        longitude = city.longitude
        location_label = city.name if label is None else label.strip()
    else:
        if latitude is None or longitude is None:
            raise ConfigError("location set requires --city or both --lat and --lng")
        location_label = "" if label is None else label.strip()

    new_location = LocationConfig(
        mode="manual",
        label=location_label,
        latitude=latitude,
        longitude=longitude,
    )
    new_config = ScheduleConfig(
        location=new_location,
        check_interval_seconds=config.check_interval_seconds,
        location_revision=config.location_revision + 1,
    )
    schedule = build_solar_schedule(new_location, now)
    save_config(config_path, new_config)
    _print_location_schedule(schedule)
    return 0


def _location_auto(
    config_path: Path,
    config: ScheduleConfig,
    now: datetime,
) -> int:
    new_location = LocationConfig(mode="auto")
    new_config = ScheduleConfig(
        location=new_location,
        check_interval_seconds=config.check_interval_seconds,
        location_revision=config.location_revision + 1,
    )
    schedule = build_solar_schedule(new_location, now)
    save_config(config_path, new_config)
    _print_location_schedule(schedule)
    return 0


def _location_list() -> int:
    for city in CITIES:
        print(f"{city.name}  {city.latitude:.4f}, {city.longitude:.4f}")
    return 0


def _configure_piped_stdio() -> None:
    """Use UTF-8 when output is captured or piped.

    Windows otherwise encodes piped stdout/stderr with the legacy ANSI code
    page, so Chinese city names and labels arrive garbled in a UTF-8 caller.
    Interactive consoles keep their native Unicode handling.
    """
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        isatty = getattr(stream, "isatty", None)
        reconfigure = getattr(stream, "reconfigure", None)
        if isatty is None or reconfigure is None or isatty():
            continue
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


def main(
    argv: Sequence[str] | None = None,
    *,
    now_fn: Callable[[], datetime] = local_now,
) -> int:
    _configure_piped_stdio()
    args = build_parser().parse_args(argv)
    config_path = Path(args.config).expanduser().resolve()

    try:
        if args.command == "location":
            if args.location_command == "list":
                return _location_list()
            config = load_config(config_path)
            now = now_fn()
            if args.location_command == "auto":
                return _location_auto(config_path, config, now)
            if args.location_command == "set":
                return _location_set(
                    config_path,
                    config,
                    now,
                    city_query=args.city,
                    latitude=args.lat,
                    longitude=args.lng,
                    label=args.label,
                )
            raise AssertionError(f"unhandled location command: {args.location_command}")
        if args.command == "status":
            return _status(config_path, load_config(config_path), now_fn())
        if args.command == "apply":
            return _apply(load_config(config_path), now_fn(), dry_run=args.dry_run)
        if args.command == "run":
            return _run(config_path, verbose=args.verbose, now_fn=now_fn)
        if args.command == "install":
            return _install(config_path)
        if args.command == "uninstall":
            return _uninstall(config_path)
        if args.command == "stop":
            return _stop()
    except AutoThemeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    raise AssertionError(f"unhandled command: {args.command}")
