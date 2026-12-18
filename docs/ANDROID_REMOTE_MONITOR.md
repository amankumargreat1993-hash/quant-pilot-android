# Android phone remote monitor

The QUANT PILOT Android app is a thin WebView wrapper around the Windows dashboard. The Windows PC remains the only backend and AI host. The APK does not capture the phone screen, download models or independently run trading decisions.

## Build the APK

After the project changes are pushed to GitHub, open **Actions** → **Build QUANT PILOT Android remote-monitor APK**. Download the `QUANT_PILOT_ANDROID_REMOTE_MONITOR_APK` artifact from the successful run. The artifact is a ZIP containing the debug APK. Install the APK on Android 10 or newer. The repo workflow builds with Java 17 and Android SDK 35.

## Connect the phone

1. Connect Windows PC and Android phone to the same trusted home Wi-Fi/Ethernet network.
2. On Windows, set that network's profile to **Private**.
3. Double-click `START_QUANT_PILOT_PHONE.bat`. Approve the Windows UAC prompt so the script can add a firewall rule restricted to the Private profile and `LocalSubnet`.
4. Copy the PC IPv4 address shown by the script (for example `192.168.1.25`).
5. Open QUANT PILOT Monitor and enter `http://192.168.1.25:8000`.
6. The phone displays the same dashboard: saved/searchable feeds, current feed state, frames, audio/transcripts, model reviews, presenter instruction ledger, Demo positions, broker/MT5 bridge state and errors.

Use `STOP_QUANT_PILOT_PHONE.bat` to stop the LAN phone session and remove its firewall rule, or `STOP_QUANT_PILOT.bat` for a desktop-only session. The normal `START_QUANT_PILOT.bat` remains localhost-only for desktop use.

## Security

The phone monitor requires binding FastAPI to `0.0.0.0` on the PC, but the companion launcher allows inbound TCP 8000 only from the local subnet on a Private Windows network profile. The FastAPI dashboard API does not provide full user authentication in this release; therefore use only a trusted home LAN, do not enable router port forwarding, do not use public/guest Wi-Fi, and remove the firewall rule when you no longer need phone access. llama.cpp remains localhost-only on port 8080.
