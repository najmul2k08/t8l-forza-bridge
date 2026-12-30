"""Tests for MappingEngine and BridgeController with mock backends."""

import time
from typing import List, Optional, Tuple

from t8l_forza.bridge import BridgeController, MappingEngine
from t8l_forza.input_reader import JoystickDeviceInfo, RawInputSnapshot
from t8l_forza.models import ButtonBinding, ControllerProfile, RoleAxisConfig
from t8l_forza.vigem_output import XboxOutputState


class MockInputBackend:
    def __init__(self, snapshot: RawInputSnapshot) -> None:
        self.snapshot = snapshot
        self.closed = False

    def list_devices(self) -> List[JoystickDeviceInfo]:
        return [
            JoystickDeviceInfo(
                index=0,
                name="RadioMaster T8L Joystick",
                guid="mock-guid",
                num_axes=8,
                num_buttons=12,
                num_hats=1,
                is_virtual_xbox=False,
            )
        ]

    def select_device(self, index: Optional[int], preferred_name: str = "") -> Optional[JoystickDeviceInfo]:
        return self.list_devices()[0]

    def read_snapshot(self) -> RawInputSnapshot:
        return self.snapshot

    def close(self) -> None:
        self.closed = True


class MockXboxBackend:
    def __init__(self) -> None:
        self._connected = False
        self.states: List[XboxOutputState] = []

    @property
    def is_connected(self) -> bool:
        return self._connected

    def connect(self) -> Tuple[bool, str]:
        self._connected = True
        return True, "Mock Xbox connected"

    def disconnect(self) -> None:
        self._connected = False

    def apply_state(self, state: XboxOutputState) -> None:
        self.states.append(state)


def test_mapping_engine_center_split_and_aux_pulse():
    profile = ControllerProfile(
        throttle_mode="center_split",
        steering=RoleAxisConfig(axis=0, deadzone=0.0, outer_deadzone=0.0, expo=0.0, sensitivity=1.0, smoothing=0.0),
        left_y=RoleAxisConfig(axis=2, deadzone=0.0, outer_deadzone=0.0, expo=0.0, sensitivity=1.0, smoothing=0.0),
        throttle=RoleAxisConfig(axis=1, deadzone=0.0, outer_deadzone=0.0, expo=0.0, sensitivity=1.0, smoothing=0.0),
        brake=RoleAxisConfig(axis=None),
        camera_x=RoleAxisConfig(axis=None),
        camera_y=RoleAxisConfig(axis=None),
        buttons=[
            ButtonBinding(xbox_button="A", source_type="button", source_index=0, trigger_mode="hold"),
            ButtonBinding(xbox_button="B", source_type="axis_high", source_index=4, threshold=0.5, trigger_mode="pulse", pulse_ms=100),
            ButtonBinding(xbox_button="DPAD_UP", source_type="hat", source_index=0, hat_dir="up", trigger_mode="hold"),
        ],
    )
    engine = MappingEngine(profile)

    # Frame 1: steer right + map Y up + gas + A held + aux switch flipped high (triggers pulse B) + hat up
    s1 = RawInputSnapshot(
        connected=True,
        device_name="RadioMaster T8L",
        axes=[0.5, 0.8, 0.6, 0.0, 0.9],
        buttons=[True, False],
        hats=[(0, 1)],
    )
    out1 = engine.process(s1, now_s=10.0)
    assert out1.left_x == 0.5
    assert out1.left_y == 0.6
    assert out1.right_trigger == 0.8
    assert out1.left_trigger == 0.0
    assert out1.pressed_buttons == {"A", "B", "DPAD_UP"}

    # Frame 2 (200ms later): switch STILL held high, pulse B should have released!
    s2 = RawInputSnapshot(
        connected=True,
        device_name="RadioMaster T8L",
        axes=[-0.3, -0.4, 0.0, 0.0, 0.9],
        buttons=[False, False],
        hats=[(0, 0)],
    )
    out2 = engine.process(s2, now_s=10.2)
    assert out2.left_x == -0.3
    assert out2.right_trigger == 0.0
    assert out2.left_trigger == 0.4
    assert out2.pressed_buttons == set()


def test_bridge_controller_lifecycle_and_calibration():
    snap = RawInputSnapshot(
        connected=True,
        device_name="RadioMaster T8L Joystick",
        axes=[0.05, 0.6, -1.0, 0.0],
        buttons=[False] * 8,
        hats=[(0, 0)],
    )
    mock_in = MockInputBackend(snap)
    mock_out = MockXboxBackend()
    profile = ControllerProfile()

    bridge = BridgeController(
        profile=profile,
        poll_interval_s=0.005,
        input_factory=lambda: mock_in,
        output_backend=mock_out,
    )
    bridge.start_worker()
    try:
        time.sleep(0.05)
        ok, _ = bridge.enable_xbox_output()
        assert ok
        time.sleep(0.05)

        telem = bridge.get_telemetry()
        assert telem.running
        assert telem.input_connected
        assert len(mock_out.states) > 0

        updated = bridge.capture_center()
        assert updated is not None
        assert updated.get_axis_calibration(0).center_val == 0.05

        bridge.start_range_calibration()
        snap.axes = [-0.9, -0.95, -1.0, -0.85]
        time.sleep(0.03)
        snap.axes = [0.92, 0.96, 0.98, 0.88]
        time.sleep(0.03)
        swept = bridge.finish_range_calibration()
        assert swept is not None
        assert swept.get_axis_calibration(0).min_val == -0.9
        assert swept.get_axis_calibration(0).max_val == 0.92
    finally:
        bridge.shutdown()
        assert mock_in.closed
        assert not mock_out.is_connected
