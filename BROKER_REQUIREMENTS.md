# Broker configuration and execution notes

## Zerodha Kite
- Configure API key/secret and complete the broker's current login/session workflow locally in `backend/.env`.
- Instrument master, token, expiry, lot size and tick size are resolved from current broker data.
- DEMO mode is the internal paper ledger. LIVE mode automatically submits to Kite after visual/audio/quote/risk checks; no per-trade approval queue is used.
- Entry/order state is reconciled from the Kite order book. An open position is not recorded until a fill and active protective stop are verified.

## Angel One SmartAPI
- Configure API key, client code, PIN and current TOTP/session values only in the local environment; never put secrets in the dashboard log or Git.
- The separate adapter uses SmartAPI order book, exact symbol token and broker tick size for entry, stop, modification, cancellation and exit.
- DEMO mode is the internal paper ledger; LIVE mode automatically submits when the broker session/account and required network/API conditions are valid.

## IC Markets MetaTrader 5
- MT5 desktop must be running and signed in to the intended IC Markets account. Compile `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5` in MetaEditor and attach to the exact symbol chart.
- Set a random bridge token on both backend and EA; permit the backend base URL in MT5 WebRequest settings. Do not send the MT5 password through QUANT PILOT.
- The terminal reports DEMO/REAL mode and server. Backend mode must match. Entries and lifecycle actions are automatically dispatched without manual approval; only exact chart symbol and position ticket are managed.

## All brokers
- Configure account-specific order permissions, IP allowlists/static IP requirements and API access directly with the broker. Broker policies can change; consult each broker's current official documentation.
- Risk, fresh quote, spread/deviation, lot/tick, account identity, emergency halt and protective-stop recovery checks remain active.
- A request ID/order ID is not a fill. Check actual order book / MT5 Trade and Journal state. Unknown order state becomes CRITICAL_RECOVERY and is not blindly resubmitted.
