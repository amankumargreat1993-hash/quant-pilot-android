# DEMO and LIVE modes

DEMO is the persistent internal paper-trading ledger for NSE and a matching DEMO MT5 terminal can be selected for terminal-based simulated execution. LIVE routes valid entries and presenter lifecycle commands automatically to the chosen broker/terminal without per-trade approval.

The dashboard's global mode must agree with the MT5 terminal's actual account mode. Zerodha and Angel One require successful local authentication and broker-approved API order permissions. Static-IP/API compliance may apply to order, modify and cancel requests. See `BROKER_REQUIREMENTS.md` and the official broker documentation.

Order acceptance is not a fill. QUANT PILOT persists each instruction and order tag, reconciles broker order-book status and fill quantity, verifies protective SL, and records partial/full exit receipts. If the broker cannot confirm an outcome, the order/position remains in recovery and is not blindly duplicated.
