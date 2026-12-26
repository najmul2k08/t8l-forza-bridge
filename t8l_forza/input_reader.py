"""USB HID / DirectInput joystick reader using pygame-ce with background support."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional, Protocol, Tuple

# Critical on Windows so SDL continues reading the RadioMaster T8L
# while Forza Horizon 6 is the active foreground window.
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "windows")

VIRTUAL_XBOX_KEYWORDS = (
    "xbox 360",
    "xinput",
    "vigem",
    "virtual",
)

RADIOMASTER_KEYWORDS = (
    "radiomaster",
    "t8l",
    "edgetx",
    "opentx",
    "stm32",
    "elrs",
    "joystick",
)


@dataclass
class JoystickDeviceInfo:
    """Metadata describing a connected HID/DirectInput joystick."""

    index: int
    name: str
    guid: str
    num_axes: int
    num_buttons: int
    num_hats: int
    is_virtual_xbox: bool = False

    @property
    def display_label(self) -> str:
        tag = " [Virtual Output - Do Not Select]" if self.is_virtual_xbox else ""
        return f"[{self.index}] {self.name} ({self.num_axes}A / {self.num_buttons}B){tag}"


@dataclass
class RawInputSnapshot:
    """Point-in-time raw state of the selected joystick."""

    connected: bool = False
    device_name: str = ""
    axes: List[float] = field(default_factory=list)
    buttons: List[bool] = field(default_factory=list)
    hats: List[Tuple[int, int]] = field(default_factory=list)


class InputBackend(Protocol):
    """Protocol for joystick input backends (allows clean mocking in tests)."""

    def list_devices(self) -> List[JoystickDeviceInfo]: ...
    def select_device(self, index: Optional[int], preferred_name: str = "") -> Optional[JoystickDeviceInfo]: ...
    def read_snapshot(self) -> RawInputSnapshot: ...
    def close(self) -> None: ...


def is_virtual_xbox_name(name: str) -> bool:
    """Return True if a joystick name likely corresponds to our virtual Xbox controller."""
    lower = name.lower()
    return any(kw in lower for kw in VIRTUAL_XBOX_KEYWORDS)


def score_device_priority(name: str) -> int:
    """Score device names so RadioMaster T8L is preferred over unrelated controllers."""
    if is_virtual_xbox_name(name):
        return -100
    lower = name.lower()
    for idx, kw in enumerate(RADIOMASTER_KEYWORDS):
        if kw in lower:
            return 100 - idx
    return 10


class PygameJoystickBackend:
    """Reads physical USB HID / DirectInput controllers via pygame-ce."""

    def __init__(self) -> None:
        import pygame

        self._pygame = pygame
        if not pygame.get_init():
            pygame.init()
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        self._active_joystick = None
        self._active_info: Optional[JoystickDeviceInfo] = None

    def _pump(self) -> None:
        self._pygame.event.pump()
        removed = self._pygame.event.get(self._pygame.JOYDEVICEREMOVED)
        if removed and self._active_joystick is not None:
            try:
                active_id = self._active_joystick.get_instance_id()
                if any(ev.instance_id == active_id for ev in removed):
                    self._active_joystick = None
                    self._active_info = None
            except Exception:
                self._active_joystick = None
                self._active_info = None

    def list_devices(self) -> List[JoystickDeviceInfo]:
        """Enumerate all currently connected joysticks."""
        self._pump()
        devices: List[JoystickDeviceInfo] = []
        count = self._pygame.joystick.get_count()
        for i in range(count):
            try:
                js = self._pygame.joystick.Joystick(i)
                if not js.get_init():
                    js.init()
                name = js.get_name()
                guid = js.get_guid() if hasattr(js, "get_guid") else ""
                devices.append(
                    JoystickDeviceInfo(
                        index=i,
                        name=name,
                        guid=guid,
                        num_axes=js.get_numaxes(),
                        num_buttons=js.get_numbuttons(),
                        num_hats=js.get_numhats(),
                        is_virtual_xbox=is_virtual_xbox_name(name),
                    )
                )
            except Exception:
                continue
        return devices

    def select_device(
        self,
        index: Optional[int] = None,
        preferred_name: str = "",
    ) -> Optional[JoystickDeviceInfo]:
        """Select a specific joystick index, or auto-pick the RadioMaster T8L."""
        devices = self.list_devices()
        chosen: Optional[JoystickDeviceInfo] = None

        if index is not None:
            for dev in devices:
                if dev.index == index:
                    chosen = dev
                    break

        if chosen is None and preferred_name:
            pref_lower = preferred_name.lower()
            for dev in devices:
                if not dev.is_virtual_xbox and pref_lower in dev.name.lower():
                    chosen = dev
                    break

        if chosen is None:
            physical = [d for d in devices if not d.is_virtual_xbox]
            if physical:
                physical.sort(key=lambda d: score_device_priority(d.name), reverse=True)
                chosen = physical[0]

        if chosen is None:
            self._active_joystick = None
            self._active_info = None
            return None

        js = self._pygame.joystick.Joystick(chosen.index)
        if not js.get_init():
            js.init()
        self._active_joystick = js
        self._active_info = chosen
        return chosen

    def read_snapshot(self) -> RawInputSnapshot:
        """Read current axes, buttons, and hats from the active joystick."""
        self._pump()
        if self._active_joystick is None or self._active_info is None:
            return RawInputSnapshot(connected=False)

        try:
            js = self._active_joystick
            if not js.get_init():
                self._active_joystick = None
                self._active_info = None
                return RawInputSnapshot(connected=False)

            axes = [float(js.get_axis(i)) for i in range(js.get_numaxes())]
            buttons = [bool(js.get_button(i)) for i in range(js.get_numbuttons())]
            hats = [tuple(js.get_hat(i)) for i in range(js.get_numhats())]
            return RawInputSnapshot(
                connected=True,
                device_name=self._active_info.name,
                axes=axes,
                buttons=buttons,
                hats=hats,
            )
        except Exception:
            self._active_joystick = None
            self._active_info = None
            return RawInputSnapshot(connected=False)

    def close(self) -> None:
        """Shut down active joystick handle safely."""
        try:
            if self._active_joystick is not None and self._active_joystick.get_init():
                self._active_joystick.quit()
        except Exception:
            pass
        self._active_joystick = None
        self._active_info = None
