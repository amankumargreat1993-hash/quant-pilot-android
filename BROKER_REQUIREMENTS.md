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

## IC Markets MetaTrader 5

- IC Markets supports MetaTrader 5 and Expert Advisors written in MQL5 on the MT5 platform. This QUANT PILOT integration uses an EA on an IC Markets MT5 desktop terminal or Windows VPS; the MT5 Android app is only for monitoring and manual account management.
- The QUANT PILOT EA uses MT5 `WebRequest` to poll the local/private backend. Add the trusted backend base URL under MT5 Tools → Options → Expert Advisors → Allow WebRequest for listed URL. This URL permission is required by MetaTrader and is not enabled automatically by QUANT PILOT.
- The current bridge permits dashboard-approved DEMO signals only. REAL execution is hard-locked server-side and in the EA until the integration has been compiled and forward-tested on the exact IC Markets account/symbol, including partial-fill/restart behaviour and protective-exit verification.
- Verify the specific IC Markets entity/server, account type, exact symbol name and suffix, contract size, tick value, minimum lot/step, stop distance, spread, commission, swap, margin and execution policy from the logged-in terminal. Do not infer these from a generic XAUUSD/BTCUSD symbol name.
- IC Markets' support material states that it does not provide FIX API into MetaTrader 4/5; this implementation therefore uses an MT5-side Expert Advisor bridge rather than a FIX session.

References:
- IC Markets MT5 platform and MQL5/Expert Advisor support: https://www.icmarkets.eu/en/forex-trading-platform-metatrader/metatrader-5
- IC Markets help centre (FIX API and VPS information): https://www.icmarkets-global.com/en/help-resources/help-centre
- MetaTrader 5 WebRequest reference: https://www.mql5.com/en/docs/network/webrequest
- MetaTrader 5 terminal WebRequest allow-list setting: https://www.metatrader5.com/en/terminal/help/algotrading/trade_robots_indicators
