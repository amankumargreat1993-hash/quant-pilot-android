# QUANT PILOT Android remote monitor

The Windows PC is the inference/execution host in this release. The Android source is a remote dashboard/monitor client; it does not run Qwen/Whisper or host the IC Markets MT5 Expert Advisor.

1. Keep QUANT PILOT running on Windows and allow the phone and PC to communicate over the same trusted private network (or a private VPN). Do not expose the backend port publicly.
2. Configure the Android monitor with the Windows backend address and open the dashboard from the phone browser or monitor app.
3. The dashboard shows detected streams, stream Start/Stop controls, AI freshness, visual/audio evidence, broker selection and the trade journal.

The ZIP contains Android Studio source and the GitHub Actions APK workflow, not a precompiled APK. After pushing the source to GitHub, run the **Build QUANT PILOT Capture APK** workflow and download its debug artifact. The actual Android SDK/Gradle build is not performed in this package build environment.
