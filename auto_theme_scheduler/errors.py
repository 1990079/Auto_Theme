class AutoThemeError(Exception):
    """Base class for failures that should be reported without a traceback."""


class ConfigError(AutoThemeError):
    """The config file is missing data, malformed, or invalid."""


class PlatformError(AutoThemeError):
    """The current operating system cannot perform the requested operation."""


class ThemeApplyError(AutoThemeError):
    """Windows rejected a theme registry update or it did not take effect."""


class WallpaperError(AutoThemeError):
    """The desktop background image is invalid or Windows rejected it."""


class LocationError(AutoThemeError):
    """The configured or detected location could not be resolved."""


class AlreadyRunningError(AutoThemeError):
    """Another scheduler instance already holds the per-session mutex."""


class DaemonControlError(AutoThemeError):
    """The scheduler process could not be started, signalled, or stopped."""


class StartupError(AutoThemeError):
    """The per-user startup entry could not be read, written, or removed."""
