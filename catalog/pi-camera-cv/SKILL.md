---
name: pi-camera-cv
description: >-
  Build, test, and deploy Raspberry Pi camera computer-vision pipelines (OpenCV
  blob/spaghetti detection, time-lapse capture, MJPEG/RTSP streams) for 3D
  printers (Prusa/OctoPrint/Klipper). Use when writing Pi camera scripts,
  tuning CV thresholds, or testing pipelines cross-platform on Windows/Linux.
---

# Raspberry Pi Camera & OpenCV Monitoring

Design and test headless computer-vision monitoring scripts (such as Prusa
print-failure / blob / spaghetti detection) so they can be developed and
unit-tested on Windows/macOS and deployed cleanly to a Raspberry Pi.

## Architecture Pattern (Cross-Platform Testable)

1. **Separate Pure CV Logic from Camera Hardware**
   - Put frame preprocessing, ROI cropping, background subtraction, contour/blob
     filtering, and alert scoring in a pure module taking `numpy.ndarray` frames.
   - Isolate `picamera2` / `cv2.VideoCapture` / HTTP MJPEG snapshot fetching behind
     a thin `FrameSource` protocol so unit tests on Windows/Linux run offline
     with synthetic or saved PNG/JPG test frames.

2. **Raspberry Pi Camera Capture Options**
   - **Pi OS Bookworm+ (libcamera)**: `picamera2` (`Picamera2().capture_array()`)
     or `rpicam-still` / `rpicam-vid`.
   - **OctoPrint / Mainsail / Fluidd MJPEG**: Fetch frames via `urllib.request`
     or `cv2.VideoCapture("http://<pi-host>:8080/?action=stream")` without
     claiming exclusive hardware access to `/dev/video0`.

3. **Blob & Print-Defect Detection Guardrails**
   - Mask out the print head/extruder and static bed borders (ROI polygon) to
     avoid false positives from normal nozzle travel.
   - Require **N consecutive anomalous frames** (temporal hysteresis) and a
     minimum contour area (`min_area_px`) before triggering an alert or pause.
   - Log diagnostic overlays (bounding boxes + score) to a bounded ring buffer
     on disk so SD cards don't fill up.

4. **Deployment on Raspberry Pi**
   - Run as a `systemd` user/system service with `Restart=on-failure` and a
     dedicated `venv` (`--system-site-packages` if using apt `python3-picamera2`).
