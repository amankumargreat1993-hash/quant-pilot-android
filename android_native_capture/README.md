# QUANT PILOT Capture companion v1.2.0

Native Android companion for the QUANT PILOT Termux backend. It captures the visible Android screen with MediaProjection only after the user approves the system screen-sharing prompt.

## Use
1. Start the QUANT PILOT V5.4.0 backend in Termux at `127.0.0.1:8000`.
2. Open this companion. Paste a specific YouTube livestream/video URL. Choose DEMO or REAL ACCOUNT (read-only), a broker label and underlying.
3. Tap START MONITORING. Grant microphone permission and approve Android screen sharing. Choose Entire screen where that option is available.
4. The companion opens the YouTube link. Start playback. Return to QUANT PILOT dashboard in Chrome.
5. The Android notification should report uploaded frame count. The dashboard preview should show CAPTURE LIVE and a sequence number. A heartbeat is sent every 5 seconds to distinguish companion connection from successful frame upload.

## Capture properties
- About 1 JPEG frame per second, maximum 1920 px long side, quality 85. Not pixel-perfect or full refresh-rate recording.
- 16 kHz mono audio. Tries app playback capture, falls back to microphone if playback capture is unavailable or silent.
- Full-screen capture may include personal data; hide notifications and close sensitive apps before starting. Android may block protected/secure content.

## Mode meaning
- DEMO: selects virtual/paper context only.
- REAL ACCOUNT: context only in the native companion; connect Zerodha or Angel One in the dashboard. The backend supports read-only broker funds/positions/quotes. API order placement is disabled.

This project does not contain a compiled APK. Use GitHub Actions workflow or Android Studio to build the debug APK.
