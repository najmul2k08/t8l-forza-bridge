"""Unit tests for calibration, deadzone, RC expo curves, and throttle splitting."""

import pytest

from t8l_forza.curves import (
    apply_anti_deadzone,
    apply_deadzone_and_saturation,
    apply_rc_expo,
    normalize_raw_axis,
    process_bipolar_axis,
    process_unipolar_full_range,
    split_throttle_and_brake,
)
from t8l_forza.models import RawAxisCalibration, RoleAxisConfig


def test_normalize_raw_axis_asymmetric():
    cal = RawAxisCalibration(min_val=-0.8, center_val=0.1, max_val=0.9)
    assert normalize_raw_axis(0.1, cal) == pytest.approx(0.0)
    assert normalize_raw_axis(0.9, cal) == pytest.approx(1.0)
    assert normalize_raw_axis(-0.8, cal) == pytest.approx(-1.0)
    assert normalize_raw_axis(0.5, cal) == pytest.approx(0.5)
    # Clamping beyond calibrated endpoints
    assert normalize_raw_axis(1.0, cal) == pytest.approx(1.0)
    assert normalize_raw_axis(-1.0, cal) == pytest.approx(-1.0)


def test_deadzone_and_outer_saturation():
    assert apply_deadzone_and_saturation(0.04, deadzone=0.05, outer_deadzone=0.02) == 0.0
    assert apply_deadzone_and_saturation(-0.04, deadzone=0.05, outer_deadzone=0.02) == 0.0
    assert apply_deadzone_and_saturation(0.99, deadzone=0.05, outer_deadzone=0.02) == 1.0
    assert apply_deadzone_and_saturation(-0.99, deadzone=0.05, outer_deadzone=0.02) == -1.0
    mid = apply_deadzone_and_saturation(0.5, deadzone=0.05, outer_deadzone=0.05)
    assert 0.45 < mid < 0.55


def test_rc_expo_softens_center_and_preserves_endpoints():
    assert apply_rc_expo(0.0, 0.5) == 0.0
    assert apply_rc_expo(1.0, 0.5) == pytest.approx(1.0)
    assert apply_rc_expo(-1.0, 0.5) == pytest.approx(-1.0)
    # With expo > 0, half-stick produces less than 0.5 output
    assert apply_rc_expo(0.5, 0.5) < 0.5
    assert apply_rc_expo(-0.5, 0.5) > -0.5


def test_process_bipolar_invert_and_smoothing():
    cal = RawAxisCalibration()
    role = RoleAxisConfig(axis=0, deadzone=0.0, outer_deadzone=0.0, expo=0.0, sensitivity=1.0, smoothing=0.5, invert=True)
    out = process_bipolar_axis(1.0, cal, role, prev_smoothed=0.0)
    assert out == pytest.approx(-0.5)


def test_process_unipolar_full_range():
    cal = RawAxisCalibration()
    role = RoleAxisConfig(axis=2, deadzone=0.05, outer_deadzone=0.05, expo=0.0, sensitivity=1.0, smoothing=0.0)
    assert process_unipolar_full_range(-1.0, cal, role) == 0.0
    assert process_unipolar_full_range(1.0, cal, role) == 1.0
    mid = process_unipolar_full_range(0.0, cal, role)
    assert 0.45 < mid < 0.55


def test_split_throttle_and_brake():
    assert split_throttle_and_brake(0.75) == (0.75, 0.0)
    assert split_throttle_and_brake(-0.6) == (0.0, 0.6)
    assert split_throttle_and_brake(0.0) == (0.0, 0.0)


def test_anti_deadzone_boosts_nonzero_values_only():
    assert apply_anti_deadzone(0.0, 0.1) == 0.0
    assert apply_anti_deadzone(0.0001, 0.1) == pytest.approx(0.10009, rel=1e-3)
    assert apply_anti_deadzone(-0.5, 0.1) == pytest.approx(-0.55)
    assert apply_anti_deadzone(1.0, 0.1) == pytest.approx(1.0)
