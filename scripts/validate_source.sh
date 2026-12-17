#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
python -m py_compile backend/main.py
node --check backend/static/live-monitor.js
node --check backend/static/capture-preview.js
node --check backend/static/app.js
node --check backend/static/monitor.js

# Model/API contracts for the browser monitor and native capture companion.
grep -q 'gemini-3.8-live' backend/.env.example
grep -q 'gemini-3.8-flash' backend/.env.example
grep -q "responseModalities: \['AUDIO'\]" backend/static/live-monitor.js
grep -q 'outputAudioTranscription: {}' backend/static/live-monitor.js
grep -q "mediaResolution: 'MEDIA_RESOLUTION_HIGH'" backend/static/live-monitor.js
grep -q 'gemini-3.8-live' android_native_capture/app/src/main/java/ai/sumedhhkumar/quantpilot/CaptureService.java
grep -q 'inputAudioTranscription' android_native_capture/app/src/main/java/ai/sumedhhkumar/quantpilot/CaptureService.java
grep -q 'requestStructuredReview' android_native_capture/app/src/main/java/ai/sumedhhkumar/quantpilot/CaptureService.java
grep -q '/api/analyze-stream' android_native_capture/app/src/main/java/ai/sumedhhkumar/quantpilot/CaptureService.java
grep -q 'MEDIA_RESOLUTION_HIGH' android_native_capture/app/src/main/java/ai/sumedhhkumar/quantpilot/CaptureService.java
grep -q 'FOREGROUND_SERVICE_MEDIA_PROJECTION' android_native_capture/app/src/main/AndroidManifest.xml
grep -q 'FOREGROUND_SERVICE_MICROPHONE' android_native_capture/app/src/main/AndroidManifest.xml
grep -q 'LIVE_ORDERS_ENABLED' backend/main.py
grep -q 'maybe_auto_execute' backend/main.py
grep -q '/api/live/kill' backend/main.py
grep -q '/api/capture/frame' backend/main.py
grep -q '/api/capture/latest-frame.jpg' backend/main.py
grep -q 'uploadDashboardFrame' android_native_capture/app/src/main/java/ai/sumedhhkumar/quantpilot/CaptureService.java
grep -q 'latestCapturedFrame' backend/static/index.html
! grep -q "responseModalities: \['TEXT'\]" backend/static/live-monitor.js
! grep -q 'proactivity: {proactiveVideo: true}' backend/static/live-monitor.js
! grep -q 'outputAudioTranscription' android_native_capture/app/src/main/java/ai/sumedhhkumar/quantpilot/CaptureService.java

python -m py_compile backend/multi_stream_manager.py backend/mt5_stream_review.py backend/mt5_bridge.py backend/stream_ingest.py
node --check backend/static/multi-streams.js
grep -q 'max_channels.*MAX_CHANNELS' backend/multi_stream_manager.py
grep -q 'MT5_REAL_EXECUTION_RELEASED = False' backend/mt5_bridge.py
grep -q 'InpEnableRealTrading = false' mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5
grep -q 'multi-streams' backend/static/index.html

echo 'Source validation passed (Python + browser JS syntax + multi-stream/MT5 safety assertions).'
