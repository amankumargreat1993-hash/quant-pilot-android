# Legacy Android screen-capture companion (not used in V5.7.0)

This folder is retained only for source compatibility with the older QUANT PILOT capture APK. **It is not part of the current V5.7.0 workflow.** The user-selected architecture is direct YouTube stream ingest with `yt-dlp` + FFmpeg in Termux; the Android phone is the remote dashboard/controller and must not capture its own screen or microphone for that path.

Do not install or start this legacy companion for current multi-stream monitoring. Open the Termux backend dashboard in Chrome instead. The legacy APK's package ID is intentionally retained so any already-installed old app is not broken by a namespace change. Its UI and permissions are not a current release acceptance target.

Real-money broker execution remains hard-locked in the backend even if legacy UI assets contain old mode labels.
