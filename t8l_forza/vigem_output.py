"""Virtual Xbox 360 Controller output using vgamepad (ViGEmBus) + HidHide helpers."""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Set, Tuple

import vgamepad as vg

XUSB_BUTTON_MAP: Dict[str, int] = {
    "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
    "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
    "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
    "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
    "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
    "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
    "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
    "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
    "LS": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
    "RS": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
    "DPAD_UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
    "DPAD_DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
    "DPAD_LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
    "DPAD_RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
}

HIDHIDE_CLI_CANDIDATES = (
    Path(r"C:\Program Files\Nefarius Software Solutions\HidHide\x64\HidHideCLI.exe"),
    Path(r"C:\Program Files\Nefarius Software Solutions\HidHide\HidHideCLI.exe"),
)


@dataclass
class XboxOutputState:
    """Normalized Xbox 360 controller state ready for ViGEm or UI preview."""

    left_x: float = 0.0
    left_y: float = 0.0
    right_x: float = 0.0
    right_y: float = 0.0
    left_trigger: float = 0.0
    right_trigger: float = 0.0
    pressed_buttons: Set[str] = field(default_factory=set)


class XboxOutputBackend(Protocol):
    """Protocol for virtual Xbox output backends."""

    @property
    def is_connected(self) -> bool: ...
    def connect(self) -> Tuple[bool, str]: ...
    def disconnect(self) -> None: ...
    def apply_state(self, state: XboxOutputState) -> None: ...


def check_vigembus_driver() -> Tuple[bool, str]:
    """Check if the Nefarius ViGEmBus kernel service is installed and running."""
    try:
        result = subprocess.run(
            ["sc.exe", "query", "vigembus"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (result.stdout or "") + (result.stderr or "")
        if result.returncode == 0 and "RUNNING" in out:
            return True, "ViGEmBus driver is installed and running."
        if result.returncode == 0:
            return False, "ViGEmBus driver is installed but not running."
        return False, "ViGEmBus driver is not installed."
    except Exception as exc:
        return False, f"Unable to query ViGEmBus service: {exc}"


def install_vigembus_via_winget() -> Tuple[bool, str]:
    """Attempt to install ViGEmBus using Windows winget."""
    try:
        result = subprocess.run(
            [
                "winget",
                "install",
                "--id",
                "ViGEm.ViGEmBus",
                "-e",
                "--source",
                "winget",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode == 0:
            return True, "ViGEmBus installed successfully! Please restart the bridge."
        msg = (result.stderr or result.stdout or "").strip()
        return False, f"winget returned code {result.returncode}: {msg}"
    except Exception as exc:
        return False, f"Failed to run winget: {exc}"


def find_hidhide_cli() -> Optional[Path]:
    """Return path to HidHideCLI.exe if Nefarius HidHide is installed."""
    for candidate in HIDHIDE_CLI_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def check_hidhide_status() -> Tuple[bool, bool, str]:
    """Return (installed, cloak_active, summary_message) for HidHide."""
    cli = find_hidhide_cli()
    if cli is None:
        return False, False, "HidHide not installed (recommended to stop Forza double-input glitching)."
    try:
        res = subprocess.run(
            [str(cli), "--cloak-state"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = ((res.stdout or "") + (res.stderr or "")).strip().lower()
        cloak_on = "--cloak-on" in out or "true" in out
        if cloak_on:
            return True, True, "HidHide active (raw T8L hidden from Forza)."
        return True, False, "HidHide installed, cloaking OFF."
    except Exception as exc:
        return True, False, f"HidHide installed (check failed: {exc})."


def install_hidhide_via_winget() -> Tuple[bool, str]:
    """Install Nefarius HidHide via winget (usually requires reboot afterwards)."""
    try:
        result = subprocess.run(
            [
                "winget",
                "install",
                "--id",
                "Nefarius.HidHide",
                "-e",
                "--source",
                "winget",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode == 0:
            return True, (
                "HidHide installed! If 'Hide T8L from Forza' fails or Forza still glitches, "
                "reboot Windows once so the HidHide kernel filter loads, then click 'Hide T8L from Forza'."
            )
        msg = (result.stderr or result.stdout or "").strip()
        return False, f"winget returned code {result.returncode}: {msg}"
    except Exception as exc:
        return False, f"Failed to run winget: {exc}"


def _find_t8l_hid_instance_ids() -> List[str]:
    """Find HID game controller device instance IDs for the physical RC radio (excluding Xbox/ViGEm)."""
    ps_cmd = (
        "Get-PnpDevice -Status OK -Class HIDClass -ErrorAction SilentlyContinue | "
        "Where-Object { "
        "$_.InstanceId -like 'HID\\*' -and "
        "$_.InstanceId -notlike '*VID_045E*' -and "
        "($_.FriendlyName -like '*game controller*' -or $_.InstanceId -like '*VID_03EB&PID_6200*' -or $_.InstanceId -like '*VID_0483*' -or $_.InstanceId -like '*VID_1209*') "
        "} | Select-Object -ExpandProperty InstanceId"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_cmd],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=6,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return [line.strip() for line in (res.stdout or "").splitlines() if line.strip()]


def _run_elevated_hidhide_cmd(lines: List[str], log_name: str = "t8l_hidhide_setup.log") -> Tuple[int, str]:
    """Write and run an elevated .cmd script for HidHideCLI and return (exit_code, log_text)."""
    import tempfile

    log_path = Path(tempfile.gettempdir()) / log_name
    script_lines = ["@echo off", f'echo Running HidHide command... > "{log_path}"']
    for line in lines:
        script_lines.append(f'{line} >> "{log_path}" 2>&1')

    cmd_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".cmd", delete=False, encoding="utf-8") as f:
            f.write("\r\n".join(script_lines) + "\r\n")
            cmd_path = Path(f.name)

        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', '\"{cmd_path}\"' -Verb RunAs -Wait",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
        log_detail = ""
        if log_path.exists():
            log_detail = log_path.read_text(encoding="utf-8", errors="ignore").strip()
        return res.returncode, (log_detail or (res.stderr or res.stdout).strip())
    finally:
        if cmd_path is not None:
            try:
                cmd_path.unlink(missing_ok=True)
            except Exception:
                pass


def configure_hidhide_for_t8l() -> Tuple[bool, str]:
    """Allowlist this Python runtime in HidHide and cloak the raw T8L HID device from games."""
    cli = find_hidhide_cli()
    if cli is None:
        return False, "HidHideCLI.exe not found. Install HidHide first."

    instance_ids = _find_t8l_hid_instance_ids()
    if not instance_ids:
        return False, "No RadioMaster T8L HID game controller found. Plug in your T8L first."

    exe_paths = {
        Path(sys.executable).resolve(),
        Path(sys.executable).resolve().with_name("python.exe"),
        Path(sys.executable).resolve().with_name("pythonw.exe"),
        Path(sys.base_prefix).resolve() / "python.exe",
        Path(sys.base_prefix).resolve() / "pythonw.exe",
    }
    valid_exes = [str(p) for p in exe_paths if p.exists()]

    lines: List[str] = [f'"{cli}" --inv-off < NUL']
    for exe in valid_exes:
        lines.append(f'"{cli}" --app-reg "{exe}" < NUL')
    for dev_id in instance_ids:
        lines.append(f'"{cli}" --dev-hide "{dev_id}" < NUL')
    lines.append(f'"{cli}" --cloak-on < NUL')
    lines.append(f'"{cli}" --cloak-state < NUL')

    try:
        rc, detail = _run_elevated_hidhide_cmd(lines)
        _installed, cloak_on, status_msg = check_hidhide_status()
        if rc == 0 and cloak_on:
            return True, f"HidHide ACTIVE! Hidden {len(instance_ids)} raw T8L device(s) ({instance_ids[0]}) from Forza Horizon 6. Restart Forza if it is open."
        return False, f"HidHide cloaking is still OFF ({status_msg}). {detail}"
    except Exception as exc:
        return False, f"HidHide configuration cancelled or failed: {exc}"


def disable_hidhide_cloak() -> Tuple[bool, str]:
    """Turn HidHide cloaking OFF so FPV simulators (Liftoff, VelociDrone, etc.) see the raw T8L."""
    cli = find_hidhide_cli()
    if cli is None:
        return False, "HidHideCLI.exe not found."

    lines = [
        f'"{cli}" --cloak-off < NUL',
        f'"{cli}" --cloak-state < NUL',
    ]
    try:
        rc, detail = _run_elevated_hidhide_cmd(lines)
        _installed, cloak_on, status_msg = check_hidhide_status()
        if rc == 0 and not cloak_on:
            return True, "HidHide OFF — your RadioMaster T8L is now visible to Liftoff and other FPV sims! Restart Liftoff if it is open."
        return False, f"Could not disable HidHide ({status_msg}). {detail}"
    except Exception as exc:
        return False, f"HidHide toggle cancelled or failed: {exc}"


class ViGEmXboxBackend:
    """Emulates a physical Xbox 360 controller on Windows via ViGEmBus."""

    def __init__(self) -> None:
        self._gamepad: Optional[vg.VX360Gamepad] = None
        self._last_pressed: Set[str] = set()
        self._last_report_tuple: Optional[Tuple[int, int, int, int, int, int, Tuple[str, ...]]] = None
        self._last_update_ts: float = 0.0

    @property
    def is_connected(self) -> bool:
        return self._gamepad is not None

    def connect(self) -> Tuple[bool, str]:
        """Plug in the virtual Xbox 360 controller."""
        if self._gamepad is not None:
            return True, "Virtual Xbox 360 controller active."
        try:
            self._gamepad = vg.VX360Gamepad()
            self._last_pressed = set()
            self._last_report_tuple = None
            self._last_update_ts = 0.0
            return True, "Virtual Xbox 360 controller connected."
        except Exception as exc:
            self._gamepad = None
            return False, f"ViGEmBus error: {exc}"

    def disconnect(self) -> None:
        """Reset inputs and unplug the virtual Xbox 360 controller."""
        if self._gamepad is not None:
            try:
                self._gamepad.reset()
                self._gamepad.update()
            except Exception:
                pass
            self._gamepad = None
            self._last_pressed = set()
            self._last_report_tuple = None

    def apply_state(self, state: XboxOutputState) -> None:
        """Push Xbox 360 state to ViGEmBus only when report values change (or on 250ms keepalive)."""
        gp = self._gamepad
        if gp is None:
            return

        lx = max(-32768, min(32767, round(state.left_x * 32767)))
        ly = max(-32768, min(32767, round(state.left_y * 32767)))
        rx = max(-32768, min(32767, round(state.right_x * 32767)))
        ry = max(-32768, min(32767, round(state.right_y * 32767)))
        lt = max(0, min(255, round(state.left_trigger * 255)))
        rt = max(0, min(255, round(state.right_trigger * 255)))
        btns_key = tuple(sorted(state.pressed_buttons))

        report_tuple = (lx, ly, rx, ry, lt, rt, btns_key)
        now = time.monotonic()
        if report_tuple == self._last_report_tuple and (now - self._last_update_ts) < 0.25:
            return

        gp.left_joystick(x_value=lx, y_value=ly)
        gp.right_joystick(x_value=rx, y_value=ry)
        gp.left_trigger(value=lt)
        gp.right_trigger(value=rt)

        to_press = state.pressed_buttons - self._last_pressed
        to_release = self._last_pressed - state.pressed_buttons

        for btn in to_press:
            code = XUSB_BUTTON_MAP.get(btn)
            if code is not None:
                gp.press_button(button=code)
        for btn in to_release:
            code = XUSB_BUTTON_MAP.get(btn)
            if code is not None:
                gp.release_button(button=code)

        self._last_pressed = set(state.pressed_buttons)
        self._last_report_tuple = report_tuple
        self._last_update_ts = now
        gp.update()
