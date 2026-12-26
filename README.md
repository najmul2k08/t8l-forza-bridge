# T8L Forza Bridge

Control **Forza Horizon 6** (and other PC racing games) with your **RadioMaster T8L** RC controller by translating its USB HID joystick channels & switches into a native **virtual Xbox 360 (XInput) controller**.

## Quick Start

1. **Connect your RadioMaster T8L** to your PC via USB-C in **USB Joystick / Simulator mode** (hold the `M` button and long-press Power, or select USB Joystick mode when plugged in).
2. Double-click **`run.bat`** (or run `.\.venv\Scripts\python.exe main.py`).
3. Verify your sticks move in the **Live Telemetry** panel on the left.
4. Pick a preset that matches your T8L gimbal springs:
   - **T8L Out-of-Box Racing (Left X Steer + Right Y Gas/Brake)** — works with stock T8L springs (no centering spring needed on Left Y).
   - **RC Mode 2 Standard (Right X Steer + Left Y Gas/Brake)** — classic RC layout if your Left Y stick self-centers.
   - **Right-Stick All-in-One** — single-stick steering + gas/brake on the right gimbal.
   - **Drone Throttle (Left Y Full Gas + Right Y Brake)** — uses the non-centering Left Y as cruise throttle.
5. Click **START XBOX OUTPUT**, then launch **Forza Horizon 6**.

## Recommended Forza Horizon 6 In-Game Settings

- **Steering Axis Deadzone Inside**: `0`
- **Steering Axis Deadzone Outside**: `100`
- **Steering Linearity**: `50` (keep linear in Forza so this app's RC Expo curve handles center precision cleanly)

## Features

- **125 Hz Low-Latency Xbox 360 Emulation** via ViGEmBus (`vgamepad`) + background SDL2 polling (`SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1`), so input keeps flowing while Forza Horizon 6 is in the foreground.
- **RC Expo, Deadzone, Sensitivity & Smoothing** with a live response curve graph.
- **Interactive Wiggle & Auto-Bind Capture** for axes, push buttons, hats, and 2-pos / 3-pos aux switches.
- **Hold vs Pulse Mode** for buttons/switches (use `pulse` when mapping a latching toggle switch to Shift Up/Down, Map, or Pause).
- **2-Step Gimbal Calibration** (Center capture + Full-Range sweep) saved per profile in `profiles/`.
