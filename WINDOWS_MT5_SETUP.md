# QUANT PILOT + IC Markets MT5 — Windows PC and Android phone setup

This release uses two devices:

- **Android phone:** Termux runs the QUANT PILOT FastAPI backend and the phone browser shows the dashboard. The Android MT5 app can monitor the same IC Markets account.
- **Windows PC:** IC Markets MT5 desktop runs `ICMarkets_QuantPilot_Bridge.mq5`. The PC must stay powered on, connected and logged in while the Expert Advisor is operating.

The MT5 Android app cannot run Expert Advisors. The EA is the part that polls QUANT PILOT and submits an approved order to the IC Markets **DEMO** terminal.

## 1. Keep the backend on Android

Follow `STREAM_INGEST_TERMUX.md` to install Python, FFmpeg and the project requirements. Copy `backend/.env.example` to `backend/.env`, add your Gemini key locally, and start the backend from Termux:

```bash
cd ~/quant-pilot-android-main/backend
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --log-level info
```

Use `http://127.0.0.1:8000` in Chrome on the phone. Keep the active stream limit at four or lower until device stability is measured.

## 2. Connect the Windows PC securely

`127.0.0.1` on Windows means the PC itself, not the phone. To allow the MT5 EA on Windows to reach the phone backend:

1. Connect the phone and PC to the same trusted private Wi-Fi/LAN.
2. Find the phone's private LAN IP in Android Wi-Fi network details.
3. Stop the backend with CTRL+C and restart it on Android using `--host 0.0.0.0`:

   ```bash
   cd ~/quant-pilot-android-main/backend
   python -m uvicorn main:app --host 0.0.0.0 --port 8000 --log-level info
   ```

4. In Windows, open a browser and test `http://PHONE_LAN_IP:8000/api/health` (replace the placeholder with the phone's private IP). It should return `ok: true`.
5. Do not port-forward port 8000 or expose the dashboard/API to the public internet. Use a private VPN for off-LAN access and firewall restrictions so only trusted devices can reach the backend.

The dashboard remains available on the phone at `http://127.0.0.1:8000`.

## 3. Prepare the IC Markets DEMO terminal

1. Install MT5 desktop on Windows and sign in to your IC Markets DEMO account.
2. Verify the account mode is DEMO and the server name includes `ICMarkets`. This release rejects other brokers and non-DEMO accounts.
3. In MT5 choose **File → Open Data Folder → MQL5 → Experts**.
4. Copy `mt5/Experts/ICMarkets_QuantPilot_Bridge.mq5` into the Experts folder.
5. Open MetaEditor, open the file and press **F7**. Resolve any compiler messages before attaching the EA.
6. In MT5 choose **Tools → Options → Expert Advisors** and allow WebRequest for the exact base URL, such as `http://PHONE_LAN_IP:8000`.
7. Attach the compiled EA to the exact symbol chart shown in Market Watch. If the broker suffix is `.a`, `.r`, etc., use that exact symbol in the QUANT PILOT dropdown; the code does not guess suffixes.

## 4. Set the bridge token

Generate a long random token in Termux:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put it in `backend/.env` as `QP_MT5_BRIDGE_TOKEN=...`, restart the backend, and enter the identical value in the EA's `InpBridgeToken` input. Do not paste this token into chat, send it to anyone, or include it in screenshots. Keep `.env` out of Git.

## 5. Start a monitored DEMO review

1. On the phone, open the QUANT PILOT dashboard and choose **MetaTrader 5 · IC Markets**.
2. Select an MT5 livestream and confirm the exact symbol. Start the stream and wait for its independent status, transcript and AI review.
3. A candidate must be a current explicit call with matching symbol, BUY/SELL direction, entry, SL and TP, valid price geometry and at least 90% reading confidence.
4. Press **Queue for MT5 demo**, review the candidate, then explicitly press **Approve DEMO**. The EA will only poll approved DEMO candidates.
5. Check MT5 Experts/Journal, broker order history, the position's SL/TP and the phone's MT5 app. `PLACED` means the broker accepted an order request; it is not the same as a confirmed fill.

## 6. Test-period and safety rules

- Keep this system in DEMO for at least one month of evaluation. Do not enable live execution.
- The backend hard-locks MT5 REAL approval. The EA also checks account mode and the IC Markets server label before polling.
- The NSE/BankNifty real broker order routes remain hard-locked as well.
- The default EA risk budget is 0.25% of DEMO equity per order, with a 2% daily loss pause. These are configurable EA limits, not guaranteed maximum losses; gaps, slippage, spread, fees and liquidity can increase loss.
- The EA source has not yet been compiled or forward-tested in your actual Windows/IC Markets environment. Do not treat the integration as production-ready until those tests have passed.
