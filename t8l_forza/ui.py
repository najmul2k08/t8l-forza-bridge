"""Modern dark-themed Tkinter desktop UI for T8L Forza Bridge."""

from __future__ import annotations

import copy
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from typing import Dict, List, Optional, Tuple

from t8l_forza import __app_name__, __version__
from t8l_forza.bridge import BridgeController, BridgeTelemetry
from t8l_forza.curves import apply_anti_deadzone, apply_deadzone_and_saturation, apply_rc_expo
from t8l_forza.models import (
    SOURCE_TYPES,
    THROTTLE_MODES,
    TRIGGER_MODES,
    XBOX_BUTTONS,
    ButtonBinding,
    ControllerProfile,
    RoleAxisConfig,
)
from t8l_forza.presets import build_builtin_presets
from t8l_forza.vigem_output import (
    check_hidhide_status,
    check_vigembus_driver,
    configure_hidhide_for_t8l,
    disable_hidhide_cloak,
    install_hidhide_via_winget,
    install_vigembus_via_winget,
)

BG = "#11161d"
CARD = "#19212c"
CARD_ALT = "#202a38"
BORDER = "#2d3a4b"
TEXT = "#eef2f7"
MUTED = "#93a3b8"
ACCENT = "#ff3b6b"
GREEN = "#00d28a"
AMBER = "#f5a623"
BLUE = "#3b82f6"


class T8LForzaApp:
    """Main desktop window for configuring and running the T8L -> Xbox 360 bridge."""

    def __init__(self, root: tk.Tk, profiles_dir: Path) -> None:
        self.root = root
        self.profiles_dir = profiles_dir
        self.profiles_dir.mkdir(parents=True, exist_ok=True)

        self.builtin_presets = build_builtin_presets()
        self.profile = self._load_initial_profile()

        self.bridge = BridgeController(self.profile)
        self.bridge.start_worker()

        # Interactive capture state ("axis_role" or "button_bind")
        self._capture_mode: Optional[str] = None
        self._capture_target: Optional[str] = None
        self._capture_baseline_axes: List[float] = []
        self._capture_baseline_buttons: List[bool] = []
        self._capture_baseline_hats: List[Tuple[int, int]] = []
        self._capture_deadline: float = 0.0

        self._range_sweeping = False
        self._syncing_ui = False
        self._last_device_labels: List[str] = []

        self._configure_window()
        self._apply_dark_style()
        self._build_layout()
        self._load_profile_into_ui(self.profile)
        self._refresh_vigem_status()
        self._refresh_hidhide_status()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._schedule_ui_tick()

    def _configure_window(self) -> None:
        self.root.title(f"{__app_name__} v{__version__} — RadioMaster T8L to Forza Horizon 6")
        self.root.geometry("1160x780")
        self.root.minsize(1020, 680)
        self.root.configure(bg=BG)

    def _apply_dark_style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")

        style.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD_ALT, borderwidth=0)
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD, relief="flat")
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 15, "bold"))
        style.configure("Heading.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 11, "bold"))

        style.configure(
            "TButton",
            background=CARD_ALT,
            foreground=TEXT,
            padding=(10, 6),
            font=("Segoe UI", 9, "bold"),
        )
        style.map("TButton", background=[("active", "#2d3b4e"), ("disabled", "#171d26")])

        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="#ffffff",
            padding=(14, 8),
            font=("Segoe UI", 10, "bold"),
        )
        style.map("Accent.TButton", background=[("active", "#ff557f")])

        style.configure(
            "Start.TButton",
            background=GREEN,
            foreground="#091510",
            padding=(14, 8),
            font=("Segoe UI", 10, "bold"),
        )
        style.map("Start.TButton", background=[("active", "#1ee39e")])

        style.configure("TCombobox", fieldbackground=CARD_ALT, background=CARD_ALT, foreground=TEXT, padding=5)
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", CARD_ALT)],
            selectbackground=[("readonly", BLUE)],
            selectforeground=[("readonly", "#ffffff")],
        )

        style.configure("TCheckbutton", background=CARD, foreground=TEXT, font=("Segoe UI", 9))
        style.map("TCheckbutton", background=[("active", CARD)])

        style.configure("TNotebook", background=BG, tabmargins=[0, 4, 0, 0])
        style.configure("TNotebook.Tab", background=CARD_ALT, foreground=MUTED, padding=(14, 8), font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", TEXT)])

    def _load_initial_profile(self) -> ControllerProfile:
        last_used = self.profiles_dir / "last_used.json"
        if last_used.exists():
            try:
                return ControllerProfile.load(last_used)
            except Exception:
                pass
        first = next(iter(self.builtin_presets.values()))
        return copy.deepcopy(first)

    def _list_saved_profiles(self) -> Dict[str, Path]:
        out: Dict[str, Path] = {}
        for p in sorted(self.profiles_dir.glob("*.json")):
            if p.name == "last_used.json":
                continue
            out[p.stem] = p
        return out

    def _build_layout(self) -> None:
        # Top control bar
        top = tk.Frame(self.root, bg=BG, padx=14, pady=10)
        top.pack(fill="x")

        left_top = tk.Frame(top, bg=BG)
        left_top.pack(side="left", fill="x", expand=True)

        ttk.Label(left_top, text="T8L FORZA BRIDGE", style="Title.TLabel").pack(side="left")
        self.t8l_badge = tk.Label(
            left_top,
            text="  WAITING FOR T8L USB  ",
            bg="#3b2614",
            fg=AMBER,
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=4,
        )
        self.t8l_badge.pack(side="left", padx=(12, 8))

        self.vigem_badge = tk.Label(
            left_top,
            text="  Checking ViGEmBus...  ",
            bg=CARD_ALT,
            fg=MUTED,
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=4,
        )
        self.vigem_badge.pack(side="left", padx=4)

        self.install_vigem_btn = ttk.Button(
            left_top, text="Install ViGEmBus", command=self._on_install_vigem
        )

        self.hidhide_badge = tk.Label(
            left_top,
            text="  Checking HidHide...  ",
            bg=CARD_ALT,
            fg=MUTED,
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=4,
        )
        self.hidhide_badge.pack(side="left", padx=4)

        self.hidhide_btn = ttk.Button(
            left_top, text="Fix Forza Glitch (HidHide)", command=self._on_hidhide_action
        )
        self.hidhide_btn.pack(side="left", padx=4)

        right_top = tk.Frame(top, bg=BG)
        right_top.pack(side="right")

        self.hz_label = tk.Label(right_top, text="0 Hz", bg=BG, fg=MUTED, font=("Consolas", 9))
        self.hz_label.pack(side="left", padx=10)

        self.toggle_btn = ttk.Button(
            right_top,
            text="▶  START XBOX OUTPUT",
            style="Start.TButton",
            command=self._toggle_output,
        )
        self.toggle_btn.pack(side="left")

        # Device + Profile bar
        subbar = tk.Frame(self.root, bg=CARD, padx=14, pady=8, highlightbackground=BORDER, highlightthickness=1)
        subbar.pack(fill="x", padx=14, pady=(0, 10))

        ttk.Label(subbar, text="Controller:", style="Card.TLabel").pack(side="left")
        self.device_var = tk.StringVar(value="Auto-Detect (RadioMaster T8L)")
        self.device_combo = ttk.Combobox(subbar, textvariable=self.device_var, state="readonly", width=36)
        self.device_combo.pack(side="left", padx=(6, 6))
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)

        ttk.Button(subbar, text="Refresh", command=self.bridge.request_device_refresh).pack(side="left", padx=(0, 18))

        ttk.Label(subbar, text="Preset / Profile:", style="Card.TLabel").pack(side="left")
        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(subbar, textvariable=self.profile_var, state="readonly", width=44)
        self.profile_combo.pack(side="left", padx=(6, 6))
        self.profile_combo.bind("<<ComboboxSelected>>", self._on_profile_selected)
        self._refresh_profile_choices()

        ttk.Button(subbar, text="Save As...", command=self._on_save_profile_as).pack(side="left", padx=3)
        ttk.Button(subbar, text="Reset", command=self._on_reset_preset).pack(side="left", padx=3)

        # Main split: Left = Live Telemetry, Right = Configuration Tabs
        main = tk.Frame(self.root, bg=BG, padx=14)
        main.pack(fill="both", expand=True, pady=(0, 12))

        self.telemetry_panel = tk.Frame(main, bg=CARD, width=360, padx=12, pady=12, highlightbackground=BORDER, highlightthickness=1)
        self.telemetry_panel.pack(side="left", fill="y", padx=(0, 12))
        self.telemetry_panel.pack_propagate(False)
        self._build_telemetry_panel(self.telemetry_panel)

        right_panel = tk.Frame(main, bg=BG)
        right_panel.pack(side="left", fill="both", expand=True)

        self.notebook = ttk.Notebook(right_panel)
        self.notebook.pack(fill="both", expand=True)

        self.tab_drive = tk.Frame(self.notebook, bg=CARD, padx=14, pady=12)
        self.tab_buttons = tk.Frame(self.notebook, bg=CARD, padx=14, pady=12)
        self.tab_cal = tk.Frame(self.notebook, bg=CARD, padx=14, pady=12)
        self.tab_guide = tk.Frame(self.notebook, bg=CARD, padx=14, pady=12)

        self.notebook.add(self.tab_drive, text="  Drive & Steering  ")
        self.notebook.add(self.tab_buttons, text="  Switches & Buttons  ")
        self.notebook.add(self.tab_cal, text="  Calibration  ")
        self.notebook.add(self.tab_guide, text="  Forza Horizon 6 Guide  ")

        self._build_drive_tab(self.tab_drive)
        self._build_buttons_tab(self.tab_buttons)
        self._build_calibration_tab(self.tab_cal)
        self._build_guide_tab(self.tab_guide)

        # Status bar
        self.status_var = tk.StringVar(value="Ready.")
        status_bar = tk.Label(
            self.root,
            textvariable=self.status_var,
            bg="#0b0f14",
            fg=MUTED,
            anchor="w",
            padx=14,
            pady=6,
            font=("Segoe UI", 9),
        )
        status_bar.pack(fill="x", side="bottom")

    def _build_telemetry_panel(self, parent: tk.Frame) -> None:
        ttk.Label(parent, text="LIVE TELEMETRY", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            parent,
            text="Move T8L sticks & switches to verify before launching Forza.",
            style="Muted.TLabel",
            wraplength=330,
        ).pack(anchor="w", pady=(2, 10))

        # Xbox Output Visual Canvas
        ttk.Label(parent, text="Virtual Xbox 360 Output", style="Card.TLabel").pack(anchor="w")
        self.xbox_canvas = tk.Canvas(parent, width=332, height=190, bg="#10161e", highlightthickness=1, highlightbackground=BORDER)
        self.xbox_canvas.pack(pady=(4, 10))

        # Active Xbox Buttons Pill Grid
        ttk.Label(parent, text="Active Xbox Buttons", style="Card.TLabel").pack(anchor="w")
        btn_grid = tk.Frame(parent, bg=CARD)
        btn_grid.pack(fill="x", pady=(4, 10))
        self._xbox_btn_pills: Dict[str, tk.Label] = {}
        short_names = [
            ("A", "A"), ("B", "B"), ("X", "X"), ("Y", "Y"),
            ("LB", "LB"), ("RB", "RB"), ("START", "MENU"), ("BACK", "VIEW"),
            ("LS", "LS"), ("RS", "RS"), ("DPAD_UP", "UP"), ("DPAD_DOWN", "DN"),
            ("DPAD_LEFT", "LT"), ("DPAD_RIGHT", "RT"),
        ]
        for idx, (key, label) in enumerate(short_names):
            lbl = tk.Label(
                btn_grid,
                text=label,
                bg=CARD_ALT,
                fg=MUTED,
                font=("Segoe UI", 8, "bold"),
                width=5,
                pady=3,
            )
            lbl.grid(row=idx // 7, column=idx % 7, padx=2, pady=2)
            self._xbox_btn_pills[key] = lbl

        # Raw T8L Axes Monitor
        ttk.Label(parent, text="Raw RadioMaster T8L Axes", style="Card.TLabel").pack(anchor="w", pady=(4, 2))
        self.raw_axes_canvas = tk.Canvas(parent, width=332, height=195, bg="#10161e", highlightthickness=1, highlightbackground=BORDER)
        self.raw_axes_canvas.pack(pady=(2, 8))

        self.raw_btn_label = tk.Label(
            parent,
            text="Raw Buttons Active: None",
            bg=CARD,
            fg=MUTED,
            font=("Consolas", 9),
            anchor="w",
            wraplength=330,
            justify="left",
        )
        self.raw_btn_label.pack(fill="x")

    def _build_drive_tab(self, parent: tk.Frame) -> None:
        # Throttle Mode
        mode_frame = tk.Frame(parent, bg=CARD)
        mode_frame.pack(fill="x", pady=(0, 10))
        ttk.Label(mode_frame, text="Throttle & Brake Mode:", style="Heading.TLabel").pack(anchor="w")

        self.throttle_mode_var = tk.StringVar()
        mode_row = tk.Frame(mode_frame, bg=CARD)
        mode_row.pack(fill="x", pady=(4, 0))
        for code, text in THROTTLE_MODES:
            rb = tk.Radiobutton(
                mode_row,
                text=text,
                variable=self.throttle_mode_var,
                value=code,
                bg=CARD,
                fg=TEXT,
                selectcolor=CARD_ALT,
                activebackground=CARD,
                activeforeground=TEXT,
                font=("Segoe UI", 9),
                command=self._on_drive_setting_changed,
            )
            rb.pack(side="left", padx=(0, 14))

        # Axis assignment table
        assign_frame = tk.Frame(parent, bg=CARD_ALT, padx=10, pady=10)
        assign_frame.pack(fill="x", pady=(4, 12))

        headers = ["Forza Control", "T8L Axis", "Auto", "Invert", "Deadzone", "Anti-DZ", "Expo", "Sensitivity", "Smoothing"]
        for c, h in enumerate(headers):
            tk.Label(assign_frame, text=h, bg=CARD_ALT, fg=MUTED, font=("Segoe UI", 8, "bold")).grid(
                row=0, column=c, padx=4, pady=(0, 6), sticky="w"
            )

        axis_choices = ["None"] + [f"Axis {i}" for i in range(10)]
        self._role_widgets: Dict[str, dict] = {}
        roles = [
            ("steering", "Steering (LS X)"),
            ("left_y", "Map / Menu Up/Down (LS Y)"),
            ("throttle", "Throttle / Gas (RT)"),
            ("brake", "Brake Axis (LT)"),
            ("camera_x", "Look Left/Right (RS X)"),
            ("camera_y", "Look Up/Down (RS Y)"),
        ]

        for r_idx, (role_key, role_label) in enumerate(roles, start=1):
            tk.Label(assign_frame, text=role_label, bg=CARD_ALT, fg=TEXT, font=("Segoe UI", 9, "bold")).grid(
                row=r_idx, column=0, padx=4, pady=5, sticky="w"
            )
            axis_var = tk.StringVar(value="None")
            combo = ttk.Combobox(assign_frame, textvariable=axis_var, values=axis_choices, state="readonly", width=8)
            combo.grid(row=r_idx, column=1, padx=3, pady=4)
            combo.bind("<<ComboboxSelected>>", lambda _e: self._on_drive_setting_changed())

            detect_btn = ttk.Button(
                assign_frame,
                text="Wiggle",
                width=6,
                command=lambda rk=role_key: self._start_axis_capture(rk),
            )
            detect_btn.grid(row=r_idx, column=2, padx=3, pady=4)

            inv_var = tk.BooleanVar(value=False)
            inv_chk = tk.Checkbutton(
                assign_frame,
                variable=inv_var,
                bg=CARD_ALT,
                selectcolor=CARD,
                activebackground=CARD_ALT,
                command=self._on_drive_setting_changed,
            )
            inv_chk.grid(row=r_idx, column=3, padx=4)

            dz_var = tk.DoubleVar(value=0.02)
            adz_var = tk.DoubleVar(value=0.05)
            expo_var = tk.DoubleVar(value=0.15)
            sens_var = tk.DoubleVar(value=1.0)
            smooth_var = tk.DoubleVar(value=0.0)

            for col, (var, lo, hi, res) in enumerate(
                [
                    (dz_var, 0.0, 0.30, 0.01),
                    (adz_var, 0.0, 0.25, 0.01),
                    (expo_var, 0.0, 0.85, 0.05),
                    (sens_var, 0.3, 1.00, 0.05),
                    (smooth_var, 0.0, 0.70, 0.02),
                ],
                start=4,
            ):
                scale = tk.Scale(
                    assign_frame,
                    variable=var,
                    from_=lo,
                    to=hi,
                    resolution=res,
                    orient="horizontal",
                    length=72,
                    bg=CARD_ALT,
                    fg=TEXT,
                    troughcolor=BG,
                    highlightthickness=0,
                    showvalue=True,
                    font=("Consolas", 8),
                    command=lambda _v: self._on_drive_setting_changed(),
                )
                scale.grid(row=r_idx, column=col, padx=2)

            self._role_widgets[role_key] = {
                "axis_var": axis_var,
                "invert_var": inv_var,
                "dz_var": dz_var,
                "adz_var": adz_var,
                "expo_var": expo_var,
                "sens_var": sens_var,
                "smooth_var": smooth_var,
                "detect_btn": detect_btn,
            }

        # Curve preview + explanation
        bottom = tk.Frame(parent, bg=CARD)
        bottom.pack(fill="both", expand=True)

        curve_box = tk.Frame(bottom, bg=CARD)
        curve_box.pack(side="left", padx=(0, 16))
        ttk.Label(curve_box, text="Steering Response Curve Preview", style="Heading.TLabel").pack(anchor="w")
        self.curve_canvas = tk.Canvas(curve_box, width=230, height=160, bg="#10161e", highlightthickness=1, highlightbackground=BORDER)
        self.curve_canvas.pack(pady=(6, 0))

        tips_box = tk.Frame(bottom, bg=CARD)
        tips_box.pack(side="left", fill="both", expand=True)
        ttk.Label(tips_box, text="Quick Tuning Tips", style="Heading.TLabel").pack(anchor="w")
        self.profile_desc_label = tk.Label(
            tips_box,
            text="",
            bg=CARD,
            fg=GREEN,
            wraplength=420,
            justify="left",
            font=("Segoe UI", 9, "bold"),
        )
        self.profile_desc_label.pack(anchor="w", pady=(6, 8))

        tk.Label(
            tips_box,
            text=(
                "• Expo softens steering around center so high-speed driving on short RC gimbals stays smooth.\n"
                "• If pushing UP triggers Brake instead of Gas, check 'Invert' on Throttle.\n"
                "• If steering turns the wrong way, check 'Invert' on Steering.\n"
                "• In 'Center Split' mode, keep Brake Axis = None unless you want an extra brake lever."
            ),
            bg=CARD,
            fg=MUTED,
            justify="left",
            wraplength=430,
            font=("Segoe UI", 9),
        ).pack(anchor="w")

    def _build_buttons_tab(self, parent: tk.Frame) -> None:
        ttk.Label(parent, text="Switch & Button Mappings", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            parent,
            text=(
                "Click 'Auto-Bind' and press a button or flip a 2-pos / 3-pos switch on your T8L. "
                "Use 'pulse' for latching toggle switches (Shift, Pause, Map) and 'hold' for Handbrake or D-Pad."
            ),
            style="Muted.TLabel",
            wraplength=700,
        ).pack(anchor="w", pady=(2, 8))

        container = tk.Frame(parent, bg=CARD)
        container.pack(fill="both", expand=True)

        canvas = tk.Canvas(container, bg=CARD, highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=CARD)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        headers = ["Xbox Action", "Current Mapping", "Auto-Bind", "Source Type", "Index", "Hat Dir", "Mode", ""]
        for c, h in enumerate(headers):
            tk.Label(inner, text=h, bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).grid(
                row=0, column=c, padx=4, pady=(0, 6), sticky="w"
            )

        self._button_rows: Dict[str, dict] = {}
        for idx, (xb_key, xb_label) in enumerate(XBOX_BUTTONS, start=1):
            tk.Label(inner, text=xb_label, bg=CARD, fg=TEXT, font=("Segoe UI", 9, "bold")).grid(
                row=idx, column=0, padx=4, pady=3, sticky="w"
            )
            desc_lbl = tk.Label(inner, text="Unassigned", bg=CARD_ALT, fg=GREEN, width=18, anchor="w", padx=6, font=("Consolas", 8))
            desc_lbl.grid(row=idx, column=1, padx=4, pady=3)

            auto_btn = ttk.Button(inner, text="Auto-Bind", width=10, command=lambda k=xb_key: self._start_button_capture(k))
            auto_btn.grid(row=idx, column=2, padx=3, pady=3)

            stype_var = tk.StringVar(value="none")
            stype_cb = ttk.Combobox(inner, textvariable=stype_var, values=SOURCE_TYPES, state="readonly", width=10)
            stype_cb.grid(row=idx, column=3, padx=3)
            stype_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_button_table_changed())

            sidx_var = tk.IntVar(value=0)
            sidx_sp = tk.Spinbox(
                inner, from_=0, to=31, textvariable=sidx_var, width=4, bg=CARD_ALT, fg=TEXT, buttonbackground=CARD_ALT,
                command=self._on_button_table_changed
            )
            sidx_sp.grid(row=idx, column=4, padx=3)
            sidx_sp.bind("<KeyRelease>", lambda _e: self._on_button_table_changed())

            hat_var = tk.StringVar(value="")
            hat_cb = ttk.Combobox(inner, textvariable=hat_var, values=["", "up", "down", "left", "right"], state="readonly", width=6)
            hat_cb.grid(row=idx, column=5, padx=3)
            hat_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_button_table_changed())

            tmode_var = tk.StringVar(value="hold")
            tmode_cb = ttk.Combobox(inner, textvariable=tmode_var, values=TRIGGER_MODES, state="readonly", width=6)
            tmode_cb.grid(row=idx, column=6, padx=3)
            tmode_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_button_table_changed())

            clr_btn = ttk.Button(inner, text="Clear", width=6, command=lambda k=xb_key: self._clear_button_binding(k))
            clr_btn.grid(row=idx, column=7, padx=3)

            self._button_rows[xb_key] = {
                "desc_lbl": desc_lbl,
                "auto_btn": auto_btn,
                "stype_var": stype_var,
                "sidx_var": sidx_var,
                "hat_var": hat_var,
                "tmode_var": tmode_var,
            }

    def _build_calibration_tab(self, parent: tk.Frame) -> None:
        ttk.Label(parent, text="Gimbal Center & Endpoint Calibration", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            parent,
            text=(
                "If your sticks don't reach 100% or drift slightly when centered, run these two quick steps:\n"
                "1) Leave all centering sticks untouched in the middle, then click 'Capture Center'.\n"
                "2) Click 'Start Range Sweep', move both sticks in full circles & flip aux sliders, then click 'Finish Sweep'."
            ),
            style="Muted.TLabel",
            justify="left",
        ).pack(anchor="w", pady=(4, 12))

        btns = tk.Frame(parent, bg=CARD)
        btns.pack(fill="x", pady=(0, 12))

        ttk.Button(btns, text="1. Capture Center", command=self._on_capture_center).pack(side="left", padx=(0, 8))
        self.sweep_btn = ttk.Button(btns, text="2. Start Range Sweep", style="Accent.TButton", command=self._on_toggle_sweep)
        self.sweep_btn.pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Reset Calibration", command=self._on_reset_calibration).pack(side="left")

        self.cal_text = tk.Text(
            parent,
            height=18,
            bg="#10161e",
            fg=TEXT,
            font=("Consolas", 10),
            relief="flat",
            padx=10,
            pady=10,
        )
        self.cal_text.pack(fill="both", expand=True)
        self.cal_text.configure(state="disabled")

    def _build_guide_tab(self, parent: tk.Frame) -> None:
        ttk.Label(parent, text="How to Play Forza Horizon 6 with RadioMaster T8L", style="Heading.TLabel").pack(anchor="w")
        guide_text = (
            "1. Connect Your RadioMaster T8L in USB Joystick Mode\n"
            "   • Hold the Multi-Function (M) button on the T8L and long-press Power (or plug USB-C\n"
            "     into your PC and choose USB Joystick / Simulator mode).\n"
            "   • Look at the top-left badge in this app: it should turn green and show your T8L.\n\n"
            "2. Choose the Best Preset for Your T8L Springs\n"
            "   • Stock T8L (no spring mod): Pick 'T8L Out-of-Box Racing (Left X Steer + Right Y Gas/Brake)'.\n"
            "     Both Left X and Right Y have centering springs from the factory!\n"
            "   • If Left Stick Y has a centering spring: Pick 'RC Mode 2 Standard'.\n"
            "   • If you want drone-style cruise throttle: Pick 'Drone Throttle'.\n\n"
            "3. Start the Virtual Xbox 360 Controller\n"
            "   • Click 'START XBOX OUTPUT' at the top right.\n"
            "   • Move your sticks and verify Steering, RT (Gas), and LT (Brake) in the left panel.\n\n"
            "4. Recommended Forza Horizon 6 In-Game Settings\n"
            "   • Input Device: Forza will automatically see 'Xbox 360 Controller for Windows'.\n"
            "   • Advanced Controls -> Steering Axis Deadzone Inside: 0, Outside: 100.\n"
            "   • Steering Linearity: 50 (keep linear in-game so this app's RC Expo works cleanly).\n"
            "   • If Forza feels sluggish near center, raise 'Anti-DZ' to 0.05–0.10 and keep Smoothing at 0.\n\n"
            "5. Fixing In-Game Glitching (Double Input)\n"
            "   • If Forza glitches steering/gas/brake while our software preview looks smooth,\n"
            "     Forza (or Steam Input) is reading BOTH the raw 'RADIOMASTER SIM' HID device\n"
            "     and the Virtual Xbox 360 Controller at the same time!\n"
            "   • Fix: Click 'Fix Forza Glitch (HidHide)' at the top of this window to hide the raw\n"
            "     T8L from Forza Horizon 6 (and disable Steam Input for FH6 if launched via Steam)."
        )
        txt = tk.Text(parent, bg="#10161e", fg=TEXT, font=("Segoe UI", 10), relief="flat", padx=12, pady=12, wrap="word")
        txt.insert("1.0", guide_text)
        txt.configure(state="disabled")
        txt.pack(fill="both", expand=True, pady=(8, 0))

    # ------------------------------------------------------------------
    # Profile / UI sync
    # ------------------------------------------------------------------
    def _refresh_profile_choices(self) -> None:
        choices = list(self.builtin_presets.keys())
        saved = self._list_saved_profiles()
        for name in saved:
            choices.append(f"[Saved] {name}")
        self.profile_combo["values"] = choices
        if self.profile.name in choices:
            self.profile_var.set(self.profile.name)
        elif f"[Saved] {self.profile.name}" in choices:
            self.profile_var.set(f"[Saved] {self.profile.name}")

    def _load_profile_into_ui(self, profile: ControllerProfile) -> None:
        self._syncing_ui = True
        try:
            self.profile = copy.deepcopy(profile)
            self.profile.ensure_all_xbox_buttons()
            self.throttle_mode_var.set(self.profile.throttle_mode)
            self.profile_desc_label.configure(text=self.profile.description or "Custom profile")

            role_map: Dict[str, RoleAxisConfig] = {
                "steering": self.profile.steering,
                "left_y": self.profile.left_y,
                "throttle": self.profile.throttle,
                "brake": self.profile.brake,
                "camera_x": self.profile.camera_x,
                "camera_y": self.profile.camera_y,
            }
            for key, role in role_map.items():
                w = self._role_widgets[key]
                w["axis_var"].set("None" if role.axis is None else f"Axis {role.axis}")
                w["invert_var"].set(role.invert)
                w["dz_var"].set(round(role.deadzone, 2))
                w["adz_var"].set(round(getattr(role, "anti_deadzone", 0.0), 2))
                w["expo_var"].set(round(role.expo, 2))
                w["sens_var"].set(round(role.sensitivity, 2))
                w["smooth_var"].set(round(role.smoothing, 2))

            for b in self.profile.buttons:
                row = self._button_rows.get(b.xbox_button)
                if not row:
                    continue
                row["stype_var"].set(b.source_type)
                row["sidx_var"].set(b.source_index)
                row["hat_var"].set(b.hat_dir)
                row["tmode_var"].set(b.trigger_mode)
                row["desc_lbl"].configure(text=b.describe_source())

            self.bridge.update_profile(self.profile)
            self._draw_curve_preview()
            self._update_cal_display()
        finally:
            self._syncing_ui = False

    def _on_drive_setting_changed(self) -> None:
        if self._syncing_ui:
            return
        self.profile.throttle_mode = self.throttle_mode_var.get()

        def _read_role(key: str, existing: RoleAxisConfig) -> RoleAxisConfig:
            w = self._role_widgets[key]
            ax_str = w["axis_var"].get()
            axis = None if ax_str == "None" else int(ax_str.replace("Axis ", ""))
            return RoleAxisConfig(
                axis=axis,
                deadzone=float(w["dz_var"].get()),
                outer_deadzone=existing.outer_deadzone,
                anti_deadzone=float(w["adz_var"].get()),
                expo=float(w["expo_var"].get()),
                sensitivity=float(w["sens_var"].get()),
                smoothing=float(w["smooth_var"].get()),
                invert=bool(w["invert_var"].get()),
            )

        self.profile.steering = _read_role("steering", self.profile.steering)
        self.profile.left_y = _read_role("left_y", self.profile.left_y)
        self.profile.throttle = _read_role("throttle", self.profile.throttle)
        self.profile.brake = _read_role("brake", self.profile.brake)
        self.profile.camera_x = _read_role("camera_x", self.profile.camera_x)
        self.profile.camera_y = _read_role("camera_y", self.profile.camera_y)

        self.bridge.update_profile(self.profile)
        self._draw_curve_preview()

    def _on_button_table_changed(self) -> None:
        if self._syncing_ui:
            return
        new_bindings: List[ButtonBinding] = []
        for xb_key, _ in XBOX_BUTTONS:
            row = self._button_rows[xb_key]
            try:
                idx = max(0, min(31, int(row["sidx_var"].get())))
            except Exception:
                idx = 0
            b = ButtonBinding(
                xbox_button=xb_key,
                source_type=row["stype_var"].get(),
                source_index=idx,
                hat_dir=row["hat_var"].get(),
                trigger_mode=row["tmode_var"].get(),
            )
            row["desc_lbl"].configure(text=b.describe_source())
            new_bindings.append(b)
        self.profile.buttons = new_bindings
        self.bridge.update_profile(self.profile)

    def _clear_button_binding(self, xb_key: str) -> None:
        row = self._button_rows[xb_key]
        row["stype_var"].set("none")
        row["sidx_var"].set(0)
        row["hat_var"].set("")
        self._on_button_table_changed()

    # ------------------------------------------------------------------
    # Interactive capture (wiggle stick / press switch)
    # ------------------------------------------------------------------
    def _start_axis_capture(self, role_key: str) -> None:
        telem = self.bridge.get_telemetry()
        if not telem.input_connected or not telem.raw_axes:
            messagebox.showwarning("No Controller", "Plug in your RadioMaster T8L in USB Joystick mode first.")
            return
        self._capture_mode = "axis_role"
        self._capture_target = role_key
        self._capture_baseline_axes = list(telem.raw_axes)
        self._capture_deadline = time.monotonic() + 5.0
        self.status_var.set(f"Move the stick you want for '{role_key.upper()}' now... (5s)")

    def _start_button_capture(self, xb_key: str) -> None:
        telem = self.bridge.get_telemetry()
        if not telem.input_connected:
            messagebox.showwarning("No Controller", "Plug in your RadioMaster T8L in USB Joystick mode first.")
            return
        self._capture_mode = "button_bind"
        self._capture_target = xb_key
        self._capture_baseline_axes = list(telem.raw_axes)
        self._capture_baseline_buttons = list(telem.raw_buttons)
        self._capture_baseline_hats = list(telem.raw_hats)
        self._capture_deadline = time.monotonic() + 5.0
        self.status_var.set(f"Press a button or flip a switch on your T8L to bind '{xb_key}'... (5s)")

    def _process_capture(self, telem: BridgeTelemetry) -> None:
        if self._capture_mode is None:
            return
        if time.monotonic() > self._capture_deadline:
            self.status_var.set("Auto-detect timed out without input.")
            self._capture_mode = None
            self._capture_target = None
            return

        if self._capture_mode == "axis_role" and self._capture_target:
            best_idx = None
            best_delta = 0.35
            for idx, val in enumerate(telem.raw_axes):
                base = self._capture_baseline_axes[idx] if idx < len(self._capture_baseline_axes) else 0.0
                delta = abs(val - base)
                if delta > best_delta:
                    best_delta = delta
                    best_idx = idx
            if best_idx is not None:
                role_key = self._capture_target
                self._role_widgets[role_key]["axis_var"].set(f"Axis {best_idx}")
                self._capture_mode = None
                self._capture_target = None
                self._on_drive_setting_changed()
                self.status_var.set(f"Bound {role_key} to Axis {best_idx}!")

        elif self._capture_mode == "button_bind" and self._capture_target:
            xb_key = self._capture_target
            row = self._button_rows[xb_key]

            # 1. Check physical buttons
            for idx, pressed in enumerate(telem.raw_buttons):
                was = self._capture_baseline_buttons[idx] if idx < len(self._capture_baseline_buttons) else False
                if pressed and not was:
                    row["stype_var"].set("button")
                    row["sidx_var"].set(idx)
                    row["hat_var"].set("")
                    self._capture_mode = None
                    self._capture_target = None
                    self._on_button_table_changed()
                    self.status_var.set(f"Bound {xb_key} to Button {idx + 1}!")
                    return

            # 2. Check hats
            for idx, hat in enumerate(telem.raw_hats):
                old = self._capture_baseline_hats[idx] if idx < len(self._capture_baseline_hats) else (0, 0)
                if hat != old and hat != (0, 0):
                    hx, hy = hat
                    hdir = "up" if hy > 0 else "down" if hy < 0 else "left" if hx < 0 else "right"
                    row["stype_var"].set("hat")
                    row["sidx_var"].set(idx)
                    row["hat_var"].set(hdir)
                    self._capture_mode = None
                    self._capture_target = None
                    self._on_button_table_changed()
                    self.status_var.set(f"Bound {xb_key} to Hat {idx} {hdir.upper()}!")
                    return

            # 3. Check aux switch mapped as axis jump
            for idx, val in enumerate(telem.raw_axes):
                base = self._capture_baseline_axes[idx] if idx < len(self._capture_baseline_axes) else 0.0
                if abs(val - base) >= 0.45:
                    if val >= 0.5:
                        stype = "axis_high"
                    elif val <= -0.5:
                        stype = "axis_low"
                    else:
                        stype = "axis_mid"
                    row["stype_var"].set(stype)
                    row["sidx_var"].set(idx)
                    row["hat_var"].set("")
                    self._capture_mode = None
                    self._capture_target = None
                    self._on_button_table_changed()
                    self.status_var.set(f"Bound {xb_key} to Axis {idx} ({stype})!")
                    return

    # ------------------------------------------------------------------
    # Actions & Driver checks
    # ------------------------------------------------------------------
    def _refresh_vigem_status(self) -> None:
        ok, msg = check_vigembus_driver()
        if ok:
            self.vigem_badge.configure(text="  ViGEmBus READY  ", bg="#123828", fg=GREEN)
            self.install_vigem_btn.pack_forget()
        else:
            self.vigem_badge.configure(text="  ViGEmBus MISSING  ", bg="#3d1720", fg=ACCENT)
            self.install_vigem_btn.pack(side="left", padx=6)
        self.status_var.set(msg)

    def _on_install_vigem(self) -> None:
        self.install_vigem_btn.configure(state="disabled")
        self.status_var.set("Installing ViGEmBus via winget (approve UAC prompt if shown)...")

        def _worker() -> None:
            ok, msg = install_vigembus_via_winget()
            self.root.after(0, lambda: self._finish_vigem_install(ok, msg))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_vigem_install(self, ok: bool, msg: str) -> None:
        self.install_vigem_btn.configure(state="normal")
        self._refresh_vigem_status()
        if ok:
            messagebox.showinfo("ViGEmBus Installed", msg)
        else:
            messagebox.showwarning("ViGEmBus Install", msg)

    def _refresh_hidhide_status(self) -> None:
        installed, cloak_on, msg = check_hidhide_status()
        if not installed:
            self.hidhide_badge.configure(text="  HidHide: OFF  ", bg="#3b2614", fg=AMBER)
            self.hidhide_btn.configure(text="Install HidHide (Fix Glitch)")
        elif cloak_on:
            self.hidhide_badge.configure(text="  HidHide ACTIVE  ", bg="#123828", fg=GREEN)
            self.hidhide_btn.configure(text="Unhide T8L (for FPV Sims)")
        else:
            self.hidhide_badge.configure(text="  HidHide OFF  ", bg="#1e2d40", fg=BLUE)
            self.hidhide_btn.configure(text="Hide T8L from Forza")
        if msg:
            self.status_var.set(msg)

    def _on_hidhide_action(self) -> None:
        installed, cloak_on, _ = check_hidhide_status()
        self.hidhide_btn.configure(state="disabled")
        if not installed:
            self.status_var.set("Installing Nefarius HidHide via winget (approve UAC prompt if shown)...")

            def _install_worker() -> None:
                ok, msg = install_hidhide_via_winget()
                self.root.after(0, lambda: self._finish_hidhide_action(ok, msg))

            threading.Thread(target=_install_worker, daemon=True).start()
        elif cloak_on:
            self.status_var.set("Turning HidHide OFF so Liftoff and other FPV sims can see your T8L...")

            def _unhide_worker() -> None:
                ok, msg = disable_hidhide_cloak()
                self.root.after(0, lambda: self._finish_hidhide_action(ok, msg))

            threading.Thread(target=_unhide_worker, daemon=True).start()
        else:
            self.status_var.set("Configuring HidHide to hide raw T8L from Forza Horizon 6...")

            def _cfg_worker() -> None:
                ok, msg = configure_hidhide_for_t8l()
                self.root.after(0, lambda: self._finish_hidhide_action(ok, msg))

            threading.Thread(target=_cfg_worker, daemon=True).start()

    def _finish_hidhide_action(self, ok: bool, msg: str) -> None:
        self.hidhide_btn.configure(state="normal")
        self._refresh_hidhide_status()
        self.bridge.request_device_refresh()
        if ok:
            messagebox.showinfo("HidHide Setup", msg)
        else:
            messagebox.showwarning("HidHide Setup", msg)

    def _toggle_output(self) -> None:
        telem = self.bridge.get_telemetry()
        if telem.running:
            self.bridge.disable_xbox_output()
            self.toggle_btn.configure(text="▶  START XBOX OUTPUT", style="Start.TButton")
            self.status_var.set("Virtual Xbox 360 controller disconnected.")
        else:
            ok, msg = self.bridge.enable_xbox_output()
            if ok:
                self.toggle_btn.configure(text="■  STOP XBOX OUTPUT", style="Accent.TButton")
                self.status_var.set("Virtual Xbox 360 controller ACTIVE — ready for Forza Horizon 6!")
            else:
                messagebox.showerror("Cannot Start Xbox Output", msg)
                self._refresh_vigem_status()

    def _on_device_selected(self, _evt=None) -> None:
        sel = self.device_var.get()
        if sel.startswith("Auto-Detect"):
            self.bridge.select_device(None)
            return
        if sel.startswith("["):
            try:
                idx = int(sel.split("]", 1)[0][1:])
                if "Virtual Output" in sel:
                    messagebox.showwarning(
                        "Virtual Output Selected",
                        "Do not select the virtual Xbox 360 controller as input; pick your RadioMaster T8L instead.",
                    )
                    self.device_var.set("Auto-Detect (RadioMaster T8L)")
                    self.bridge.select_device(None)
                    return
                self.bridge.select_device(idx)
            except ValueError:
                pass

    def _on_profile_selected(self, _evt=None) -> None:
        sel = self.profile_var.get()
        if sel in self.builtin_presets:
            # Preserve existing raw axis calibration when switching driving presets
            existing_cal = copy.deepcopy(self.profile.raw_calibrations)
            prof = copy.deepcopy(self.builtin_presets[sel])
            if existing_cal:
                prof.raw_calibrations = existing_cal
            self._load_profile_into_ui(prof)
            self.status_var.set(f"Loaded preset: {sel}")
        elif sel.startswith("[Saved] "):
            stem = sel[len("[Saved] "):]
            path = self.profiles_dir / f"{stem}.json"
            if path.exists():
                self._load_profile_into_ui(ControllerProfile.load(path))
                self.status_var.set(f"Loaded saved profile: {stem}")

    def _on_save_profile_as(self) -> None:
        name = simpledialog.askstring("Save Profile", "Profile name:", parent=self.root)
        if not name:
            return
        safe_name = "".join(c for c in name if c.isalnum() or c in (" ", "-", "_")).strip()
        if not safe_name:
            return
        self.profile.name = safe_name
        path = self.profiles_dir / f"{safe_name}.json"
        self.profile.save(path)
        self._refresh_profile_choices()
        self.profile_var.set(f"[Saved] {safe_name}")
        self.status_var.set(f"Saved profile to {path.name}")

    def _on_reset_preset(self) -> None:
        sel = self.profile_var.get()
        if sel in self.builtin_presets:
            self._load_profile_into_ui(copy.deepcopy(self.builtin_presets[sel]))
        else:
            first = next(iter(self.builtin_presets.values()))
            self._load_profile_into_ui(copy.deepcopy(first))
        self.status_var.set("Profile reset to defaults.")

    # ------------------------------------------------------------------
    # Calibration
    # ------------------------------------------------------------------
    def _on_capture_center(self) -> None:
        updated = self.bridge.capture_center()
        if updated is None:
            messagebox.showwarning("No Controller", "Connect your RadioMaster T8L first.")
            return
        self.profile = updated
        self._update_cal_display()
        self.status_var.set("Captured center positions for all axes!")

    def _on_toggle_sweep(self) -> None:
        if not self._range_sweeping:
            telem = self.bridge.get_telemetry()
            if not telem.input_connected:
                messagebox.showwarning("No Controller", "Connect your RadioMaster T8L first.")
                return
            self.bridge.start_range_calibration()
            self._range_sweeping = True
            self.sweep_btn.configure(text="Finish Sweep & Save")
            self.status_var.set("Sweep sticks to all corners now, then click 'Finish Sweep & Save'.")
        else:
            updated = self.bridge.finish_range_calibration()
            self._range_sweeping = False
            self.sweep_btn.configure(text="2. Start Range Sweep")
            if updated is not None:
                self.profile = updated
                self._update_cal_display()
                self.status_var.set("Saved full min/max stick endpoints!")

    def _on_reset_calibration(self) -> None:
        self.profile = self.bridge.reset_calibration()
        self._range_sweeping = False
        self.sweep_btn.configure(text="2. Start Range Sweep")
        self._update_cal_display()
        self.status_var.set("Axis calibration reset to [-1.0, 0.0, +1.0].")

    def _update_cal_display(self) -> None:
        lines = ["Axis   Min       Center    Max", "-------------------------------------"]
        for i in range(8):
            cal = self.profile.get_axis_calibration(i)
            lines.append(f"Axis {i:<2} {cal.min_val:+7.4f}   {cal.center_val:+7.4f}   {cal.max_val:+7.4f}")
        self.cal_text.configure(state="normal")
        self.cal_text.delete("1.0", "end")
        self.cal_text.insert("1.0", "\n".join(lines))
        self.cal_text.configure(state="disabled")

    # ------------------------------------------------------------------
    # Live UI rendering (~33 FPS)
    # ------------------------------------------------------------------
    def _schedule_ui_tick(self) -> None:
        self._render_tick()
        self.root.after(30, self._schedule_ui_tick)

    def _render_tick(self) -> None:
        telem = self.bridge.get_telemetry()
        self._process_capture(telem)

        if telem.input_connected:
            self.t8l_badge.configure(text=f"  INPUT: {telem.device_name[:26]}  ", bg="#123828", fg=GREEN)
        else:
            self.t8l_badge.configure(text="  WAITING FOR T8L USB  ", bg="#3b2614", fg=AMBER)

        self.hz_label.configure(text=f"{telem.poll_hz:3.0f} Hz")

        # Update device dropdown only when device list changes
        labels = ["Auto-Detect (RadioMaster T8L)"] + [d.display_label for d in telem.available_devices]
        if labels != self._last_device_labels:
            self._last_device_labels = labels
            self.device_combo["values"] = labels
            if self.device_var.get() not in labels:
                self.device_var.set(labels[0])

        self._draw_xbox_visual(telem)
        self._draw_raw_axes(telem)

        # Update Xbox button pills
        pressed = telem.xbox_state.pressed_buttons
        for key, lbl in self._xbox_btn_pills.items():
            if key in pressed:
                lbl.configure(bg=GREEN, fg="#08140e")
            else:
                lbl.configure(bg=CARD_ALT, fg=MUTED)

        active_raw = [str(i + 1) for i, b in enumerate(telem.raw_buttons) if b]
        hat_str = f" | Hats: {telem.raw_hats}" if telem.raw_hats else ""
        self.raw_btn_label.configure(
            text=f"Raw Buttons Active: {', '.join(active_raw) if active_raw else 'None'}{hat_str}"
        )

    def _draw_xbox_visual(self, telem: BridgeTelemetry) -> None:
        c = self.xbox_canvas
        c.delete("all")
        xs = telem.xbox_state

        # Steering center-zero bar
        c.create_text(12, 14, text=f"STEER X: {xs.left_x:+.2f} | MAP Y: {xs.left_y:+.2f}", fill=TEXT, anchor="w", font=("Segoe UI", 9, "bold"))
        bar_x0, bar_x1, bar_y0, bar_y1 = 12, 210, 28, 48
        mid_x = (bar_x0 + bar_x1) / 2
        c.create_rectangle(bar_x0, bar_y0, bar_x1, bar_y1, fill=CARD_ALT, outline=BORDER)
        c.create_line(mid_x, bar_y0, mid_x, bar_y1, fill=MUTED)
        steer_px = mid_x + xs.left_x * ((bar_x1 - bar_x0) / 2)
        c.create_rectangle(min(mid_x, steer_px), bar_y0 + 2, max(mid_x, steer_px), bar_y1 - 2, fill=BLUE, outline="")

        # Gas (RT) bar
        c.create_text(12, 66, text=f"GAS (RT): {xs.right_trigger * 100:3.0f}%", fill=GREEN, anchor="w", font=("Segoe UI", 9, "bold"))
        c.create_rectangle(12, 80, 210, 98, fill=CARD_ALT, outline=BORDER)
        c.create_rectangle(12, 82, 12 + xs.right_trigger * 198, 96, fill=GREEN, outline="")

        # Brake (LT) bar
        c.create_text(12, 116, text=f"BRAKE (LT): {xs.left_trigger * 100:3.0f}%", fill=ACCENT, anchor="w", font=("Segoe UI", 9, "bold"))
        c.create_rectangle(12, 130, 210, 148, fill=CARD_ALT, outline=BORDER)
        c.create_rectangle(12, 132, 12 + xs.left_trigger * 198, 146, fill=ACCENT, outline="")

        # Output mode status text
        out_txt = "VIRTUAL XBOX LIVE" if telem.running else "PREVIEW ONLY (STOPPED)"
        out_col = GREEN if telem.running else AMBER
        c.create_text(12, 172, text=out_txt, fill=out_col, anchor="w", font=("Segoe UI", 9, "bold"))

        # Camera Right Stick 2D pad
        cx, cy, r = 272, 88, 44
        c.create_text(cx, 24, text="CAMERA (RS)", fill=MUTED, font=("Segoe UI", 8, "bold"))
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=CARD_ALT, outline=BORDER)
        c.create_line(cx - r, cy, cx + r, cy, fill=BORDER)
        c.create_line(cx, cy - r, cx, cy + r, fill=BORDER)
        dx = cx + xs.right_x * (r - 6)
        dy = cy - xs.right_y * (r - 6)
        c.create_oval(dx - 6, dy - 6, dx + 6, dy + 6, fill=BLUE, outline="#ffffff")

    def _draw_raw_axes(self, telem: BridgeTelemetry) -> None:
        c = self.raw_axes_canvas
        c.delete("all")
        if not telem.input_connected:
            c.create_text(166, 95, text="Waiting for RadioMaster T8L...\nPlug USB-C in Joystick Mode", fill=MUTED, justify="center", font=("Segoe UI", 10))
            return

        axes = telem.raw_axes[:8]
        for idx, val in enumerate(axes):
            y = 14 + idx * 22
            c.create_text(10, y + 6, text=f"Ax{idx}", fill=MUTED, anchor="w", font=("Consolas", 9))
            x0, x1 = 46, 268
            mid = (x0 + x1) / 2
            c.create_rectangle(x0, y, x1, y + 13, fill=CARD_ALT, outline=BORDER)
            c.create_line(mid, y, mid, y + 13, fill=MUTED)
            px = mid + max(-1.0, min(1.0, val)) * ((x1 - x0) / 2)
            c.create_rectangle(min(mid, px), y + 2, max(mid, px), y + 11, fill=AMBER, outline="")
            c.create_text(274, y + 6, text=f"{val:+.2f}", fill=TEXT, anchor="w", font=("Consolas", 9))

    def _draw_curve_preview(self) -> None:
        c = self.curve_canvas
        c.delete("all")
        w, h = 230, 160
        pad = 16
        c.create_line(pad, h / 2, w - pad, h / 2, fill=BORDER)
        c.create_line(w / 2, pad, w / 2, h - pad, fill=BORDER)
        # Diagonal linear reference
        c.create_line(pad, h - pad, w - pad, pad, fill="#283546", dash=(3, 3))

        st = self.profile.steering
        pts: List[float] = []
        steps = 60
        for i in range(steps + 1):
            x_in = -1.0 + (2.0 * i / steps)
            dz = apply_deadzone_and_saturation(x_in, st.deadzone, st.outer_deadzone)
            curved = apply_rc_expo(dz, st.expo)
            y_out = apply_anti_deadzone(curved, getattr(st, "anti_deadzone", 0.0)) * st.sensitivity
            px = pad + ((x_in + 1.0) * 0.5) * (w - 2 * pad)
            py = (h - pad) - ((y_out + 1.0) * 0.5) * (h - 2 * pad)
            pts.extend([px, py])
        c.create_line(*pts, fill=ACCENT, width=2.5, smooth=True)
        c.create_text(
            pad + 4,
            pad + 6,
            text=f"Expo {st.expo:.2f} | DZ {st.deadzone:.2f} | ADZ {getattr(st, 'anti_deadzone', 0.0):.2f}",
            fill=MUTED,
            anchor="w",
            font=("Consolas", 8),
        )

    def _on_close(self) -> None:
        try:
            self.profile.save(self.profiles_dir / "last_used.json")
        except Exception:
            pass
        self.bridge.shutdown()
        self.root.destroy()


def run_app() -> None:
    """Launch the T8L Forza Bridge desktop GUI."""
    root = tk.Tk()
    profiles_dir = Path(__file__).resolve().parent.parent / "profiles"
    T8LForzaApp(root, profiles_dir=profiles_dir)
    root.mainloop()
