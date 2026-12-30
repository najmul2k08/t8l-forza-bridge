"""Built-in Forza Horizon 6 presets tailored for RadioMaster T8L."""

from __future__ import annotations

from typing import Dict

from t8l_forza.models import ButtonBinding, ControllerProfile, RoleAxisConfig


def _default_t8l_buttons() -> list[ButtonBinding]:
    """Default button/switch bindings for a typical RadioMaster T8L USB layout."""
    return [
        ButtonBinding(xbox_button="A", source_type="button", source_index=0, trigger_mode="hold"),
        ButtonBinding(xbox_button="B", source_type="button", source_index=1, trigger_mode="pulse", pulse_ms=120),
        ButtonBinding(xbox_button="X", source_type="button", source_index=2, trigger_mode="pulse", pulse_ms=120),
        ButtonBinding(xbox_button="Y", source_type="button", source_index=3, trigger_mode="pulse", pulse_ms=140),
        ButtonBinding(xbox_button="LB", source_type="button", source_index=4, trigger_mode="hold"),
        ButtonBinding(xbox_button="RB", source_type="button", source_index=5, trigger_mode="pulse", pulse_ms=120),
        ButtonBinding(xbox_button="START", source_type="button", source_index=6, trigger_mode="pulse", pulse_ms=120),
        ButtonBinding(xbox_button="BACK", source_type="button", source_index=7, trigger_mode="pulse", pulse_ms=120),
        ButtonBinding(xbox_button="LS", source_type="none", source_index=0, trigger_mode="hold"),
        ButtonBinding(xbox_button="RS", source_type="none", source_index=0, trigger_mode="pulse"),
        ButtonBinding(xbox_button="DPAD_UP", source_type="hat", source_index=0, hat_dir="up", trigger_mode="hold"),
        ButtonBinding(xbox_button="DPAD_DOWN", source_type="hat", source_index=0, hat_dir="down", trigger_mode="hold"),
        ButtonBinding(xbox_button="DPAD_LEFT", source_type="hat", source_index=0, hat_dir="left", trigger_mode="hold"),
        ButtonBinding(xbox_button="DPAD_RIGHT", source_type="hat", source_index=0, hat_dir="right", trigger_mode="hold"),
    ]


def build_builtin_presets() -> Dict[str, ControllerProfile]:
    """Return all built-in RadioMaster T8L presets for Forza Horizon 6."""
    presets: Dict[str, ControllerProfile] = {}

    # 1. Out-of-the-box T8L (Left stick Y is non-centering throttle, so use Left X = Steer, Right Y = Gas/Brake!)
    p1 = ControllerProfile(
        name="T8L Out-of-Box Racing (Left X Steer + Right Y Gas/Brake)",
        description=(
            "Best with stock T8L springs (no hardware mod needed): Left Stick Left/Right steers, "
            "Left Stick Up/Down browses Map/Menus, Right Stick Up/Down controls Gas & Brake (camera look disabled)."
        ),
        preferred_device_name="RadioMaster",
        throttle_mode="center_split",
        steering=RoleAxisConfig(axis=3, deadzone=0.02, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.22, sensitivity=1.0, smoothing=0.0),
        left_y=RoleAxisConfig(axis=2, deadzone=0.12, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.10, sensitivity=1.0, smoothing=0.0),
        throttle=RoleAxisConfig(axis=1, deadzone=0.02, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.05, sensitivity=1.0, smoothing=0.0),
        brake=RoleAxisConfig(axis=None, deadzone=0.02, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.05, sensitivity=1.0, smoothing=0.0),
        camera_x=RoleAxisConfig(axis=None, deadzone=0.08, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        camera_y=RoleAxisConfig(axis=None, deadzone=0.08, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        buttons=_default_t8l_buttons(),
    )
    p1.ensure_all_xbox_buttons()
    presets[p1.name] = p1

    # 2. Classic RC Mode 2 (Right X = Steer, Left Y = Gas/Brake - best if Left Y has centering spring)
    p2 = ControllerProfile(
        name="RC Mode 2 Standard (Right X Steer + Left Y Gas/Brake)",
        description=(
            "Classic RC car/Mode 2 feel: Right Stick Left/Right steers, Left Stick Up/Down "
            "controls Gas & Brake (recommended if Left Y is self-centering)."
        ),
        preferred_device_name="RadioMaster",
        throttle_mode="center_split",
        steering=RoleAxisConfig(axis=0, deadzone=0.02, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.22, sensitivity=1.0, smoothing=0.0),
        throttle=RoleAxisConfig(axis=2, deadzone=0.03, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.05, sensitivity=1.0, smoothing=0.0),
        brake=RoleAxisConfig(axis=None, deadzone=0.03, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.05, sensitivity=1.0, smoothing=0.0),
        camera_x=RoleAxisConfig(axis=3, deadzone=0.08, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        camera_y=RoleAxisConfig(axis=1, deadzone=0.08, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        buttons=_default_t8l_buttons(),
    )
    p2.ensure_all_xbox_buttons()
    presets[p2.name] = p2

    # 3. Single-Stick Right Gimbal (Right X = Steer, Right Y = Gas/Brake)
    p3 = ControllerProfile(
        name="Right-Stick All-in-One (Right X Steer + Right Y Gas/Brake)",
        description=(
            "Single-gimbal control on the spring-centered Right Stick (Up=Gas, Down=Brake, Left/Right=Steer). "
            "Left Stick controls camera look."
        ),
        preferred_device_name="RadioMaster",
        throttle_mode="center_split",
        steering=RoleAxisConfig(axis=0, deadzone=0.02, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.25, sensitivity=1.0, smoothing=0.0),
        throttle=RoleAxisConfig(axis=1, deadzone=0.04, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.10, sensitivity=1.0, smoothing=0.0),
        brake=RoleAxisConfig(axis=None, deadzone=0.04, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.10, sensitivity=1.0, smoothing=0.0),
        camera_x=RoleAxisConfig(axis=3, deadzone=0.08, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        camera_y=RoleAxisConfig(axis=2, deadzone=0.10, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        buttons=_default_t8l_buttons(),
    )
    p3.ensure_all_xbox_buttons()
    presets[p3.name] = p3

    # 4. Drone Throttle Cruise + Aux/Right-Y Brake
    p4 = ControllerProfile(
        name="Drone Throttle (Left Y Full Gas + Right Y Brake)",
        description=(
            "Uses non-centering Left Stick Y as a 0-100% cruise throttle (bottom = coast, top = full gas) "
            "and Right Stick Y pulled down for Brake/Reverse, Right X for Steering."
        ),
        preferred_device_name="RadioMaster",
        throttle_mode="separate_axes",
        steering=RoleAxisConfig(axis=0, deadzone=0.02, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.22, sensitivity=1.0, smoothing=0.0),
        throttle=RoleAxisConfig(axis=2, deadzone=0.02, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.05, sensitivity=1.0, smoothing=0.0),
        brake=RoleAxisConfig(axis=1, deadzone=0.04, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.05, sensitivity=1.0, smoothing=0.0, invert=True),
        camera_x=RoleAxisConfig(axis=3, deadzone=0.08, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        camera_y=RoleAxisConfig(axis=None, deadzone=0.08, outer_deadzone=0.02, anti_deadzone=0.0, expo=0.20, sensitivity=0.85, smoothing=0.05),
        buttons=_default_t8l_buttons(),
    )
    p4.ensure_all_xbox_buttons()
    presets[p4.name] = p4

    return presets
