# GitHub release and APK build

The Windows installer creates/updates the local `QUANT-PILOT-WINDOWS` working tree, runs Python compilation and the complete test suite, stages changes, commits, and attempts `git push origin main` using Git Credential Manager.

If the push does not complete, open PowerShell and run:

```powershell
git -C "$env:USERPROFILE\QUANT-PILOT-WINDOWS" status --short
git -C "$env:USERPROFILE\QUANT-PILOT-WINDOWS" push origin main
```

Never commit `backend/.env`, private bridge tokens, API keys, TOTP/PIN, SQLite databases, model files, keystores or logs. The repository `.gitignore` excludes local runtime secrets and data.

## Android monitor APK

After the GitHub push, open Actions → **Build QUANT PILOT Capture APK** → Run workflow. Download the generated debug APK artifact. This ZIP contains source and workflow, not a prebuilt APK.

## Live-execution validation

Automatic DEMO/LIVE routing is implemented without per-trade manual approval. Before using a real account, configure the broker's required API permission and registered static IP, compile the MT5 EA in MetaEditor, and confirm real order/exit reconciliation in the broker terminal. The local unit tests use mocks and are not broker acceptance evidence.
