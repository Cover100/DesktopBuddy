"""Chrome hygiene for every test (box disk rule): each test gets its own empty profile root; after the test, no profile
directory and no Chrome process using it may be left behind. Chrome launchers (tests/chrome_helper.cjs for the node scripts,
tests/chrome_util.py for python) put every Chrome's --user-data-dir under that root and remove it in finally."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest

import chrome_util


@pytest.fixture(autouse=True)
def chrome_profile_root(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path_factory.mktemp("chrome-profiles")
    monkeypatch.setenv("BUDDY_CHROME_PROFILE_ROOT", str(root))
    monkeypatch.setenv("BUDDY_CHROME_HELPER", str(chrome_util.HELPER_CJS))
    yield root
    # give Chrome's helpers a moment to exit after the group kill, then check
    for _ in range(40):
        if not chrome_util.chrome_procs_using(str(root)):
            break
        time.sleep(0.05)
    left = sorted(p.name for p in Path(root).iterdir())
    procs = chrome_util.chrome_procs_using(str(root))
    shutil.rmtree(root, ignore_errors=True)   # only the directory this fixture created
    assert not left, f"test left Chrome profile directories behind: {left}"
    assert not procs, f"test left Chrome processes running: {procs}"
