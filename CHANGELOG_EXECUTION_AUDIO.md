# Confirmed execution audio alerts

- Added separate synthesized DEMO and REAL fill tones to the dashboard.
- Alerts are generated only after a simulated paper fill or a broker/MT5 terminal confirms a filled quantity. A submitted or accepted-but-unfilled order is not announced as executed.
- Entry fills, partial exits, full exits, protective-stop fills and emergency exits are represented in the durable execution-alert journal.
- Alerts include mode, broker, channel, symbol, filled quantity, fill price, and order/position reference where available.
- Stable event keys prevent duplicate tones when the backend retries reconciliation or receives a duplicate event.
- Browser audio is synthesized locally with Web Audio; no remote audio assets or extra downloads are required. The dashboard must be open, the Fill sounds toggle must be ON, and the browser requires a user gesture (for example, clicking Start on a livestream) before it permits audio playback.
