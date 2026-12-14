# DEMO and REAL ACCOUNT modes

## DEMO — virtual account
- Starts with the configured virtual capital (default ₹1,00,000).
- Lets you open/close simulated long CE/PE positions.
- Applies max risk and max-open-position limits from `.env`.
- Uses manual demo premium or a fresh selected broker quote.
- Sends no order to Zerodha or Angel One.

## REAL ACCOUNT — broker data and review only
- Connect Zerodha through Kite Connect OAuth or Angel One through SmartAPI login/TOTP.
- Load live NIFTY/BANKNIFTY option contracts and refresh quotes.
- Read available funds and current open positions.
- Real order placement, modification and cancellation are intentionally disabled. Use the official broker app for any live trade.

The API order endpoints require a registered static IP under current India broker rules from 1 April 2026. Static IP registration and approved broker API access are the account holder's responsibility. This Android/Termux build does not provide a compliant, hardened static-IP execution host or a tested server-side protective-exit manager, so it must not send orders.

Zerodha API secret and both broker tokens remain on the Termux backend. Angel One PIN/TOTP are sent from the local dashboard to `127.0.0.1` only. Never expose the backend to the public internet.
