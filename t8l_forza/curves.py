"""Calibration, deadzone, RC expo curves, smoothing, and throttle/brake math."""

from __future__ import annotations

from typing import Tuple

from t8l_forza.models import RawAxisCalibration, RoleAxisConfig


def clamp(value: float, low: float, high: float) -> float:
    """Clamp `value` between `low` and `high`."""
    return max(low, min(high, value))


def normalize_raw_axis(raw: float, cal: RawAxisCalibration) -> float:
    """Normalize a raw HID axis reading to [-1.0, 1.0] using min/center/max calibration."""
    center = cal.center_val
    if raw >= center:
        span = cal.max_val - center
        if span <= 1e-5:
            return 0.0
        return clamp((raw - center) / span, 0.0, 1.0)
    span = center - cal.min_val
    if span <= 1e-5:
        return 0.0
    return clamp((raw - center) / span, -1.0, 0.0)


def apply_deadzone_and_saturation(
    value: float,
    deadzone: float,
    outer_deadzone: float,
) -> float:
    """Apply symmetric inner deadzone and outer saturation to a [-1.0, 1.0] signal."""
    dz = clamp(deadzone, 0.0, 0.45)
    outer = clamp(outer_deadzone, 0.0, 0.35)
    max_input = max(dz + 0.05, 1.0 - outer)

    mag = abs(value)
    if mag <= dz:
        return 0.0
    if mag >= max_input:
        return 1.0 if value >= 0.0 else -1.0

    scaled = (mag - dz) / (max_input - dz)
    return scaled if value >= 0.0 else -scaled


def apply_rc_expo(value: float, expo: float) -> float:
    """Apply RC-style cubic expo: `expo * x^3 + (1 - expo) * x`."""
    e = clamp(expo, 0.0, 0.95)
    x = clamp(value, -1.0, 1.0)
    return clamp(e * (x ** 3) + (1.0 - e) * x, -1.0, 1.0)


def apply_anti_deadzone(value: float, anti_deadzone: float) -> float:
    """Boost non-zero outputs past a game's built-in center deadzone cleanly."""
    adz = clamp(anti_deadzone, 0.0, 0.45)
    if adz <= 0.0 or value == 0.0:
        return value
    sign = 1.0 if value >= 0.0 else -1.0
    mag = abs(value)
    return sign * clamp(adz + (1.0 - adz) * mag, 0.0, 1.0)


def process_bipolar_axis(
    raw: float,
    cal: RawAxisCalibration,
    role: RoleAxisConfig,
    prev_smoothed: float = 0.0,
) -> float:
    """Process a raw axis through calibration, invert, deadzone, expo, anti-deadzone, and smoothing."""
    norm = normalize_raw_axis(raw, cal)
    if role.invert:
        norm = -norm
    dz_val = apply_deadzone_and_saturation(norm, role.deadzone, role.outer_deadzone)
    curved = apply_rc_expo(dz_val, role.expo)
    boosted = apply_anti_deadzone(curved, getattr(role, "anti_deadzone", 0.0))
    scaled = clamp(boosted * clamp(role.sensitivity, 0.1, 1.0), -1.0, 1.0)

    alpha = clamp(role.smoothing, 0.0, 0.92)
    if alpha > 0.0:
        # `alpha` is damping strength: 0 = instant, 0.9 = heavy smoothing.
        return clamp((1.0 - alpha) * scaled + alpha * prev_smoothed, -1.0, 1.0)
    return scaled


def process_unipolar_full_range(
    raw: float,
    cal: RawAxisCalibration,
    role: RoleAxisConfig,
    prev_smoothed: float = 0.0,
) -> float:
    """Map a full-travel non-centering stick (-1..+1) to [0.0, 1.0] for drone-style throttle."""
    norm = normalize_raw_axis(raw, cal)
    if role.invert:
        norm = -norm
    # Convert [-1.0, 1.0] -> [0.0, 1.0]
    unit = clamp((norm + 1.0) * 0.5, 0.0, 1.0)
    dz = clamp(role.deadzone, 0.0, 0.45)
    outer = clamp(role.outer_deadzone, 0.0, 0.35)
    max_in = max(dz + 0.05, 1.0 - outer)

    if unit <= dz:
        shaped = 0.0
    elif unit >= max_in:
        shaped = 1.0
    else:
        linear = (unit - dz) / (max_in - dz)
        e = clamp(role.expo, 0.0, 0.95)
        shaped = e * (linear ** 2.2) + (1.0 - e) * linear
        adz = clamp(getattr(role, "anti_deadzone", 0.0), 0.0, 0.45)
        if adz > 0.0 and shaped > 0.0:
            shaped = clamp(adz + (1.0 - adz) * shaped, 0.0, 1.0)

    scaled = clamp(shaped * clamp(role.sensitivity, 0.1, 1.0), 0.0, 1.0)
    alpha = clamp(role.smoothing, 0.0, 0.92)
    if alpha > 0.0:
        return clamp((1.0 - alpha) * scaled + alpha * prev_smoothed, 0.0, 1.0)
    return scaled


def split_throttle_and_brake(bipolar_value: float) -> Tuple[float, float]:
    """Split a bipolar [-1.0, 1.0] stick value into (gas_rt [0..1], brake_lt [0..1])."""
    if bipolar_value >= 0.0:
        return clamp(bipolar_value, 0.0, 1.0), 0.0
    return 0.0, clamp(-bipolar_value, 0.0, 1.0)
