# Buddy — Android WebView Wrapper

Thin full-screen Android wrapper (`com.cover100.buddy`) for the ESP32-hosted DesktopBuddy workout web app. All UI, state, and firmware updates remain hosted on the ESP32 so flashing Buddy automatically updates the app.

## Features
- **Full-screen WebView** loading `http://buddy.local` by default (persisted in `SharedPreferences`).
- **mDNS / IP resilience**: automatically runs Android `NsdManager` discovery for `_http._tcp.` (`buddy`) if `.local` fails, plus a Theme G offline fallback screen with **Retry**, quick-switch to `http://192.168.50.126`, editable custom server URL, and reset to `http://buddy.local`.
- **Unobtrusive Server Address shortcut**: long-press the **Buddy** launcher icon and tap **Server address** to change the URL at any time without adding chrome to the workout screen.
- **Cleartext LAN HTTP** enabled via `usesCleartextTraffic="true"` and `res/xml/network_security_config.xml` for Android 14/15 compatibility.
- **Native file downloads & uploads**:
  - Intercepts `blob:` and `data:` downloads (including `URL.createObjectURL` backups/CSVs from `dl()`) and standard HTTP downloads, saving directly to **Downloads** via `MediaStore.Downloads` (API 29+) or `Environment.DIRECTORY_DOWNLOADS` (API 26–28).
  - Supports `<input type="file">` via `ACTION_OPEN_DOCUMENT` for Backup Import/Restore (`.json`) and OTA firmware (`.bin`) uploads.
- **Workout-friendly polish**: `FLAG_KEEP_SCREEN_ON` while in the foreground, edge-to-edge safe-area & display cutout insets (S22 Ultra punch-hole / gesture bar safe), light `#F3F7F3` status & navigation bars with dark icons, clean WebView back navigation, and Theme G Dark Emerald adaptive launcher icon.

## Requirements
- JDK 17 (`JAVA_HOME`)
- Android SDK with `platforms;android-35` and `build-tools;35.0.0` (`ANDROID_HOME`)

## Building

### Debug APK
```bash
cd android
./gradlew test assembleDebug
```

### Signed Release APK
Keep your release keystore **outside** the git repository (never commit `.jks`, `.keystore`, or passwords).

1. Generate a keystore once (if you do not already have one):
   ```bash
   keytool -genkeypair -v \
     -keystore ~/.android-keys/buddy-release.jks \
     -storetype PKCS12 \
     -alias buddy-release \
     -keyalg RSA -keysize 2048 -validity 10000 \
     -dname "CN=Buddy, OU=DesktopBuddy, O=Cover100, L=Brisbane, ST=QLD, C=AU"
   ```
2. Provide signing credentials via environment variables (recommended) **or** a local git-ignored `android/keystore.properties` file:
   ```bash
   export BUDDY_KEYSTORE_PATH="$HOME/.android-keys/buddy-release.jks"
   export BUDDY_KEYSTORE_PASSWORD="..."
   export BUDDY_KEY_ALIAS="buddy-release"
   export BUDDY_KEY_PASSWORD="..."
   ```
   *(Or create `android/keystore.properties` with `storeFile`, `storePassword`, `keyAlias`, `keyPassword`.)*
3. Run unit tests and build the signed release APK:
   ```bash
   cd android
   ./gradlew test assembleRelease
   ```
   Output APK: `android/app/build/outputs/apk/release/app-release.apk`

4. Verify signature and manifest:
   ```bash
   $ANDROID_HOME/build-tools/35.0.0/apksigner verify --verbose --print-certs app/build/outputs/apk/release/app-release.apk
   $ANDROID_HOME/build-tools/35.0.0/aapt2 dump badging app/build/outputs/apk/release/app-release.apk
   ```

## Installing on Samsung Galaxy S22 Ultra
Transfer `Buddy.apk` to the phone (or run `adb install -r Buddy.apk`) and tap it to install (allow installing unknown apps from Files/browser if prompted).
