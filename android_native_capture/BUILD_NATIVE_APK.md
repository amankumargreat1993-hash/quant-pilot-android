# Build QUANT PILOT Android remote-monitor APK

The repo GitHub Actions workflow builds the debug APK with Java 17, Android SDK 35 and Gradle 8.9. After the remote-monitor source is committed and pushed, open GitHub Actions, select **Build QUANT PILOT Android remote-monitor APK**, and download `QUANT_PILOT_ANDROID_REMOTE_MONITOR_APK`. The artifact ZIP contains `app-debug.apk`.

For a local build, install Android SDK Platform 35, Build Tools 35.0.0, JDK 17 and Gradle 8.9, then run from this directory:

```powershell
gradle --no-daemon :app:assembleDebug
```

APK output: `app/build/outputs/apk/debug/app-debug.apk`. The app connects to the Windows dashboard URL entered at first launch. It is a remote monitor, not the old screen-capture client.
