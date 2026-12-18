# QUANT PILOT — IC Markets MT5 setup (Windows)

1. Install and sign in to IC Markets MetaTrader 5 Desktop on the Windows PC.
2. In MT5 open **File → Open Data Folder → MQL5 → Experts** and copy `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5` into that folder.
3. Open MetaEditor, compile the EA with **F7**, and resolve any compile messages. The source package does not contain a compiled EX5 binary.
4. In MT5 **Tools → Options → Expert Advisors**, allow WebRequest for the exact backend base URL (normally `http://127.0.0.1:8000` when backend and terminal are on the same PC; if using a different host, use the trusted private LAN address and firewall only that host).
5. Set `InpBridgeToken` to the locally generated backend token (`QP_MT5_BRIDGE_TOKEN` in `backend/.env`). Do not publish it. Leave the terminal attached to the exact symbol in Market Watch, including suffix/prefix, such as `XAUUSD.a`; never assume the broker symbol.
6. Select DEMO or LIVE in the dashboard. The EA reports its actual IC Markets server and account mode and accepts only a matching mode. Entries and lifecycle actions are automatic after the stream starts—there is no per-trade approval queue.
7. The dashboard journal and MT5 Trade/History/Journal should be checked for broker-confirmed order/position results.

## Automated lifecycle

The EA verifies initial SL/TP, monitors each matching position by **ticket**, performs stop trailing, partial exit and full exit, processes presenter stop/target adjustments, reports server retcodes and reconciles accepted orders into actual position tickets. If protection cannot be verified, the EA attempts an emergency close and reports a recovery state. The backend does not infer a fill from an accepted request.

## Always-on requirements

MT5 desktop must remain running, connected and logged in. The PC must stay powered and awake; terminal updates, network loss, broker sessions and VPS/home-router restarts can interrupt the bridge. Use a reliable power/network connection. Do not expose the bridge token or backend endpoint to the public internet.

## Important verification

The MQL5 source must be compiled in the target MetaEditor and tested on an IC Markets DEMO account before using it on a LIVE account. This package's automated tests use simulated adapter/terminal responses; they do not prove that your broker will accept an order or that your actual symbol, account mode, lot size, stop level and server execution behavior match. A successful CTrade method return alone is not execution confirmation; the EA checks `ResultRetcode` and terminal position state.
