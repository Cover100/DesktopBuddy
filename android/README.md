# Form — Standalone Offline Android App

Standalone Android app for **Form** (built from the shared `workout/web/src/` SPA, bundled locally into `android/app/src/main/assets/index.html` and loaded offline via AndroidX `WebViewAssetLoader` with zero Wi-Fi or ESP32 dependency).

## Architecture
- **Web bundle**: Built from `workout/web/src/` + `android/web/standalone-{api,ui}.js` + `android/web/standalone.css` via:
  ```bash
  node android/web/build-standalone.mjs
  ```
  This writes `android/app/src/main/assets/index.html` without touching `xiao/` or `workout/web/dist/`.
- **Offline persistence**: `standalone-api.js` intercepts `/api/...` calls and persists state via the native `FormStore` `@JavascriptInterface` (atomic `.tmp` + `fsync` + `.bak` JSON file in `context.filesDir`, with `localStorage` fallback for browser/Playwright E2E tests).
- **Backup & Restore**:
  - Export (JSON / Plan only / CSV sessions / CSV body stats) saves to Android Downloads via `MediaStore.Downloads` (API 29+) or `Environment.DIRECTORY_DOWNLOADS` (API 26-28).
  - Import via `<input type="file">` (`ACTION_OPEN_DOCUMENT`) cleanly imports both Form and existing ESP32 Buddy JSON backups.
- **UI & One UI polish**:
  - Theme G Dark Emerald with light status bar (`#F3F7F3`) and white navigation bar (`#FFFFFF`).
  - Option 1 Docked Clean bottom tab bar + Option 1 Modern Bottom Sheet dialogs.
  - Edge-to-edge `systemBars() | displayCutout() | ime()` inset handling so the keyboard never covers inputs on Android 14/15.
  - `FLAG_KEEP_SCREEN_ON` while open and smooth WebView back navigation.

## Building

### Prerequisites
- JDK 17 (`JAVA_HOME`)
- Android SDK Platform 35 & Build-Tools 35 (`ANDROID_HOME`)
- Node.js 18+ (for rebuilding `assets/index.html`)

### Debug build (no signing secrets required)
```bash
node android/web/build-standalone.mjs
cd android
./gradlew --no-daemon test assembleDebug
```

### Signed release build (`Form.apk`)
Release builds require signing credentials via environment variables (recommended) or a git-ignored `android/keystore.properties`:
- `BUDDY_KEYSTORE_PATH` (or `storeFile`)
- `BUDDY_KEYSTORE_PASSWORD` (or `storePassword`)
- `BUDDY_KEY_ALIAS` (or `keyAlias`)
- `BUDDY_KEY_PASSWORD` (or `keyPassword`)

```bash
node android/web/build-standalone.mjs
cd android
source /path/to/buddy-release.env
./gradlew --no-daemon test lintVitalRelease assembleRelease
```

Output APK: `android/app/build/outputs/apk/release/app-release.apk` (copy/rename to `Form.apk` for distribution). Never commit `.jks`, `.keystore`, `.apk`, `.aab`, or `keystore.properties` to git.
