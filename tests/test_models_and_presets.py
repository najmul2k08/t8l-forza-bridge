"""Tests for profile serialization and built-in Forza presets."""

from pathlib import Path

from t8l_forza.models import ControllerProfile, XBOX_BUTTON_KEYS
from t8l_forza.presets import build_builtin_presets


def test_builtin_presets_complete_and_valid():
    presets = build_builtin_presets()
    assert len(presets) >= 4
    for name, prof in presets.items():
        assert prof.name == name
        assert prof.steering.axis is not None
        assert prof.throttle.axis is not None
        keys = [b.xbox_button for b in prof.buttons]
        assert keys == XBOX_BUTTON_KEYS


def test_profile_save_and_load_roundtrip(tmp_path: Path):
    presets = build_builtin_presets()
    orig = next(iter(presets.values()))
    orig.get_axis_calibration(3).center_val = 0.0321
    orig.steering.expo = 0.45

    out_path = tmp_path / "my_t8l.json"
    orig.save(out_path)
    loaded = ControllerProfile.load(out_path)

    assert loaded.name == orig.name
    assert loaded.steering.expo == 0.45
    assert loaded.get_axis_calibration(3).center_val == 0.0321
    assert [b.xbox_button for b in loaded.buttons] == XBOX_BUTTON_KEYS
