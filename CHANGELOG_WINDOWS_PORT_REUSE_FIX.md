# Windows startup: safe port-8000 reuse

The Windows start script is now idempotent.

- If port 8000 already serves QUANT PILOT's expected `/api/health` version (`6.0.0-auto-execution`) and reports `manual_trade_approval_required: false`, the launcher reuses that backend rather than starting a second Uvicorn process.
- It checks the local Qwen endpoint on port 8080 and starts the bundled `llama-server.exe` only when the local model endpoint is not responding.
- It opens `http://127.0.0.1:8000` and exits successfully when reusing the already-running backend.
- If the listener is not positively identified as this QUANT PILOT build, the launcher prints PID/process details and exits without killing or modifying that process.
- The same canonical PowerShell launcher is used by `apply_windows_local_ai.py`, so reinstalling/reapplying the Windows patch does not restore the previous non-idempotent launcher.

No user database, saved channel catalogue, model cache, `.env`, broker credential or active process is modified by the reuse check.
