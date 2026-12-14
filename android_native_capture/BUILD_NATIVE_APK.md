# Build QUANT PILOT Capture APK

This repository contains source, not a precompiled APK. Build a debug APK with Android Studio (JDK 17, Android SDK Platform 35, Build Tools 35.0.0, Gradle 8.9) or use the included GitHub Actions workflow.

## GitHub Actions (recommended)

Push the project to a GitHub repository. The workflow `.github/workflows/build-native-apk.yml` runs on push changes under `android_native_capture/` or when the workflow changes, and on `workflow_dispatch`. It runs `:app:assembleDebug` and uploads `app-debug.apk` as artifact `QUANT_PILOT_V5_4_0_CAPTURE_DEBUG_APK`.

Open GitHub -> repository -> Actions -> latest successful `Build QUANT PILOT Capture APK` run -> Artifacts. Download and unzip the artifact.

## Android Studio

Open the `android_native_capture/` folder as a Gradle project, sync, and run:

```bash
gradle --no-daemon :app:assembleDebug
```

Output: `app/build/outputs/apk/debug/app-debug.apk`.

This is a debug APK, not a Play Store-ready signed release.
