"""Data models and JSON persistence for T8L Forza Bridge profiles."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

XBOX_BUTTONS = [
    ("A", "Handbrake (A)"),
    ("B", "Shift Up (B)"),
    ("X", "Shift Down (X)"),
    ("Y", "Rewind (Y)"),
    ("LB", "Radio / Look Back (LB)"),
    ("RB", "Change Camera (RB)"),
    ("START", "Pause Menu (Menu)"),
    ("BACK", "World Map (View)"),
    ("LS", "Horn (LS Click)"),
    ("RS", "Telemetry / Photo (RS Click)"),
    ("DPAD_UP", "Photo Mode (D-Pad Up)"),
    ("DPAD_DOWN", "Anna / Chat (D-Pad Down)"),
    ("DPAD_LEFT", "Forza Link (D-Pad Left)"),
    ("DPAD_RIGHT", "Quick Action (D-Pad Right)"),
]

XBOX_BUTTON_KEYS = [item[0] for item in XBOX_BUTTONS]

THROTTLE_MODES = [
    ("center_split", "Center Split (Up = Gas, Down = Brake)"),
    ("full_range", "Full-Range Gas (-100%..+100% -> 0..100% Gas)"),
    ("separate_axes", "Separate Gas & Brake Axes"),
]

SOURCE_TYPES = [
    "none",
    "button",
    "axis_high",
    "axis_mid",
    "axis_low",
    "hat",
]

TRIGGER_MODES = ["hold", "pulse"]


@dataclass
class RawAxisCalibration:
    """Physical min/center/max calibration for one raw HID axis."""

    min_val: float = -1.0
    center_val: float = 0.0
    max_val: float = 1.0


@dataclass
class RoleAxisConfig:
    """Mapping and response tuning for a driving or camera axis role."""

    axis: Optional[int] = None
    deadzone: float = 0.02
    outer_deadzone: float = 0.02
    anti_deadzone: float = 0.0
    expo: float = 0.15
    sensitivity: float = 1.0
    smoothing: float = 0.0
    invert: bool = False


@dataclass
class ButtonBinding:
    """Maps a physical T8L button, aux axis zone, or hat direction to an Xbox button."""

    xbox_button: str
    source_type: str = "none"
    source_index: int = 0
    threshold: float = 0.5
    hat_dir: str = ""
    trigger_mode: str = "hold"
    pulse_ms: int = 120

    def describe_source(self) -> str:
        """Return a short human-readable description of the physical binding."""
        if self.source_type == "none":
            return "Unassigned"
        if self.source_type == "button":
            return f"Button {self.source_index + 1} (idx {self.source_index})"
        if self.source_type == "axis_high":
            return f"Axis {self.source_index} > {self.threshold:+.2f}"
        if self.source_type == "axis_low":
            return f"Axis {self.source_index} < {-abs(self.threshold):+.2f}"
        if self.source_type == "axis_mid":
            return f"Axis {self.source_index} Center"
        if self.source_type == "hat":
            return f"Hat {self.source_index} {self.hat_dir.upper()}"
        return self.source_type


@dataclass
class ControllerProfile:
    """Complete mapping, calibration, and curve profile for RadioMaster T8L."""

    name: str = "T8L Default"
    description: str = ""
    preferred_device_name: str = ""
    throttle_mode: str = "center_split"
    steering: RoleAxisConfig = field(
        default_factory=lambda: RoleAxisConfig(
            axis=3, deadzone=0.05, outer_deadzone=0.02, expo=0.35, sensitivity=1.0, smoothing=0.12
        )
    )
    left_y: RoleAxisConfig = field(
        default_factory=lambda: RoleAxisConfig(
            axis=None, deadzone=0.12, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.10, sensitivity=1.0, smoothing=0.0
        )
    )
    throttle: RoleAxisConfig = field(
        default_factory=lambda: RoleAxisConfig(
            axis=1, deadzone=0.06, outer_deadzone=0.02, expo=0.15, sensitivity=1.0, smoothing=0.08
        )
    )
    brake: RoleAxisConfig = field(
        default_factory=lambda: RoleAxisConfig(
            axis=None, deadzone=0.06, outer_deadzone=0.02, expo=0.15, sensitivity=1.0, smoothing=0.08
        )
    )
    camera_x: RoleAxisConfig = field(
        default_factory=lambda: RoleAxisConfig(
            axis=0, deadzone=0.08, outer_deadzone=0.02, expo=0.25, sensitivity=0.85, smoothing=0.15
        )
    )
    camera_y: RoleAxisConfig = field(
        default_factory=lambda: RoleAxisConfig(
            axis=None, deadzone=0.08, outer_deadzone=0.02, expo=0.25, sensitivity=0.85, smoothing=0.15
        )
    )
    raw_calibrations: Dict[str, RawAxisCalibration] = field(default_factory=dict)
    buttons: List[ButtonBinding] = field(default_factory=list)

    def get_axis_calibration(self, axis_idx: int) -> RawAxisCalibration:
        """Fetch calibration for an axis index, returning defaults if uncalibrated."""
        key = str(axis_idx)
        if key not in self.raw_calibrations:
            self.raw_calibrations[key] = RawAxisCalibration()
        return self.raw_calibrations[key]

    def ensure_all_xbox_buttons(self) -> None:
        """Ensure every supported Xbox button has an entry in `buttons`."""
        existing = {b.xbox_button: b for b in self.buttons}
        ordered: List[ButtonBinding] = []
        for key in XBOX_BUTTON_KEYS:
            if key in existing:
                ordered.append(existing[key])
            else:
                ordered.append(ButtonBinding(xbox_button=key))
        self.buttons = ordered

    def get_binding(self, xbox_button: str) -> Optional[ButtonBinding]:
        """Find the binding for an Xbox button key."""
        for binding in self.buttons:
            if binding.xbox_button == xbox_button:
                return binding
        return None

    def to_dict(self) -> dict:
        """Serialize profile to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ControllerProfile":
        """Deserialize a profile dictionary safely with fallback defaults."""
        raw_cals = {
            str(k): RawAxisCalibration(**v)
            for k, v in data.get("raw_calibrations", {}).items()
        }
        buttons = [ButtonBinding(**b) for b in data.get("buttons", [])]

        def _role(key: str, default: RoleAxisConfig) -> RoleAxisConfig:
            if key in data and isinstance(data[key], dict):
                return RoleAxisConfig(**data[key])
            return default

        defaults = cls()
        profile = cls(
            name=data.get("name", defaults.name),
            description=data.get("description", ""),
            preferred_device_name=data.get("preferred_device_name", ""),
            throttle_mode=data.get("throttle_mode", "center_split"),
            steering=_role("steering", defaults.steering),
            left_y=_role("left_y", defaults.left_y),
            throttle=_role("throttle", defaults.throttle),
            brake=_role("brake", defaults.brake),
            camera_x=_role("camera_x", defaults.camera_x),
            camera_y=_role("camera_y", defaults.camera_y),
            raw_calibrations=raw_cals,
            buttons=buttons,
        )
        profile.ensure_all_xbox_buttons()
        return profile

    def save(self, path: Path) -> None:
        """Save profile as formatted JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "ControllerProfile":
        """Load profile from JSON file."""
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(data)
