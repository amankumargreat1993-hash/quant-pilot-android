# QUANT PILOT V5.5.0 — Android livestream capture and broker dashboard

Local Termux backend plus a native Android capture app. It samples the phone screen about 5 times a second (JPEG, max side 1920, quality 85), transcribes speech, and reviews frames about every 8 seconds.

## Modes

- DEMO: paper positions only. No broker order.
- REAL ACCOUNT: quotes, funds, and positions. API orders stay off until `LIVE_ORDERS_ENABLED=true` in `backend/.env`. Unattended orders also need `AUTO_EXECUTE=true` and the phone mode set to REAL. `MIRROR_BOTH_BROKERS=true` sends the same signal to Zerodha and Angel One. `POST /api/live/kill` blocks new orders immediately.

Each live buy also sends a broker-side sell SL-M. That is not a fill guarantee. Zerodha and Angel One reject API orders unless the host IP is registered as static.

## Capture

Android MediaProjection, about 5 FPS, not a lossless recording. YouTube DRM frames can be black. Playback-audio capture falls back to the microphone; use the speaker.

## APK

This tree does not contain a compiled APK. Push it to GitHub. The workflow builds `app-debug.apk` and uploads artifact `QUANT_PILOT_V5_5_0_CAPTURE_DEBUG_APK`. It is a debug APK for your phone, not a Play Store release.