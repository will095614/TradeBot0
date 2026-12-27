"""Every test gets a data folder of its own and no network."""
import logging
import os
import tempfile

import pytest

from src import paths

# main.py writes its log as soon as it is imported, before any test has begun.
_before = tempfile.TemporaryDirectory(prefix="tradebot0-tests-", ignore_cleanup_errors=True)
os.environ.update({paths.DATA_DIR_ENV: _before.name, paths.OFFLINE_ENV: "1"})


def pytest_unconfigure() -> None:
    logging.shutdown()
    _before.cleanup()


@pytest.fixture(autouse=True)
def nothing_real(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "app"))
