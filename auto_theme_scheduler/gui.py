from __future__ import annotations

import argparse
import ctypes
import io
import os
import queue
import sys
import threading
import time
import tkinter as tk
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Sequence

from .cli import main as cli_main
from .config import ScheduleConfig, default_config_path, load_config
from .dashboard import (
    DashboardController,
    DashboardState,
    describe_times,
    mode_name,
    theme_name,
)
from .locations import CITIES
from .solar import SolarTimes
from .wallpaper import set_mode_background

APP_TITLE = "Auto Theme Scheduler"
BG = "#EEF3F9"
CARD = "#FFFFFF"
BORDER = "#DCE4EF"
TEXT = "#14213D"
MUTED = "#69768C"
NAVY = "#0B1528"
BLUE = "#2F66A8"
LIGHT_COLOR = "#C88717"
DARK_COLOR = "#15294D"
GREEN = "#117A5B"
RED = "#B84B3F"
WARM_BG = "#FFF5DE"
COOL_BG = "#101D34"
LOG_BG = "#0F1B33"
LOG_FG = "#D8E4F4"

FONT = "Microsoft YaHei UI"
FONT_TITLE = "Segoe UI"
BODY_FONT = (FONT, 10)
BODY_BOLD = (FONT, 10, "bold")
SMALL_FONT = (FONT, 9)
SMALL_BOLD = (FONT, 9, "bold")
HEADING_FONT = (FONT, 11, "bold")
VALUE_FONT = (FONT, 22, "bold")
MONO_FONT = ("Consolas", 9)


def _clip(text: str, limit: int) -> str:
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _shorten_path(path: str, limit: int = 40) -> str:
    if not path:
        return ""
    if len(path) <= limit:
        return path
    target = Path(path)
    parent = target.parent.name
    name = target.name or path
    compact = f"…\\{parent}\\{name}" if parent else f"…\\{name}"
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]


def _mix_color(first: str, second: str, amount: float) -> str:
    a = _hex_to_rgb(first)
    b = _hex_to_rgb(second)
    mixed = tuple(round(a[i] + (b[i] - a[i]) * amount) for i in range(3))
    return "#{:02X}{:02X}{:02X}".format(*mixed)


def _rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float,
    **kwargs: Any,
) -> int:
    points = [
        x1 + radius,
        y1,
        x2 - radius,
        y1,
        x2,
        y1,
        x2,
        y1 + radius,
        x2,
        y2 - radius,
        x2,
        y2,
        x2 - radius,
        y2,
        x1 + radius,
        y2,
        x1,
        y2,
        x1,
        y2 - radius,
        x1,
        y1 + radius,
        x1,
        y1,
    ]
    return canvas.create_polygon(points, smooth=True, splinesteps=24, **kwargs)


def _theme_color(mode: str) -> str:
    if mode == "light":
        return LIGHT_COLOR
    if mode == "dark":
        return DARK_COLOR
    return MUTED


def _day_length_text(times: SolarTimes) -> str:
    if times.polar == "day":
        return "极昼 · 全天浅色"
    if times.polar == "night":
        return "极夜 · 全天深色"
    assert times.sunrise is not None and times.sunset is not None
    seconds = (
        times.sunset.hour * 3600
        + times.sunset.minute * 60
        + times.sunset.second
        - times.sunrise.hour * 3600
        - times.sunrise.minute * 60
        - times.sunrise.second
    )
    if seconds < 0:
        seconds += 24 * 3600
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"白昼 {hours} 小时 {minutes} 分 {seconds} 秒"


def _day_phrase(target: datetime, today: datetime) -> str:
    delta = (target.date() - today.date()).days
    if delta == 0:
        return "今天"
    if delta == 1:
        return "明天"
    return f"{target.month} 月 {target.day} 日"


def _capture_cli(config_path: Path, args: Sequence[str]) -> tuple[int, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = cli_main(["--config", str(config_path), *args])
    text = "\n".join(
        part.strip() for part in (stdout.getvalue(), stderr.getvalue()) if part.strip()
    )
    return code, text


class _Worker:
    """Run blocking work off the Tk thread and deliver callbacks on it."""

    def __init__(self, root: tk.Misc, interval_ms: int = 50) -> None:
        self.root = root
        self.interval_ms = interval_ms
        self.closed = False
        self.drain_after_id: str | None = None
        self.jobs: queue.Queue[
            tuple[Callable[[], Any], Callable[[Any], None], Callable[[Exception], None]]
        ] = queue.Queue()
        self.results: queue.Queue[
            tuple[Callable[[Any], None], Any, Exception | None]
        ] = (
            queue.Queue()
        )
        threading.Thread(target=self._run, daemon=True).start()
        self.drain_after_id = self.root.after(self.interval_ms, self._drain)

    def submit(
        self,
        work: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        self.jobs.put((work, on_success, on_error))

    def _run(self) -> None:
        # One worker thread keeps launches and refreshes ordered: a status poll
        # can never finish after an action it started before and overwrite it.
        while True:
            work, on_success, on_error = self.jobs.get()
            try:
                result = work()
            except Exception as exc:
                self.results.put((on_error, None, exc))
            else:
                self.results.put((on_success, result, None))

    def _drain(self) -> None:
        if self.closed:
            return
        for _ in range(100):
            try:
                callback, payload, error = self.results.get_nowait()
            except queue.Empty:
                break
            callback(error if error is not None else payload)
        if self.closed:
            return
        try:
            self.drain_after_id = self.root.after(self.interval_ms, self._drain)
        except tk.TclError:
            pass

    def close(self) -> None:
        self.closed = True
        if self.drain_after_id is not None:
            try:
                self.root.after_cancel(self.drain_after_id)
            except tk.TclError:
                pass
            self.drain_after_id = None


class LocationDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, config: ScheduleConfig) -> None:
        super().__init__(parent)
        self.title("更改位置")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(parent)
        self.result: list[str] | None = None

        self.mode = tk.StringVar(value="auto")
        self.city_var = tk.StringVar(value="北京")
        self.lat_var = tk.StringVar(value="")
        self.lng_var = tk.StringVar(value="")
        self.label_var = tk.StringVar(value="")

        location = config.location
        city_names = {city.name for city in CITIES}
        if location.mode == "manual":
            if location.label in city_names:
                self.mode.set("city")
                self.city_var.set(location.label)
            else:
                self.mode.set("custom")
                self.lat_var.set("" if location.latitude is None else f"{location.latitude:g}")
                self.lng_var.set("" if location.longitude is None else f"{location.longitude:g}")
                self.label_var.set(location.label)

        header = tk.Frame(self, bg="#13294B")
        header.pack(fill="x")
        tk.Label(
            header,
            text="更改位置",
            bg="#13294B",
            fg="#FFFFFF",
            font=(FONT, 15, "bold"),
        ).pack(anchor="w", padx=22, pady=(16, 2))
        tk.Label(
            header,
            text="新位置保存后会重新计算太阳日程；调度器运行时会在下个检查周期应用。",
            bg="#13294B",
            fg="#C6D8EE",
            font=SMALL_FONT,
        ).pack(anchor="w", padx=22, pady=(0, 14))

        body = tk.Frame(self, bg=CARD)
        body.pack(fill="both", expand=True, padx=16, pady=14)

        auto_row = tk.Frame(body, bg=CARD)
        auto_row.pack(fill="x", pady=(0, 8))
        ttk.Radiobutton(
            auto_row,
            text="自动定位",
            variable=self.mode,
            value="auto",
            command=self._sync,
            style="Card.TRadiobutton",
        ).pack(side="left")
        tk.Label(
            auto_row,
            text="调用 Windows 定位服务（需要系统允许定位）",
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(side="left", padx=(8, 0))

        city_row = tk.Frame(body, bg=CARD)
        city_row.pack(fill="x", pady=8)
        ttk.Radiobutton(
            city_row,
            text="内置城市",
            variable=self.mode,
            value="city",
            command=self._sync,
            style="Card.TRadiobutton",
        ).pack(side="left")
        self.city_box = ttk.Combobox(
            city_row,
            textvariable=self.city_var,
            values=[city.name for city in CITIES],
            state="readonly",
            width=14,
            font=BODY_FONT,
        )
        self.city_box.pack(side="left", padx=(8, 0))

        custom_row = tk.Frame(body, bg=CARD)
        custom_row.pack(fill="x", pady=(8, 0))
        ttk.Radiobutton(
            custom_row,
            text="自定义坐标",
            variable=self.mode,
            value="custom",
            command=self._sync,
            style="Card.TRadiobutton",
        ).pack(side="left")

        fields = tk.Frame(body, bg=CARD)
        fields.pack(fill="x", padx=(26, 0), pady=(8, 4))
        fields.grid_columnconfigure(1, weight=1)
        fields.grid_columnconfigure(3, weight=1)
        tk.Label(fields, text="纬度", bg=CARD, fg=MUTED, font=SMALL_FONT).grid(
            row=0, column=0, sticky="w", padx=(0, 6)
        )
        self.lat_entry = ttk.Entry(fields, textvariable=self.lat_var, width=13, font=BODY_FONT)
        self.lat_entry.grid(row=0, column=1, sticky="ew", padx=(0, 14))
        tk.Label(fields, text="经度", bg=CARD, fg=MUTED, font=SMALL_FONT).grid(
            row=0, column=2, sticky="w", padx=(0, 6)
        )
        self.lng_entry = ttk.Entry(fields, textvariable=self.lng_var, width=13, font=BODY_FONT)
        self.lng_entry.grid(row=0, column=3, sticky="ew")
        tk.Label(fields, text="名称", bg=CARD, fg=MUTED, font=SMALL_FONT).grid(
            row=1, column=0, sticky="w", padx=(0, 6), pady=(8, 0)
        )
        self.label_entry = ttk.Entry(
            fields, textvariable=self.label_var, width=34, font=BODY_FONT
        )
        self.label_entry.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(8, 0))

        tk.Label(
            body,
            text="范围：纬度 −90 到 90，经度 −180 到 180。时区使用 Windows 当前时区。",
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(anchor="w", padx=4, pady=(10, 0))

        buttons = tk.Frame(body, bg=CARD)
        buttons.pack(fill="x", padx=4, pady=(16, 0))
        ttk.Button(
            buttons, text="应用", style="Primary.TButton", command=self._apply
        ).pack(side="right")
        ttk.Button(
            buttons, text="取消", style="Secondary.TButton", command=self.destroy
        ).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", lambda _event: self._apply())
        self._sync()
        self.update_idletasks()
        width = max(520, self.winfo_reqwidth())
        height = self.winfo_reqheight()
        left = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        top = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 3)
        self.geometry(f"{width}x{height}+{left}+{top}")
        self.grab_set()
        self.focus_set()

    def _sync(self) -> None:
        mode = self.mode.get()
        self.city_box.configure(state="readonly" if mode == "city" else "disabled")
        entry_state = "normal" if mode == "custom" else "disabled"
        for entry in (self.lat_entry, self.lng_entry, self.label_entry):
            entry.configure(state=entry_state)

    def _apply(self) -> None:
        mode = self.mode.get()
        if mode == "auto":
            self.result = ["location", "auto"]
            self.destroy()
            return
        if mode == "city":
            city = self.city_var.get().strip()
            if not city:
                messagebox.showerror("位置无效", "请选择一个内置城市。", parent=self)
                return
            self.result = ["location", "set", "--city", city]
            self.destroy()
            return

        try:
            latitude = float(self.lat_var.get().strip())
            longitude = float(self.lng_var.get().strip())
        except ValueError:
            messagebox.showerror("坐标无效", "纬度和经度必须是数字。", parent=self)
            return
        if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
            messagebox.showerror(
                "坐标超出范围",
                "纬度必须在 −90 到 90 之间，经度必须在 −180 到 180 之间。",
                parent=self,
            )
            return
        label = self.label_var.get().strip() or "自定义位置"
        if len(label) > 80:
            messagebox.showerror("名称过长", "位置名称最多 80 个字符。", parent=self)
            return
        self.result = [
            "location",
            "set",
            f"--lat={latitude}",
            f"--lng={longitude}",
            f"--label={label}",
        ]
        self.destroy()


class AutoThemeApp:
    POLL_MS = 4000

    def __init__(
        self,
        root: tk.Tk,
        config_path: str | Path,
        *,
        controller: DashboardController | None = None,
    ) -> None:
        self.root = root
        self.config_path = Path(config_path)
        self.controller = controller or DashboardController(self.config_path)
        self.state: DashboardState | None = None
        self._busy_count = 0
        self._refresh_inflight = False
        self._generation = 0
        self._last_refresh_failed = False
        self._next_poll_at = 0.0
        self._last_observed_running: bool | None = None
        self._header_width = 0
        self._poll_after_id: str | None = None

        self.theme_var = tk.StringVar(value="—")
        self.theme_hint_var = tk.StringVar(value="")
        self.due_var = tk.StringVar(value="—")
        self.next_time_var = tk.StringVar(value="—")
        self.next_hint_var = tk.StringVar(value="")
        self.location_title_var = tk.StringVar(value="正在获取位置…")
        self.location_meta_var = tk.StringVar(value="")
        self.times_var = tk.StringVar(value="")
        self.day_length_var = tk.StringVar(value="")
        self.schedule_day_var = tk.StringVar(value="")
        self.daemon_var = tk.StringVar(value="—")
        self.startup_var = tk.StringVar(value="—")
        self.autostart_var = tk.BooleanVar(value=False)
        self.light_bg_var = tk.StringVar(value="未设置（保持当前壁纸）")
        self.dark_bg_var = tk.StringVar(value="未设置（保持当前壁纸）")
        self.status_var = tk.StringVar(value="正在读取运行状态…")

        self._setup_style()
        self._build_ui()
        self._worker = _Worker(root)
        self._update_action_states()
        self._log(f"配置文件：{self.config_path}")
        self._request_refresh(
            force=True,
            initial=True,
            status_message="就绪 · 运行状态每 4 秒自动更新",
        )
        self._poll_after_id = self.root.after(self.POLL_MS, self._poll)

    def _setup_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Primary.TButton",
            font=BODY_BOLD,
            padding=(15, 8),
            background="#13294B",
            foreground="#FFFFFF",
            bordercolor="#13294B",
            lightcolor="#13294B",
            darkcolor="#13294B",
            focuscolor="#13294B",
        )
        style.map(
            "Primary.TButton",
            background=[("disabled", "#B8C3D3"), ("active", "#20406F")],
            foreground=[("disabled", "#F4F7FB")],
            bordercolor=[("disabled", "#B8C3D3"), ("active", "#20406F")],
            lightcolor=[("disabled", "#B8C3D3"), ("active", "#20406F")],
            darkcolor=[("disabled", "#B8C3D3"), ("active", "#20406F")],
        )
        style.configure(
            "Secondary.TButton",
            font=BODY_FONT,
            padding=(12, 7),
            background="#FFFFFF",
            foreground=TEXT,
            bordercolor="#CBD6E5",
            lightcolor="#FFFFFF",
            darkcolor="#FFFFFF",
            focuscolor="#FFFFFF",
        )
        style.map(
            "Secondary.TButton",
            background=[("disabled", "#F4F7FB"), ("active", "#EAF1FA")],
            foreground=[("disabled", "#A5B0C0")],
            bordercolor=[("disabled", "#E0E7F1")],
        )
        style.configure(
            "Accent.TButton",
            font=BODY_BOLD,
            padding=(15, 8),
            background="#E7A43B",
            foreground="#1D2638",
            bordercolor="#E7A43B",
            lightcolor="#E7A43B",
            darkcolor="#E7A43B",
            focuscolor="#E7A43B",
        )
        style.map(
            "Accent.TButton",
            background=[("disabled", "#F1D9B5"), ("active", "#F0B554")],
            foreground=[("disabled", "#9D8D76")],
            bordercolor=[("disabled", "#F1D9B5")],
        )
        style.configure(
            "Card.TRadiobutton",
            background=CARD,
            foreground=TEXT,
            font=BODY_FONT,
        )
        style.map("Card.TRadiobutton", background=[("active", CARD)])
        style.configure(
            "Toggle.TCheckbutton",
            font=BODY_BOLD,
            background=BG,
            foreground=TEXT,
            focuscolor=BG,
            padding=(6, 7),
            indicatorcolor="#FFFFFF",
        )
        style.map(
            "Toggle.TCheckbutton",
            background=[("active", BG)],
            foreground=[("disabled", MUTED)],
            indicatorcolor=[("selected", "#E7A43B"), ("!selected", "#FFFFFF")],
        )
        style.configure("TCombobox", font=BODY_FONT)

    def _card(self, parent: tk.Misc, **kwargs: Any) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=CARD,
            highlightbackground=BORDER,
            highlightcolor=BORDER,
            highlightthickness=1,
            bd=0,
            **kwargs,
        )

    def _build_ui(self) -> None:
        self.root.title(APP_TITLE)
        self.root.configure(bg=BG)
        self.header = tk.Canvas(
            self.root, height=164, highlightthickness=0, bd=0, bg=NAVY
        )
        self.header.pack(fill="x", side="top")
        self.header.bind("<Configure>", self._on_header_configure)

        footer = tk.Frame(self.root, bg=BG)
        footer.pack(fill="x", side="bottom", padx=26, pady=(8, 10))
        tk.Label(
            footer,
            textvariable=self.status_var,
            bg=BG,
            fg=MUTED,
            font=SMALL_FONT,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)
        self._flat_button(
            footer, "配置目录", self._open_config_folder
        ).pack(side="right")
        self._flat_button(footer, "打开日志", self._open_log).pack(
            side="right", padx=(0, 12)
        )

        self.content = tk.Frame(self.root, bg=BG)
        self.content.pack(fill="both", expand=True, padx=24, pady=(14, 0))

        actions = tk.Frame(self.content, bg=BG)
        actions.pack(fill="x")
        self.start_button = ttk.Button(
            actions, text="启动调度", style="Primary.TButton", command=self._start
        )
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(
            actions, text="停止调度", style="Secondary.TButton", command=self._stop
        )
        self.stop_button.pack(side="left", padx=(8, 0))
        self.apply_button = ttk.Button(
            actions, text="立即应用", style="Accent.TButton", command=self._apply_now
        )
        self.apply_button.pack(side="left", padx=(8, 0))
        self.location_button = ttk.Button(
            actions, text="更改位置", style="Secondary.TButton", command=self._edit_location
        )
        self.location_button.pack(side="left", padx=(8, 0))
        self.refresh_button = ttk.Button(
            actions, text="刷新状态", style="Secondary.TButton", command=self._manual_refresh
        )
        self.refresh_button.pack(side="right")
        self.autostart_check = ttk.Checkbutton(
            actions,
            text="开机自启动",
            variable=self.autostart_var,
            style="Toggle.TCheckbutton",
            command=self._toggle_autostart,
        )
        self.autostart_check.pack(side="right", padx=(0, 10))

        stats = tk.Frame(self.content, bg=BG)
        stats.pack(fill="x", pady=(12, 0))
        for column in range(3):
            stats.grid_columnconfigure(column, weight=1, uniform="stats")

        theme_card = self._card(stats)
        theme_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self._card_heading(theme_card, "当前主题")
        self.current_theme_label = self._value_label(theme_card, self.theme_var)
        tk.Label(
            theme_card,
            textvariable=self.theme_hint_var,
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(anchor="w", padx=18, pady=(0, 12))

        due_card = self._card(stats)
        due_card.grid(row=0, column=1, sticky="nsew", padx=5)
        self._card_heading(due_card, "当前时段计划")
        self.due_mode_label = self._value_label(due_card, self.due_var)
        tk.Label(
            due_card,
            text="按太阳日程与启动时间判定",
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(anchor="w", padx=18, pady=(0, 12))

        next_card = self._card(stats)
        next_card.grid(row=0, column=2, sticky="nsew", padx=(10, 0))
        self._card_heading(next_card, "下次切换")
        self.next_time_label = self._value_label(next_card, self.next_time_var)
        self.next_hint_label = tk.Label(
            next_card,
            textvariable=self.next_hint_var,
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        )
        self.next_hint_label.pack(anchor="w", padx=18, pady=(0, 12))

        location_card = self._card(self.content)
        location_card.pack(fill="x", pady=(12, 0))
        location_head = tk.Frame(location_card, bg=CARD)
        location_head.pack(fill="x", padx=18, pady=(11, 0))
        tk.Label(
            location_head, text="位置与太阳日程", bg=CARD, fg=TEXT, font=HEADING_FONT
        ).pack(side="left")
        tk.Label(
            location_head,
            text="仅启动、更改位置或手动刷新时重算",
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(side="right")

        location_body = tk.Frame(location_card, bg=CARD)
        location_body.pack(fill="x", padx=18, pady=(6, 7))
        left = tk.Frame(location_body, bg=CARD)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            textvariable=self.location_title_var,
            bg=CARD,
            fg=TEXT,
            font=(FONT, 14, "bold"),
        ).pack(anchor="w")
        tk.Label(
            left,
            textvariable=self.location_meta_var,
            bg=CARD,
            fg=MUTED,
            font=BODY_FONT,
        ).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(location_body, bg=CARD)
        right.pack(side="right", anchor="ne")
        tk.Label(
            right, text="太阳日程", bg=CARD, fg=MUTED, font=SMALL_FONT
        ).pack(anchor="e")
        tk.Label(
            right,
            textvariable=self.times_var,
            bg=CARD,
            fg=TEXT,
            font=(FONT, 12, "bold"),
        ).pack(anchor="e", pady=(1, 0))
        tk.Label(
            right,
            textvariable=self.day_length_var,
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(anchor="e", pady=(2, 0))

        runtime = tk.Frame(location_card, bg=CARD)
        runtime.pack(fill="x", padx=18, pady=(0, 11))
        tk.Label(
            runtime, text="后台进程", bg=CARD, fg=MUTED, font=SMALL_FONT
        ).pack(side="left")
        self.daemon_label = tk.Label(
            runtime, textvariable=self.daemon_var, bg=CARD, fg=TEXT, font=BODY_BOLD
        )
        self.daemon_label.pack(side="left", padx=(6, 18))
        tk.Label(
            runtime, text="开机自启", bg=CARD, fg=MUTED, font=SMALL_FONT
        ).pack(side="left")
        self.startup_label = tk.Label(
            runtime, textvariable=self.startup_var, bg=CARD, fg=TEXT, font=BODY_BOLD
        )
        self.startup_label.pack(side="left", padx=(6, 0))
        tk.Label(
            runtime,
            textvariable=self.schedule_day_var,
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(side="right")

        background_head = tk.Frame(self.content, bg=BG)
        background_head.pack(fill="x", pady=(12, 6))
        tk.Label(
            background_head,
            text="自定义桌面背景",
            bg=BG,
            fg=TEXT,
            font=HEADING_FONT,
        ).pack(side="left")
        tk.Label(
            background_head,
            text="进入对应模式时自动切换壁纸 · 支持 PNG / JPG / BMP",
            bg=BG,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(side="left", padx=(12, 0))

        background_cards = tk.Frame(self.content, bg=BG)
        background_cards.pack(fill="x")
        background_cards.grid_columnconfigure(0, weight=1, uniform="backgrounds")
        background_cards.grid_columnconfigure(1, weight=1, uniform="backgrounds")

        light_card = self._card(background_cards)
        light_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self._build_background_card(
            light_card, "light", self.light_bg_var, WARM_BG, LIGHT_COLOR, "☀", "浅色模式背景"
        )

        dark_card = self._card(background_cards)
        dark_card.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        self._build_background_card(
            dark_card, "dark", self.dark_bg_var, COOL_BG, "#F3D488", "☾", "深色模式背景"
        )

        log_card = self._card(self.content)
        log_card.pack(fill="both", expand=True, pady=(12, 0))
        log_head = tk.Frame(log_card, bg=CARD)
        log_head.pack(fill="x", padx=18, pady=(9, 5))
        tk.Label(
            log_head, text="最近操作", bg=CARD, fg=TEXT, font=HEADING_FONT
        ).pack(side="left")
        tk.Label(
            log_head,
            text="调度器后台日志写入同目录的 auto-theme.log",
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
        ).pack(side="right")

        log_body = tk.Frame(log_card, bg=CARD)
        log_body.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.log_text = tk.Text(
            log_body,
            height=5,
            bg=LOG_BG,
            fg=LOG_FG,
            insertbackground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=7,
            wrap="word",
            font=MONO_FONT,
            state="disabled",
        )
        scrollbar = ttk.Scrollbar(log_body, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _flat_button(
        self, parent: tk.Misc, text: str, command: Callable[[], None]
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=BG,
            fg=BLUE,
            activebackground=BG,
            activeforeground="#0F1B33",
            relief="flat",
            bd=0,
            font=SMALL_BOLD,
            cursor="hand2",
            padx=2,
            pady=0,
        )

    def _card_heading(self, parent: tk.Misc, text: str) -> None:
        tk.Label(
            parent, text=text, bg=CARD, fg=MUTED, font=SMALL_BOLD
        ).pack(anchor="w", padx=18, pady=(12, 0))

    def _value_label(self, parent: tk.Misc, variable: tk.StringVar) -> tk.Label:
        label = tk.Label(
            parent,
            textvariable=variable,
            bg=CARD,
            fg=TEXT,
            font=VALUE_FONT,
            anchor="w",
        )
        label.pack(anchor="w", padx=18, pady=(0, 0))
        return label

    def _build_background_card(
        self,
        card: tk.Frame,
        mode: str,
        variable: tk.StringVar,
        preview_bg: str,
        preview_fg: str,
        symbol: str,
        title: str,
    ) -> None:
        preview = tk.Frame(card, bg=preview_bg, width=68, height=68)
        preview.pack(side="left", padx=(15, 13), pady=12)
        preview.pack_propagate(False)
        tk.Label(
            preview, text=symbol, bg=preview_bg, fg=preview_fg, font=("Segoe UI Symbol", 25)
        ).pack(expand=True)

        info = tk.Frame(card, bg=CARD)
        info.pack(side="left", fill="both", expand=True, pady=(11, 11))
        tk.Label(info, text=title, bg=CARD, fg=TEXT, font=BODY_BOLD).pack(anchor="w")
        path_label = tk.Label(
            info,
            textvariable=variable,
            bg=CARD,
            fg=MUTED,
            font=SMALL_FONT,
            justify="left",
            anchor="w",
            wraplength=250,
        )
        path_label.pack(anchor="w", pady=(3, 0))
        info.bind(
            "<Configure>",
            lambda event, label=path_label: label.configure(
                wraplength=max(100, event.width - 4)
            ),
        )

        side = tk.Frame(card, bg=CARD)
        side.pack(side="right", fill="y", padx=(6, 13), pady=12)
        choose_button = ttk.Button(
            side,
            text="选择图片…",
            style="Secondary.TButton",
            command=lambda selected=mode: self._choose_background(selected),
        )
        choose_button.pack(fill="x")
        clear_button = ttk.Button(
            side,
            text="清除",
            style="Secondary.TButton",
            command=lambda selected=mode: self._clear_background(selected),
        )
        clear_button.pack(fill="x", pady=(6, 0))
        if mode == "light":
            self.choose_light_button = choose_button
            self.clear_light_button = clear_button
        else:
            self.choose_dark_button = choose_button
            self.clear_dark_button = clear_button

    def _on_header_configure(self, event: tk.Event) -> None:
        if event.width > 10 and event.width != self._header_width:
            self._header_width = event.width
            self._draw_header(event.width)

    def _draw_header(self, width: int) -> None:
        canvas = self.header
        height = 164
        canvas.delete("hero")
        step = 4
        start_color, mid_color, end_color = "#0A1427", "#102B4D", "#1E436C"
        for x in range(0, width, step):
            ratio = min(1.0, x / max(1, width - 1))
            if ratio <= 0.55:
                color = _mix_color(start_color, mid_color, ratio / 0.55)
            else:
                color = _mix_color(mid_color, end_color, (ratio - 0.55) / 0.45)
            canvas.create_rectangle(
                x, 0, min(width, x + step), height, fill=color, width=0, tags="hero"
            )

        for fx, fy, radius in (
            (0.57, 0.18, 1),
            (0.62, 0.78, 1),
            (0.68, 0.28, 2),
            (0.76, 0.14, 1),
            (0.80, 0.66, 1),
            (0.55, 0.47, 1),
        ):
            x = width * fx
            y = height * fy
            if x > 520:
                canvas.create_oval(
                    x - radius, y - radius, x + radius, y + radius,
                    fill="#C6DDF5", outline="", tags="hero"
                )

        sun_x = width - 124
        sun_y = 88
        for radius, color in (
            (112, "#163558"),
            (86, "#1C4268"),
            (64, "#275279"),
            (47, "#8F7144"),
            (42, "#E7AF4B"),
            (33, "#F8CD6B"),
            (23, "#FFE39A"),
        ):
            canvas.create_oval(
                sun_x - radius, sun_y - radius, sun_x + radius, sun_y + radius,
                fill=color, outline="", tags="hero"
            )

        canvas.create_polygon(
            width * 0.54, height, width * 0.67, height - 24,
            width * 0.80, height - 15, width * 0.92, height - 29,
            width, height - 17, width, height, smooth=True,
            fill="#0B1A2F", outline="", tags="hero"
        )
        canvas.create_polygon(
            width * 0.63, height, width * 0.75, height - 11,
            width * 0.88, height - 8, width, height - 3, width, height,
            smooth=True, fill="#091627", outline="", tags="hero"
        )

        canvas.create_text(
            40, 24, anchor="w", text="WINDOWS THEME SCHEDULER",
            fill="#8DB4DD", font=(FONT_TITLE, 9, "bold"), tags="hero"
        )
        canvas.create_text(
            40, 67, anchor="w", text="Auto Theme Scheduler",
            fill="#FFFFFF", font=(FONT_TITLE, 27, "bold"), tags="hero"
        )
        canvas.create_text(
            41, 106, anchor="w", text="跟随日出日落，自动切换 Windows 深浅色",
            fill="#DCE9F8", font=(FONT, 12), tags="hero"
        )
        canvas.create_text(
            41, 134, anchor="w",
            text="本地太阳计算  ·  自动 / 手动定位  ·  仅启动和改位置时刷新",
            fill="#93B2D7", font=SMALL_FONT, tags="hero"
        )

        if self.state is None:
            badge_text, badge_fill, badge_border = "正在读取…", "#1B3657", "#6283A8"
        elif self.state.daemon_running:
            badge_text, badge_fill, badge_border = "调度运行中", "#0F5A45", "#4FA98F"
        else:
            badge_text, badge_fill, badge_border = "调度已停止", "#5A3D17", "#B28A53"
        x2 = width - 28
        x1 = x2 - 158
        _rounded_rect(
            canvas, x1, 20, x2, 50, 15, fill=badge_fill, outline=badge_border,
            width=1, tags="hero"
        )
        canvas.create_text(
            (x1 + x2) / 2, 35, anchor="center", text=badge_text,
            fill="#FFFFFF", font=SMALL_BOLD, tags="hero"
        )

    def _log(self, message: str) -> None:
        text = (message or "").strip()
        if not text:
            return
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{stamp}] {text}\n")
        line_count = int(self.log_text.index("end-1c").split(".")[0])
        if line_count > 400:
            self.log_text.delete("1.0", "100.0")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_status(self, message: str) -> None:
        self.status_var.set(_clip(message, 150))

    def _set_busy(self, delta: int) -> None:
        self._busy_count = max(0, self._busy_count + delta)
        self._update_action_states()

    def _button_enabled(self, button: ttk.Button, enabled: bool) -> None:
        button.state(["!disabled"] if enabled else ["disabled"])

    def _update_action_states(self) -> None:
        state = self.state
        idle = self._busy_count == 0
        ready = state is not None and idle
        self._button_enabled(
            self.start_button,
            ready and state is not None and not state.daemon_running,
        )
        self._button_enabled(
            self.stop_button,
            ready and state is not None and state.daemon_running,
        )
        self._button_enabled(self.apply_button, ready)
        self._button_enabled(self.location_button, ready)
        self._button_enabled(
            self.refresh_button, idle and not self._refresh_inflight
        )
        self.autostart_check.state(["!disabled"] if ready else ["disabled"])
        self._button_enabled(self.choose_light_button, ready)
        self._button_enabled(self.choose_dark_button, ready)
        self._button_enabled(
            self.clear_light_button,
            ready and bool(state is not None and state.backgrounds.light),
        )
        self._button_enabled(
            self.clear_dark_button,
            ready and bool(state is not None and state.backgrounds.dark),
        )

    def _render_state(self, state: DashboardState) -> None:
        self.state = state
        theme = state.current_theme
        self.theme_var.set(theme_name(theme))
        if theme == state.due_mode:
            hint = "与当前日程一致"
        elif theme == "mixed":
            hint = "系统两项主题设置不一致"
        else:
            hint = f"与当前日程不一致，计划为{mode_name(state.due_mode)}"
        self.theme_hint_var.set(hint)
        self.current_theme_label.configure(fg=_theme_color(theme))

        self.due_var.set(mode_name(state.due_mode))
        self.due_mode_label.configure(fg=_theme_color(state.due_mode))

        if state.next_switch is not None and state.next_mode is not None:
            self.next_time_var.set(f"{state.next_switch:%H:%M:%S}")
            self.next_hint_var.set(
                f"{_day_phrase(state.next_switch, state.now)} · 切换为{mode_name(state.next_mode)}"
            )
            self.next_hint_label.configure(fg=_theme_color(state.next_mode))
            self.next_time_label.configure(fg=_theme_color(state.next_mode))
        else:
            self.next_time_var.set("—")
            self.next_hint_var.set("极昼 / 极夜期间无需切换")
            self.next_hint_label.configure(fg=MUTED)
            self.next_time_label.configure(fg=TEXT)

        location = state.location
        if location.source == "auto":
            title = "Windows 自动定位"
        else:
            title = location.label or "自定义位置"
        self.location_title_var.set(_clip(title, 44))
        meta = (
            f"{location.latitude:.4f}, {location.longitude:.4f}  ·  "
            f"{'自动定位' if location.source == 'auto' else '手动位置'}"
        )
        if location.accuracy_m is not None:
            meta += f"  ·  精度约 {location.accuracy_m:.0f} m"
        self.location_meta_var.set(meta)
        times = state.schedule.times
        self.times_var.set(describe_times(times))
        self.day_length_var.set(_day_length_text(times))
        self.schedule_day_var.set(
            f"日程计算于 {times.day.isoformat()}  ·  "
            f"自动轮询只更新状态"
        )

        self.daemon_var.set("运行中" if state.daemon_running else "未运行")
        self.daemon_label.configure(fg=GREEN if state.daemon_running else MUTED)
        self.startup_var.set("已启用" if state.startup_enabled else "未启用")
        self.startup_label.configure(fg=GREEN if state.startup_enabled else MUTED)
        self.autostart_var.set(state.startup_enabled)

        light_bg = state.backgrounds.light
        dark_bg = state.backgrounds.dark
        self.light_bg_var.set(
            _shorten_path(light_bg) if light_bg else "未设置（保持当前壁纸）"
        )
        self.dark_bg_var.set(
            _shorten_path(dark_bg) if dark_bg else "未设置（保持当前壁纸）"
        )

        if (
            self._last_observed_running is not None
            and state.daemon_running != self._last_observed_running
        ):
            self._log(
                "检测到调度器已启动。"
                if state.daemon_running
                else "检测到调度器已停止。"
            )
        self._last_observed_running = state.daemon_running
        if self._header_width:
            self._draw_header(self._header_width)
        self._update_action_states()

    def _request_refresh(
        self,
        *,
        force: bool = False,
        initial: bool = False,
        status_message: str | None = None,
    ) -> None:
        if self._refresh_inflight or self._busy_count:
            return
        self._refresh_inflight = True
        generation = self._generation
        was_failed = self._last_refresh_failed
        if initial:
            self._set_status("正在获取位置并计算太阳日程…")
            self._log("正在读取配置、定位与太阳日程…")
        self._update_action_states()

        def work() -> DashboardState:
            return self.controller.refresh(force=force)

        def done(state: DashboardState) -> None:
            self._refresh_inflight = False
            if generation != self._generation:
                return
            self.state = state
            self._last_refresh_failed = False
            self._next_poll_at = 0.0
            self._render_state(state)
            if status_message is not None:
                self._set_status(status_message)
            elif was_failed:
                self._set_status("就绪 · 运行状态每 4 秒自动更新")
            if initial:
                self._log(
                    f"状态已载入：{location_description_for_log(state)}；"
                    f"当前主题{theme_name(state.current_theme)}，"
                    f"计划{mode_name(state.due_mode)}。"
                )

        def failed(exc: Exception) -> None:
            self._refresh_inflight = False
            if generation != self._generation:
                return
            self._last_refresh_failed = True
            self._next_poll_at = time.monotonic() + 30.0
            message = str(exc) or exc.__class__.__name__
            self._set_status(f"刷新失败：{message}")
            self._log(f"状态刷新失败：{message}")
            self._update_action_states()

        self._worker.submit(work, done, failed)

    def _poll(self) -> None:
        if (
            self._busy_count == 0
            and not self._refresh_inflight
            and time.monotonic() >= self._next_poll_at
        ):
            self._request_refresh(force=False)
        if self._worker.closed:
            return
        try:
            self._poll_after_id = self.root.after(self.POLL_MS, self._poll)
        except tk.TclError:
            pass

    def shutdown(self) -> None:
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        self._worker.close()

    def _run_cli(
        self,
        args: Sequence[str],
        success_message: str,
        *,
        on_failure: Callable[[], None] | None = None,
    ) -> None:
        if self._busy_count or self.state is None:
            return
        self._generation += 1
        self._set_busy(1)
        self._set_status("正在处理，请稍候…")
        config_path = self.config_path
        command = list(args)
        force_after = bool(command and command[0] == "apply")

        def work() -> tuple[int, str]:
            return _capture_cli(config_path, command)

        def done(result: tuple[int, str]) -> None:
            code, output = result
            self._set_busy(-1)
            if output:
                self._log(output)
            if code == 0:
                self._log(success_message)
                self._request_refresh(force=force_after, status_message=success_message)
            else:
                if on_failure is not None:
                    on_failure()
                self._set_status("操作失败，请查看最近操作")
                messagebox.showerror(
                    "操作失败",
                    output or "命令执行失败，请查看最近操作。",
                    parent=self.root,
                )

        def failed(exc: Exception) -> None:
            self._set_busy(-1)
            if on_failure is not None:
                on_failure()
            message = str(exc) or exc.__class__.__name__
            self._set_status(f"操作失败：{message}")
            self._log(f"操作失败：{message}")
            messagebox.showerror("操作失败", message, parent=self.root)

        self._worker.submit(work, done, failed)

    def _start(self) -> None:
        self._run_cli(["start"], "调度器已启动；开机自启状态保持不变。")

    def _stop(self) -> None:
        self._run_cli(["stop"], "调度器已停止；开机自启设置保持不变。")

    def _toggle_autostart(self) -> None:
        if self._busy_count or self.state is None:
            return
        enable = bool(self.autostart_var.get())
        previous = self.state.startup_enabled
        if enable == previous:
            return

        def restore_checkbox() -> None:
            self.autostart_var.set(previous)

        if enable:
            self._run_cli(
                ["autostart", "enable"],
                "已开启开机自启动；下次登录 Windows 时生效。",
                on_failure=restore_checkbox,
            )
        else:
            self._run_cli(
                ["autostart", "disable"],
                "已关闭开机自启动；当前调度不受影响。",
                on_failure=restore_checkbox,
            )

    def _apply_now(self) -> None:
        self._run_cli(["apply"], "已按当前日程应用主题和背景。")

    def _manual_refresh(self) -> None:
        if self._busy_count or self._refresh_inflight:
            return
        self._generation += 1
        self._log("手动刷新：重新读取位置并计算太阳日程…")
        self._request_refresh(force=True, status_message="状态已刷新")

    def _edit_location(self) -> None:
        if self._busy_count or self.state is None:
            return
        dialog = LocationDialog(self.root, self.state.config)
        self.root.wait_window(dialog)
        if dialog.result is not None:
            self._log("正在更新位置并重新计算太阳日程…")
            self._run_cli(dialog.result, "位置已更新，太阳日程已重新计算。")

    def _choose_background(self, mode: str) -> None:
        if self._busy_count or self.state is None:
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            title=f"选择{mode_name(mode)}模式背景",
            filetypes=[
                ("图片", "*.bmp *.jpg *.jpeg *.png"),
                ("所有文件", "*.*"),
            ],
        )
        if not path:
            return
        self._store_background(mode, path)

    def _clear_background(self, mode: str) -> None:
        if self._busy_count or self.state is None:
            return
        if not messagebox.askyesno(
            f"清除{mode_name(mode)}背景",
            f"清除后，{mode_name(mode)}模式将保持系统当前壁纸。继续？",
            parent=self.root,
        ):
            return
        self._store_background(mode, "")

    def _store_background(self, mode: str, path: str) -> None:
        if self._busy_count or self.state is None:
            return
        self._generation += 1
        self._set_busy(1)
        self._set_status("正在保存桌面背景…")
        config_path = self.config_path

        def work() -> ScheduleConfig:
            return set_mode_background(config_path, mode, path)

        def done(_config: ScheduleConfig) -> None:
            self._set_busy(-1)
            if path:
                message = f"已保存{mode_name(mode)}模式背景：{_shorten_path(path)}"
            else:
                message = f"已清除{mode_name(mode)}模式背景。"
            running = bool(self.state is not None and self.state.daemon_running)
            if running:
                message += " 调度器运行中，将在下个检查周期应用。"
            else:
                message += " 点击「立即应用」可马上生效。"
            self._log(message)
            self._request_refresh(force=False, status_message=message)

        def failed(exc: Exception) -> None:
            self._set_busy(-1)
            message = str(exc) or exc.__class__.__name__
            self._set_status(f"背景设置失败：{message}")
            self._log(f"背景设置失败：{message}")
            messagebox.showerror("背景设置失败", message, parent=self.root)

        self._worker.submit(work, done, failed)

    def _open_log(self) -> None:
        log_path = self.controller.log_path
        if not log_path.exists():
            messagebox.showinfo(
                "调度日志",
                "日志文件尚未生成。启动调度器后会写入同目录的 auto-theme.log。",
                parent=self.root,
            )
            return
        try:
            os.startfile(str(log_path))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror("无法打开日志", str(exc), parent=self.root)

    def _open_config_folder(self) -> None:
        try:
            os.startfile(str(self.config_path.parent))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror("无法打开配置目录", str(exc), parent=self.root)


def location_description_for_log(state: DashboardState) -> str:
    location = state.location
    if location.source == "auto":
        title = "Windows 自动定位"
    else:
        title = location.label or "自定义位置"
    return f"{title} ({location.latitude:.4f}, {location.longitude:.4f})"


def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auto Theme Scheduler desktop dashboard")
    parser.add_argument(
        "--config",
        default=str(default_config_path()),
        help="path to config.json (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    config_path = Path(args.config).expanduser().resolve()
    _enable_dpi_awareness()
    root = tk.Tk()
    root.minsize(980, 820)
    width = 1080
    height = 920
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    left = max(0, (screen_width - width) // 2)
    top = max(0, (screen_height - height) // 3)
    root.geometry(f"{width}x{height}+{left}+{top}")
    app = AutoThemeApp(root, config_path)
    try:
        root.mainloop()
    finally:
        app.shutdown()
        try:
            root.destroy()
        except tk.TclError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
