# Full-speed raw controller v6.0

1. Upload firmware/minibot_raw/minibot_raw.ino with ESP32 Bluepad32. Keep RouteBluetooth.h beside it.
2. Refresh the web controller at http://127.0.0.1:8770/ (or run START.cmd after extracting this ZIP).
3. Connect the robot's outgoing Bluetooth port, Start microphone, New run, Enable live control.

This upload is REQUIRED: earlier v4 firmware limits motor output to 25%. The new app checks for v6 firmware before allowing full-speed control. No firmware has been uploaded by Codex.

## Direction and timing

Drive and turning output is now 100%. Forward/back is inverted from v4.1 to match your observed robot direction. Your P4/P9 rear-cover and P6/P7 front-flipper angles are unchanged. Servo commands already go directly to their saved positions; servo hardware determines actual movement speed.

| Command | Result |
|---|---|
| forward, forwards, F | Forward for 1 second |
| back, backward, B | Back for 1 second |
| F1 / B1 | Forward/back for 0.5 seconds |
| F2 / B2 | Forward/back for 1 second |
| F3 / B3 | Forward/back for 1.5 seconds |
| left, L / right, R | Turn for 1 second |
| L1 degree 85 | Turn LEFT for 1 second; 85 is your requested angle |
| R0.5 degree 30 | Turn RIGHT for 0.5 seconds; 30 is your requested angle |
| left 85 / right 30 | Use the configured estimated-angle timing |
| U / servo up | Rear cover HOME: P4=160, P9=20 |
| D / servo down | Rear cover SCORE: P4=0, P9=180 |
| S / stop | Cancel current action, return to Preview |

F/B numbered commands use HALF-SECOND units (F1=0.5s, F2=1s). L/R numbered commands use SECONDS (L1=1s). Explicit durations are limited to 5 seconds per command.

NO IMU is used. An explicit duration is authoritative. Degree values cannot be measured or guaranteed; at full speed a 1-second turn may travel much farther than 85 degrees. Stop, link-loss timeout and the 90-second run limit remain active. Do not send combined commands; wait for each to finish. After Stop, enable live control again.

## Mic and letters

The laptop Microphone Array is captured through WASAPI at its native sample rate and resampled to 16kHz for ABR in Ubuntu WSL. The app bypasses the silent iVCam microphone. Choose another WASAPI mic in Settings if needed. Save settings with microphone stopped and robot disconnected.

Type F1, B2, L1 degree 85, U, D or S in the command box and Send. Single-letter keyboard shortcuts work when the command box is not focused. Spoken full words also work; recognition waits for a short pause and processing.

## Files

control_app.py runs the local window; interface.html is its UI; commands.py parses words/letters/durations; robot_link.py sends Bluetooth commands; windows_mic.py captures Windows audio; voice_source.py runs ABR in WSL. Complete firmware and precompiled binaries are in firmware/.

## Validation

Firmware build passed, 18 regression tests passed, duration parsing and full-output packets were checked with simulated Bluetooth. Microphone capture and ABR inference were verified earlier. No robot was moved or flashed in this update. No license key is included.

## Left motor correction

Ports 1, 2 and 3 are inverted inside writeDrive. Neutral 90 remains 90. Ports 10-12 and mechanism positions are unchanged. This correction requires uploading the updated minibot_raw sketch. The existing laptop forward/back inversion remains as previously requested.

## UP combined action (app v5.1)

Say or type the whole word UP: drive forward for 1 second with the existing direction inversion and full output, stop the motors, then command rear-cover SCORE (P4=0°, P9=180°). Cancellation or drive failure prevents the cover action. The separate letter U and the phrase servo up retain the previous HOME action (P4=160°, P9=20°). No firmware upload is required for this addition if the existing v5 firmware is installed.

## REDO — v6 firmware required

Say or type REDO: P4=180°, P9=0°, wait 1 second, then P4=0°, P9=180°. Motors stay at zero throughout. Stop/cancellation prevents remaining actions. Upload the updated firmware/minibot_raw/minibot_raw.ino because earlier firmware did not expose the exact 180°/0° position. All earlier commands, full speed, left motor-port inversion and UP forward-then-cover sequence remain.
