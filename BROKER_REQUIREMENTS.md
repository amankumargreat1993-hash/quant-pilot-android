# Broker API requirements and current safety state

- Zerodha Kite Connect: quote and instrument APIs are kept separate from order placement. Zerodha's
  current support article states that a registered static IP is required for API order placement.
  The engine's live order endpoint remains hard-locked regardless of `.env` values.
- Angel One SmartAPI: its official SmartAPI notice says API order execution from 1 April 2026
  requires a registered static IP for client-generated algos. Other hosted/API arrangements can
  have different hosting and IP rules; verify the applicable account type with Angel One.
- The current app's Real mode is **review only**, not a real order mode. No real trades can be sent.

Official references:
- Zerodha static IP guide: https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/static-ip
- Angel One SmartAPI rule: https://smartapi.angelbroking.com/exchange-regulations
- Gemini Live docs: https://docs.cloud.google.com/gemini/platform/models/live-api
- Android MediaProjection foreground service: https://developer.android.com/reference/android/content/pm/ServiceInfo#FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
- Android playback capture restrictions: https://developer.android.com/reference/android/media/AudioPlaybackCaptureConfiguration
