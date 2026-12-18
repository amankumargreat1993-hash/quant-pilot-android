# Release acceptance checklist

## Automated source checks
- [x] Python source compilation.
- [x] Python unit tests pass in build environment (see `PACKAGE_VALIDATION_REPORT.txt`).
- [x] Dashboard JavaScript syntax checks.
- [x] Visual field evidence, same-broadcast audio validation, layout classification and interruption WAIT gates.
- [x] Automatic broker state machine tests for partial fills, protective-stop recovery, idempotent tags, duplicate prevention, exit recovery and restart.
- [x] Per-stream manual Stop control remains available for starting and stale-worker states.

## External acceptance still required
- [ ] Install and run the installer on Windows 10 build 14393.
- [ ] Measure actual Qwen/Whisper CPU, memory and inference lag on the target PC.
- [ ] Compile the MQL5 EA in MetaEditor.
- [ ] Verify IC Markets actual DEMO/REAL terminal mode, symbol metadata, entry, SL/TP, partial/full exit, trailing and restart/reconnect.
- [ ] Verify Zerodha and Angel One authentication, registered static IP/API permissions, order-book states, partial fills, stop modification/cancellation and residual position protection.
- [ ] Complete an unattended soak test with PC awake and network available.
- [ ] Build the Android monitor APK from the included workflow.

Do not mark external acceptance complete without direct evidence from the target host/broker.
