# GitHub publication — QUANT PILOT V5.7.0

The GitHub repository `amankumargreat1993-hash/quant-pilot-android` currently has `main` and `mission-docs` branches. The last observed `mission-docs` head was `aeea00e04a305c9e869055fd640ecc89e413738f`. The connected GitHub write integration returned HTTP 403 (`Resource not accessible by integration`) for Contents API and Git Data API writes during this session. Therefore no new commit or push is claimed by this handoff.

Use an authenticated local Git checkout from a device where GitHub credentials are configured. Do not paste a PAT, password, SSH private key or credential into ChatGPT or project files.

## Safe import and push

1. Back up your existing project and user data. Preserve `backend/.env`, `backend/quant_pilot_demo.sqlite3`, `backend/.multi_stream_channels.json`, `backend/.multi_stream_settings.json`, `backend/.multi_stream_secret`, and `backend/.mt5_bridge_secret`.
2. Download and extract this V5.7.0 release archive into a separate temporary directory. Do not extract over the working checkout without a backup.
3. In your authenticated local checkout, switch to the existing `mission-docs` branch and fetch the remote:

   ```bash
   cd ~/quant-pilot-android-main
   git fetch origin
   git switch mission-docs
   git pull --ff-only origin mission-docs
   ```

4. Copy the release source files over the checkout while preserving the runtime files listed above. Do not copy `.git`, `.env`, SQLite databases, logs, generated secrets, user channel/settings files, caches, virtual environments or Android build output. Ensure the canonical `MASTER_PROJECT_PROMPT.md` is at repository root and the original mission is at `docs/QUANT_PILOT_MISSION.md`.
5. Before staging, run:

   ```bash
   bash scripts/validate_source.sh
   python -m unittest discover -s tests -v
   git diff --check
   git status --short
   ```

6. Inspect `git status` and `git diff` to confirm no local credentials, bridge secrets, user database or channel configuration is staged. Stage source/docs only, then commit and push:

   ```bash
   git add .github MASTER_PROJECT_PROMPT.md README.md README_ANDROID.md \
     CHANGELOG_V5_7_0.md IMPLEMENTATION_STATUS.md VALIDATION_REPORT.md \
     STREAM_INGEST_TERMUX.md MULTI_STREAMS_ICMARKETS_MT5.md WINDOWS_MT5_SETUP.md \
     HOW_TO_START.txt UPDATE_INSTRUCTIONS_TERMUX.txt BUILD_STATUS.txt \
     CURRENT_STATUS_SIMPLE.txt scripts backend mt5 tests android_native_capture docs
   git diff --cached --check
   git status --short
   git commit -m "Complete QUANT PILOT V5.7.0 presenter-gated Demo release"
   git push origin mission-docs
   git fetch origin
   git rev-parse origin/mission-docs
   ```

7. Open a pull request from `mission-docs` to `main`. Review the diff, run GitHub Actions, and merge only after CI and manual review pass. Do not force-push or rewrite history.

## Important

The V5.7.0 release candidate is not externally accepted for live unattended trading. Keep NSE and MT5 real-money execution hard-locked and remain in Demo for at least one month. The MT5 EA must first compile in MetaEditor and pass actual IC Markets Demo fill, partial-fill, stop/target and restart/reconnect tests. Physical Android acceptance must also be completed.
