<div align="center">

# 🤖 RoboHax 2026 — PK MiniBot

**Voice-enabled robotics control | ESP32 • Python • Bluetooth**

![Release](https://img.shields.io/badge/release-v6.0-blue)
![Platform](https://img.shields.io/badge/platform-ESP32-orange)
![Python](https://img.shields.io/badge/language-Python-3776AB)
![Tests](https://img.shields.io/badge/reported_tests-22-success)

Competition robot control software developed for MiniBot robotics.

</div>

## Overview

PK MiniBot combines a laptop-hosted control dashboard, voice recognition and Bluetooth communication with ESP32 firmware. This repository documents the original winning controller release, v6.0.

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

The original application uses Windows, Python, ESP32 Bluepad32 and ABR voice recognition through Ubuntu WSL. Its local dashboard is hosted at `http://127.0.0.1:8770/`. Refer to the original release instructions when the source archive is added.

## Validation

The supplied v6.0 validation record reports a successful firmware build and 22 regression tests. Bluetooth packet output was checked using simulated serial. This does not constitute independent verification or a physical robot test.

## Roadmap

- Continuous keyboard control
- Autonomous recording and replay
- Integrated offline simulation
- Camera-assisted drift correction and colour recognition

These are planned upgrades, not features of the original v6.0 release.

## Repository status

Project documentation is available. The original source archive has not yet been uploaded.

## Author

Developed by [Pawan Kirpaul](https://github.com/Pawan-Kirpaul).
