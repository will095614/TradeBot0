from __future__ import annotations

import hashlib
from unittest.mock import MagicMock, patch

from src.update_checker import (
    DEFAULT_ANDROID_MANIFEST_URL,
    check_for_updates,
    get_manifest_url,
    verify_file_sha256,
)


def test_manifest_url_priority(monkeypatch):
    monkeypatch.delenv("TRADEBOT0_UPDATE_URL", raising=False)
    assert DEFAULT_ANDROID_MANIFEST_URL.startswith("https://")
    assert get_manifest_url(default_url=DEFAULT_ANDROID_MANIFEST_URL) == DEFAULT_ANDROID_MANIFEST_URL

    monkeypatch.setenv("TRADEBOT0_UPDATE_URL", "https://custom.example/manifest.json")
    assert get_manifest_url(default_url=DEFAULT_ANDROID_MANIFEST_URL) == "https://custom.example/manifest.json"
    assert get_manifest_url(explicit_url="https://explicit.example/m.json", default_url=DEFAULT_ANDROID_MANIFEST_URL) == "https://explicit.example/m.json"


def test_sha256_parsing_and_verification(tmp_path):
    valid_sha = "A" * 64
    resp = MagicMock()
    resp.url = "https://github.com/will095614/TradeBot0/releases/latest/download/android-manifest.json"
    resp.history = []
    resp.json.return_value = {
        "version": "V1.1.0",
        "download_url": "https://github.com/will095614/TradeBot0/releases/download/V1.1.0/TradeBot0.apk",
        "sha256": valid_sha,
        "notes": "Bug fixes",
    }

    with patch("src.update_checker.requests.get", return_value=resp):
        res = check_for_updates(manifest_url=DEFAULT_ANDROID_MANIFEST_URL, current_version="V1.0.0")
    assert res["status"] == "update_available"
    assert res["sha256"] == valid_sha.lower()

    # Invalid sha256 is rejected to None
    resp.json.return_value["sha256"] = "not-a-sha"
    with patch("src.update_checker.requests.get", return_value=resp):
        res2 = check_for_updates(manifest_url=DEFAULT_ANDROID_MANIFEST_URL, current_version="V1.0.0")
    assert res2["sha256"] is None

    # HTTPS -> HTTP downgrade redirect rejected
    hop = MagicMock()
    hop.url = "http://insecure.example/manifest.json"
    resp.history = [hop]
    with patch("src.update_checker.requests.get", return_value=resp):
        res3 = check_for_updates(manifest_url=DEFAULT_ANDROID_MANIFEST_URL, current_version="V1.0.0")
    assert res3["status"] == "check_failed"

    # File SHA-256 streaming helper
    apk = tmp_path / "test.apk"
    payload = b"TradeBot0 APK binary test payload" * 5000
    apk.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()
    assert verify_file_sha256(apk, expected) is True
    assert verify_file_sha256(apk, "0" * 64) is False
