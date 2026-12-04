# TradeBot0 for Android — Pinned Build Toolchain

| Component | Pinned Version | Notes |
|---|---|---|
| JDK | Eclipse Temurin 17 (x64) | Installed at `C:\Users\will0\AndroidToolchain\jdk-17` |
| Gradle | 8.11.1 | Wrapper generated under `android/gradle/wrapper` |
| Android Gradle Plugin | 8.9.1 | Default 16KB ZIP alignment (`>= 8.5.1`) |
| Kotlin Gradle Plugin | 2.1.20 | Target JVM 17 |
| Chaquopy | 17.2.0 | Top-level `chaquopy {}` Kotlin DSL, 16KB support |
| Embedded & Build Python | 3.13.x | Required by Chaquopy 17+ for full 16KB compatibility |
| Android SDK | `compileSdk 35`, `targetSdk 35`, `minSdk 26` | Edge-to-edge enabled on API 35+ |
| Build Tools | `35.0.0` | `zipalign -c -P 16 4` & `apksigner` |
| Target Release ABI | `arm64-v8a` | 64-bit ARM single-arch APK |

## Versioning Rule (`src/version.py` -> Gradle)
- `APP_VERSION = "V<major>.<minor>.<patch>"` (e.g. `V1.0.0`)
- `versionName = "<major>.<minor>.<patch>"` (`"1.0.0"`)
- `versionCode = major * 10000 + minor * 100 + patch` (`10000`)
