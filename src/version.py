"""TradeBot0 for Android version — single source of truth.

The Android application version lives here and nowhere else. Gradle reads
``APP_VERSION`` from this file at configuration time and maps it to
``versionName`` (e.g. ``"1.0.0"``) and ``versionCode``
(``major * 10000 + minor * 100 + patch``, e.g. ``10000``).

Version scheme: ``VX.Y.Z`` (e.g. "V1.0.0").
X = major changes (release milestones / breaking changes),
Y = feature groups, Z = fix / optimization batches.
The comparison helper in ``src.update_checker`` accepts an optional
``v``/``V`` prefix and plain ``X.Y.Z``.

Current release: V2.1.0 (Centered Liquid Glass strategy detail popup window, bundled Inter and JetBrains Mono typography with locked Android fontScale and WebView textZoom, fixed 360px layout matching design preview).
"""

APP_NAME = "TradeBot0"
APP_VERSION = "V2.1.0"
UPSTREAM_WINDOWS_BASE = "V3.2.0"
