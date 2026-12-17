# QUANT PILOT V5.7.0 — IC Markets MT5 Demo setup (Windows PC + Android)

The Android phone hosts Termux, direct YouTube ingest and the browser dashboard. A Windows PC runs IC Markets MT5 desktop and the MQL5 Expert Advisor. The Android MT5 app is for monitoring; it cannot host Expert Advisors.

## 1. Start QUANT PILOT on Android

Follow `STREAM_INGEST_TERMUX.md` to install dependencies, configure `backend/.env`, and start FastAPI on `127.0.0.1:8000`. Open the dashboard in Chrome. Keep the system in DEMO; real order execution is hard-locked in this release.

## 2. Connect the PC to the phone backend

`127.0.0.1` on Windows refers to the PC, not the phone. Put both devices on the same trusted private Wi-Fi/LAN or VPN. If using a LAN, restart the backend bound to all phone interfaces:

```bash
cd ~/quant-pilot-android-main
QP_BIND_HOST=0.0.0.0 bash scripts/start_backend.sh
```

Find the phone's private LAN IP in Android Wi-Fi settings. From Windows, confirm `http://PHONE_LAN_IP:8000/api/health` returns `ok: true`. Do not port-forward port 8000 or expose the dashboard/API directly to the public internet. Restrict the phone firewall/hotspot/LAN and use a private encrypted VPN for off-LAN use.

## 3. Prepare IC Markets DEMO in MT5 desktop

1. Install MT5 desktop on Windows and sign in to the IC Markets **DEMO** account.
2. Verify the actual account mode is Demo and the server label contains `ICMarkets`.
3. In MT5, select **File → Open Data Folder → MQL5 → Experts**.
4. Copy `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5` there, open MetaEditor and press F7. Resolve all compiler errors before attaching the EA.
5. In MT5 select **Tools → Options → Expert Advisors** and allow WebRequest for the exact backend URL (for example `http://PHONE_LAN_IP:8000`).
6. Attach the EA to the exact symbol chart shown in Market Watch. A broker suffix such as `.a` or `.r` must match exactly; the software will not guess symbol aliases.

The MQL5 file is source code only. It has not been compiled in MetaEditor or forward-tested on an actual IC Markets account in this build environment.

## 4. Set the private bridge token

Generate the token locally in Termux:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put it in `backend/.env` as `QP_MT5_BRIDGE_TOKEN=...`, restart the backend, and enter the same value in the EA's `InpBridgeToken` input. Never share the token in chat, screenshots or Git.

## 5. Presenter-only queue and Demo approval

1. In the phone dashboard select **MetaTrader 5 · IC Markets**, choose a channel, confirm the exact MT5 symbol, and start that stream.
2. The AI market review is advisory. It cannot queue an MT5 trade.
3. The separate presenter-command validator must identify an explicit, current, unambiguous spoken ENTRY that matches the exact terminal symbol, has complete entry/SL/TP geometry and sufficient extraction confidence.
4. Only the validated item in the **Presenter instruction ledger** displays **Queue presenter call for MT5 DEMO**. Press that to create a separate queue item.
5. Review the queue item and explicitly choose **Approve DEMO**. The EA will poll only approved Demo items for the matching exact chart symbol.
6. Inspect MT5 Experts/Journal, order history, actual position volume, and protective SL/TP. `PLACED` means request accepted, not a confirmed fill.

## 6. Known integration boundary — fill/reconnect acceptance

The current EA reports immediate confirmed fills as `EXECUTED` only after locating the position and verifying nonzero SL and TP. It separately reports an accepted-but-unfilled request as `PLACED`. The EA source does not yet include a compiled/validated asynchronous order/deal reconciliation callback for every delayed/partial-fill/reconnect case. A `PLACED` order therefore requires manual checking in MT5; do not assume it is filled, protected, or fully reconciled. Do not use this bridge unattended until this acceptance test is implemented and passed on the target terminal.

## 7. One-month Demo gate and real-money lock

- Keep at least one month of Demo testing before considering any live deployment.
- Real NSE broker orders and MT5 real-account execution are hard-locked in the backend. Environment flags and EA inputs cannot unlock them.
- The EA default risk budget is 0.25% of Demo equity per order and daily pause at 2% equity drawdown. These are local controls, not guaranteed maximum losses; gaps, slippage, spread, fees and execution behaviour can exceed estimates.
- No credentials, private keys, bridge tokens, `.env`, SQLite database or runtime state should be committed to Git.
