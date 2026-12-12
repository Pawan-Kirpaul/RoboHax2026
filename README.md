<div align="center">

# 🤖 RoboHax 2026 — PK MiniBot

**Voice-enabled robotics control | ESP32 • Python • Bluetooth**

![Release](https://img.shields.io/badge/release-v6.0-blue)
![Platform](https://img.shields.io/badge/platform-ESP32-orange)
![Python](https://img.shields.io/badge/language-Python-3776AB)
![Tests](https://img.shields.io/badge/reported_tests-22-success)

Developed for the [Lord of Robots MiniBot Autonomous Control Challenge](https://lordofrobots.com/pages/robohax2026) — October 24, 2026.

</div>

## Overview

PK MiniBot is a voice-enabled augmented-control robotics project combining a laptop-hosted dashboard, speech recognition, Bluetooth communication and ESP32 firmware. This repository preserves the original competition controller, v6.0.

## Competition — Sector Siege Autonomous Control Challenge

| Event | Details |
| --- | --- |
| Competition | ROBOHAX 2026 — MiniBot Autonomous Control Challenge |
| Date | October 24, 2026 |
| Venue | SPUR Innovation Centre, Waterloo, Ontario, Canada |
| Game | Sector Siege |
| Format | Three scored 90-second attempts |
| Control approach | Voice-enabled augmented control |

The challenge required teams to develop a MiniBot capable of completing Sector Siege scoring tasks without conventional direct teleoperation. Robots competed to claim movable tiles and fixed platforms, with rankings based on the average performance across three attempts. The rules allowed external processing and eligible supervisory input, making software architecture and reliability important engineering considerations.

Source: [Official ROBOHAX 2026 event information and challenge rules](https://lordofrobots.com/pages/robohax2026).

## My engineering solution

Rather than relying on a conventional joystick alone, I developed a voice-enabled control architecture that separates command recognition, behavior execution and hardware actuation.

- **Voice recognition:** Integrated microphone capture and speech recognition so spoken commands could be interpreted by the laptop application.
- **Command processing:** Developed a Python command layer that translates recognized inputs into predefined robot behaviors, including timed movement and mechanism macros.
- **Wireless communication:** Used Bluetooth to send commands from the laptop to the robot's LoR Core controller.
- **Embedded control:** Implemented ESP32 firmware responsible for executing movement and mechanism commands.
- **Operator dashboard:** Built a local browser interface to manage the connection, issue commands and monitor the control session.
- **Reliability:** Incorporated stopping logic, connection-loss protection, a match-duration limit and simulated serial regression tests.

This approach reduced the need for repetitive manual inputs by packaging robot actions into reusable commands. It is best described as voice-enabled augmented control rather than fully independent perception and navigation. The v6.0 release documents the implemented system, not a hypothetical redesign.

## Features

- Browser-based local control dashboard
- Bluetooth communication with LoR Core hardware
- Voice and typed command processing
- Timed movement and mechanism macros
- Stop, connection-loss protection and a 90-second run limit
- Simulated serial regression testing

## Architecture

```mermaid
flowchart LR
    A[Microphone / Keyboard] --> B[Python controller]
    C[Web dashboard] --> B
    B --> D[Bluetooth link]
    D --> E[ESP32 firmware]
    E --> F[Robot mechanisms]
```

## Project structure

The original release archive contains the following source files:

| File | Purpose |
| --- | --- |
| control_app.py | Local control application |
| interface.html | Browser interface |
| commands.py | Command parsing |
| robot_link.py | Bluetooth communication |
| windows_mic.py | Windows microphone capture |
| voice_source.py | Voice recognition integration |
| ports.py | Port utilities |
| test_raw.py | Regression tests |
| firmware/minibot_raw/ | ESP32 firmware |
| START.cmd | Windows launcher |
| VALIDATION.json | Release validation record |

## Getting started

The original application uses Windows, Python, ESP32 Bluepad32 and ABR voice recognition through Ubuntu WSL. Its local dashboard is hosted at `http://127.0.0.1:8770/`. See [START-HERE.md](START-HERE.md) for the full setup and command reference.

## Validation

The supplied v6.0 validation record reports a successful firmware build and 22 regression tests. Bluetooth packet output was checked using simulated serial. This does not constitute independent verification or a physical robot test.

## Repository status

The original v6.0 source archive, firmware and compiled binaries are included in this repository.

## Author

Developed by [Pawan Kirpaul](https://github.com/Pawan-Kirpaul).
