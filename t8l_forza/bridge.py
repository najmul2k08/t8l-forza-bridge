"""High-frequency mapping engine and background polling bridge."""

from __future__ import annotations

import copy
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

from t8l_forza.curves import (
    clamp,
    process_bipolar_axis,
    process_unipolar_full_range,
    split_throttle_and_brake,
)
from t8l_forza.input_reader import JoystickDeviceInfo, PygameJoystickBackend, RawInputSnapshot
from t8l_forza.models import ButtonBinding, ControllerProfile, RawAxisCalibration, RoleAxisConfig
from t8l_forza.vigem_output import ViGEmXboxBackend, XboxOutputBackend, XboxOutputState


@dataclass
class BridgeTelemetry:
    """Thread-safe snapshot of live input, output, and status for the UI."""

    running: bool = False
    vigem_active: bool = False
    input_connected: bool = False
    device_name: str = "No controller detected"
    available_devices: List[JoystickDeviceInfo] = field(default_factory=list)
    raw_axes: List[float] = field(default_factory=list)
    raw_buttons: List[bool] = field(default_factory=list)
    raw_hats: List[Tuple[int, int]] = field(default_factory=list)
    xbox_state: XboxOutputState = field(default_factory=XboxOutputState)
    status_message: str = "Idle (preview only)"
    poll_hz: float = 0.0


def _evaluate_binding_raw(binding: ButtonBinding, snapshot: RawInputSnapshot) -> bool:
    """Evaluate whether a physical button, aux axis zone, or hat direction is active."""
    st = binding.source_type
    idx = binding.source_index

    if st == "none":
        return False
    if st == "button":
        return 0 <= idx < len(snapshot.buttons) and bool(snapshot.buttons[idx])
    if st in ("axis_high", "axis_low", "axis_mid"):
        if not (0 <= idx < len(snapshot.axes)):
            return False
        val = snapshot.axes[idx]
        thr = clamp(abs(binding.threshold), 0.1, 0.95)
        if st == "axis_high":
            return val >= thr
        if st == "axis_low":
            return val <= -thr
        return abs(val) <= 0.35
    if st == "hat":
        if not (0 <= idx < len(snapshot.hats)):
            return False
        hx, hy = snapshot.hats[idx]
        direction = binding.hat_dir.lower()
        if direction == "up":
            return hy > 0
        if direction == "down":
            return hy < 0
        if direction == "left":
            return hx < 0
        if direction == "right":
            return hx > 0
    return False


class MappingEngine:
    """Stateful mapper converting RawInputSnapshot -> XboxOutputState."""

    def __init__(self, profile: ControllerProfile) -> None:
        self._profile = copy.deepcopy(profile)
        self._smoothed: Dict[str, float] = {}
        self._prev_raw_active: Dict[str, bool] = {}
        self._pulse_until: Dict[str, float] = {}

    def update_profile(self, profile: ControllerProfile) -> None:
        """Replace active profile cleanly while preserving valid state."""
        self._profile = copy.deepcopy(profile)

    def reset_state(self) -> None:
        """Clear smoothing and edge-trigger memory."""
        self._smoothed.clear()
        self._prev_raw_active.clear()
        self._pulse_until.clear()

    def _read_bipolar_role(
        self,
        role_name: str,
        role: RoleAxisConfig,
        snapshot: RawInputSnapshot,
    ) -> float:
        if role.axis is None or not (0 <= role.axis < len(snapshot.axes)):
            self._smoothed[role_name] = 0.0
            return 0.0
        raw = snapshot.axes[role.axis]
        cal = self._profile.get_axis_calibration(role.axis)
        val = process_bipolar_axis(
            raw=raw,
            cal=cal,
            role=role,
            prev_smoothed=self._smoothed.get(role_name, 0.0),
        )
        self._smoothed[role_name] = val
        return val

    def _read_unipolar_role(
        self,
        role_name: str,
        role: RoleAxisConfig,
        snapshot: RawInputSnapshot,
    ) -> float:
        if role.axis is None or not (0 <= role.axis < len(snapshot.axes)):
            self._smoothed[role_name] = 0.0
            return 0.0
        raw = snapshot.axes[role.axis]
        cal = self._profile.get_axis_calibration(role.axis)
        val = process_unipolar_full_range(
            raw=raw,
            cal=cal,
            role=role,
            prev_smoothed=self._smoothed.get(role_name, 0.0),
        )
        self._smoothed[role_name] = val
        return val

    def process(self, snapshot: RawInputSnapshot, now_s: Optional[float] = None) -> XboxOutputState:
        """Compute virtual Xbox 360 output state from raw T8L snapshot."""
        if not snapshot.connected:
            self.reset_state()
            return XboxOutputState()

        ts = time.monotonic() if now_s is None else now_s
        p = self._profile

        steer_x = self._read_bipolar_role("steering", p.steering, snapshot)
        steer_y = self._read_bipolar_role("left_y", p.left_y, snapshot)
        cam_x = self._read_bipolar_role("camera_x", p.camera_x, snapshot)
        cam_y = self._read_bipolar_role("camera_y", p.camera_y, snapshot)

        gas_rt = 0.0
        brake_lt = 0.0
        if p.throttle_mode == "center_split":
            combined = self._read_bipolar_role("throttle", p.throttle, snapshot)
            gas_rt, brake_lt = split_throttle_and_brake(combined)
            # Allow optional secondary dedicated brake axis to override/add braking
            if p.brake.axis is not None:
                extra_brake = self._read_unipolar_role("brake", p.brake, snapshot)
                brake_lt = max(brake_lt, extra_brake)
        elif p.throttle_mode == "full_range":
            gas_rt = self._read_unipolar_role("throttle", p.throttle, snapshot)
            if p.brake.axis is not None:
                brake_lt = self._read_unipolar_role("brake", p.brake, snapshot)
        else:  # separate_axes
            gas_rt = self._read_unipolar_role("throttle", p.throttle, snapshot)
            brake_lt = self._read_unipolar_role("brake", p.brake, snapshot)

        pressed: Set[str] = set()
        for binding in p.buttons:
            is_raw_active = _evaluate_binding_raw(binding, snapshot)
            was_raw_active = self._prev_raw_active.get(binding.xbox_button, False)
            self._prev_raw_active[binding.xbox_button] = is_raw_active

            if binding.trigger_mode == "pulse":
                if is_raw_active and not was_raw_active:
                    self._pulse_until[binding.xbox_button] = ts + (max(30, binding.pulse_ms) / 1000.0)
                if ts < self._pulse_until.get(binding.xbox_button, 0.0):
                    pressed.add(binding.xbox_button)
            else:
                if is_raw_active:
                    pressed.add(binding.xbox_button)

        return XboxOutputState(
            left_x=steer_x,
            left_y=steer_y,
            right_x=cam_x,
            right_y=cam_y,
            left_trigger=brake_lt,
            right_trigger=gas_rt,
            pressed_buttons=pressed,
        )


class BridgeController:
    """Runs the 125 Hz input->Xbox polling loop and manages calibration & device selection."""

    def __init__(
        self,
        profile: ControllerProfile,
        poll_interval_s: float = 0.004,
        input_factory: Optional[Callable[[], PygameJoystickBackend]] = None,
        output_backend: Optional[XboxOutputBackend] = None,
    ) -> None:
        self._lock = threading.RLock()
        self._profile = copy.deepcopy(profile)
        self._engine = MappingEngine(self._profile)
        self._poll_interval_s = poll_interval_s
        self._input_factory = input_factory or PygameJoystickBackend
        self._output: XboxOutputBackend = output_backend or ViGEmXboxBackend()

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._desired_device_index: Optional[int] = None
        self._refresh_requested = True
        self._output_enabled = False
        self._status_message = "Preview mode (click Start Xbox Output to drive in Forza)"

        self._range_cal_active = False
        self._range_mins: Dict[int, float] = {}
        self._range_maxs: Dict[int, float] = {}

        self._telemetry = BridgeTelemetry()

    def start_worker(self) -> None:
        """Start the background polling thread (runs in preview or active output mode)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="T8LBridgeLoop", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        """Stop the polling thread and disconnect virtual Xbox controller."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        with self._lock:
            self._output_enabled = False
            self._output.disconnect()

    def enable_xbox_output(self) -> Tuple[bool, str]:
        """Connect ViGEm virtual Xbox 360 controller and begin forwarding inputs."""
        with self._lock:
            ok, msg = self._output.connect()
            self._output_enabled = ok
            self._status_message = msg if ok else f"Output disabled: {msg}"
            return ok, msg

    def disable_xbox_output(self) -> None:
        """Pause virtual Xbox 360 output (keeps live input preview active)."""
        with self._lock:
            self._output_enabled = False
            self._output.disconnect()
            self._status_message = "Preview mode (Xbox output stopped)"

    def update_profile(self, profile: ControllerProfile) -> None:
        """Apply updated profile settings to the live mapping engine."""
        with self._lock:
            self._profile = copy.deepcopy(profile)
            self._engine.update_profile(self._profile)

    def select_device(self, index: Optional[int]) -> None:
        """Request switching to a specific joystick index (or None for auto-detect)."""
        with self._lock:
            self._desired_device_index = index
            self._refresh_requested = True

    def request_device_refresh(self) -> None:
        """Trigger immediate joystick re-scan on the polling thread."""
        with self._lock:
            self._refresh_requested = True

    def get_telemetry(self) -> BridgeTelemetry:
        """Return a shallow-safe copy of the latest telemetry for UI rendering."""
        with self._lock:
            t = self._telemetry
            return BridgeTelemetry(
                running=t.running,
                vigem_active=t.vigem_active,
                input_connected=t.input_connected,
                device_name=t.device_name,
                available_devices=list(t.available_devices),
                raw_axes=list(t.raw_axes),
                raw_buttons=list(t.raw_buttons),
                raw_hats=list(t.raw_hats),
                xbox_state=XboxOutputState(
                    left_x=t.xbox_state.left_x,
                    left_y=t.xbox_state.left_y,
                    right_x=t.xbox_state.right_x,
                    right_y=t.xbox_state.right_y,
                    left_trigger=t.xbox_state.left_trigger,
                    right_trigger=t.xbox_state.right_trigger,
                    pressed_buttons=set(t.xbox_state.pressed_buttons),
                ),
                status_message=t.status_message,
                poll_hz=t.poll_hz,
            )

    def capture_center(self) -> Optional[ControllerProfile]:
        """Set current raw axis positions as each axis's calibrated center."""
        with self._lock:
            axes = list(self._telemetry.raw_axes)
            if not axes:
                return None
            for idx, val in enumerate(axes):
                cal = self._profile.get_axis_calibration(idx)
                cal.center_val = round(val, 4)
            self._engine.update_profile(self._profile)
            return copy.deepcopy(self._profile)

    def start_range_calibration(self) -> None:
        """Begin tracking min/max stick travel across all axes."""
        with self._lock:
            self._range_mins.clear()
            self._range_maxs.clear()
            for idx, val in enumerate(self._telemetry.raw_axes):
                self._range_mins[idx] = val
                self._range_maxs[idx] = val
            self._range_cal_active = True

    def finish_range_calibration(self) -> Optional[ControllerProfile]:
        """Apply recorded min/max stick extremes to the profile calibration."""
        with self._lock:
            self._range_cal_active = False
            if not self._range_mins:
                return None
            for idx in self._range_mins:
                lo = self._range_mins[idx]
                hi = self._range_maxs[idx]
                cal = self._profile.get_axis_calibration(idx)
                if hi - lo > 0.25:
                    cal.min_val = round(lo, 4)
                    cal.max_val = round(hi, 4)
                else:
                    # Fallback if axis wasn't moved during sweep
                    cal = RawAxisCalibration(
                        min_val=cal.min_val,
                        center_val=cal.center_val,
                        max_val=cal.max_val,
                    )
                    self._profile.raw_calibrations[str(idx)] = cal
            self._engine.update_profile(self._profile)
            return copy.deepcopy(self._profile)

    def reset_calibration(self) -> ControllerProfile:
        """Reset all raw axis calibrations back to [-1, 0, +1]."""
        with self._lock:
            self._range_cal_active = False
            self._profile.raw_calibrations.clear()
            self._engine.update_profile(self._profile)
            return copy.deepcopy(self._profile)

    def _run_loop(self) -> None:
        # Boost thread priority on Windows so Forza Horizon 6 never starves input polling.
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetCurrentThread()
            kernel32.SetThreadPriority(handle, 2)  # THREAD_PRIORITY_HIGHEST
        except Exception:
            pass

        backend = self._input_factory()
        devices: List[JoystickDeviceInfo] = []
        last_scan = 0.0
        rate_window_start = time.monotonic()
        loops = 0
        measured_hz = 0.0

        try:
            while not self._stop_event.is_set():
                now = time.monotonic()
                with self._lock:
                    need_refresh = self._refresh_requested
                    desired_idx = self._desired_device_index
                    pref_name = self._profile.preferred_device_name
                    output_on = self._output_enabled

                if need_refresh or (now - last_scan >= 1.5 and not self._telemetry.input_connected):
                    devices = backend.list_devices()
                    backend.select_device(index=desired_idx, preferred_name=pref_name)
                    last_scan = now
                    with self._lock:
                        self._refresh_requested = False

                snapshot = backend.read_snapshot()

                with self._lock:
                    if self._range_cal_active and snapshot.connected:
                        for idx, val in enumerate(snapshot.axes):
                            self._range_mins[idx] = min(self._range_mins.get(idx, val), val)
                            self._range_maxs[idx] = max(self._range_maxs.get(idx, val), val)

                    xbox_state = self._engine.process(snapshot, now_s=now)
                    if output_on and self._output.is_connected:
                        self._output.apply_state(xbox_state)

                    loops += 1
                    if now - rate_window_start >= 0.5:
                        measured_hz = loops / (now - rate_window_start)
                        loops = 0
                        rate_window_start = now

                    self._telemetry = BridgeTelemetry(
                        running=output_on and self._output.is_connected,
                        vigem_active=self._output.is_connected,
                        input_connected=snapshot.connected,
                        device_name=snapshot.device_name or "No RadioMaster T8L / Joystick detected",
                        available_devices=devices,
                        raw_axes=snapshot.axes,
                        raw_buttons=snapshot.buttons,
                        raw_hats=snapshot.hats,
                        xbox_state=xbox_state,
                        status_message=self._status_message,
                        poll_hz=measured_hz,
                    )

                elapsed = time.monotonic() - now
                sleep_for = self._poll_interval_s - elapsed
                if sleep_for > 0:
                    time.sleep(sleep_for)
        finally:
            backend.close()
