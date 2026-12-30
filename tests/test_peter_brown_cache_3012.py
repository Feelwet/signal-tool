"""Isolert og atomisk Peter Brown-cache. Kun faste data, ingen nett."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from signaltool import peter_brown_page as PBP
from signaltool.config import ROOT

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

BUILD_PB = """
import sys
from datetime import datetime
from pathlib import Path
from signaltool import peter_brown_page as P

out, shared = Path(sys.argv[1]), Path(sys.argv[2])
P.CACHE = shared
now = datetime(2026, 12, 21, 12, 0, tzinfo=P.OSLO)

def no_network(*a, **k):
    raise AssertionError("nettverksforsøk")

P.fetch_market = no_network
P.SEC.load = lambda *a, **k: {}
P.VERDEN_LOG = shared.parent / "finnes-ikke.json"
P.SEC.FORWARD_PATH = shared.parent / "finnes-ikke.json"
out.write_text(P.html_page({"generated": "2026-12-21 12:00"}, market=P.refresh_market(now=now), now=now), encoding="utf-8")
out.with_suffix(".fallback.html").write_text(P.html_page({"generated": "2026-12-21 12:00"}, now=now), encoding="utf-8")
"""


def _doc(value: float, fetched: datetime = NOW - timedelta(days=1)) -> dict:
    pts = [[(datetime(2026, 11, 27) + timedelta(days=i)).strftime("%Y-%m-%d"), value - 1 if i < 22 else value]
           for i in range(23)]
    return {"fetched": fetched.isoformat(), "yahoo": {}, "nb": {"EURNOK": pts, "USDNOK": pts}}


def _save(path: Path, doc: dict) -> Path:
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("PETER_BROWN_CACHE", raising=False)
    monkeypatch.delenv("PETER_BROWN_FETCH", raising=False)


def _forbid_fetch(*a, **k):
    raise AssertionError("fetch_market skal ikke kalles")


def test_isolated_builds_are_byte_identical_when_shared_cache_changes(tmp_path):
    shared = _save(tmp_path / "shared.json", _doc(20.0))
    isolated = _save(tmp_path / "isolated.json", _doc(10.0))
    isolated_before = isolated.read_bytes()
    env = {**os.environ, "PETER_BROWN_FETCH": "0", "PETER_BROWN_CACHE": str(isolated),
           "TZ": "Europe/Oslo", "PYTHONHASHSEED": "0"}

    def build(name: str, e: dict = env) -> tuple[bytes, bytes]:
        out_dir = tmp_path / name
        out_dir.mkdir()
        out = out_dir / "peter-brown.html"
        shared_before = shared.read_bytes()
        shared_mtime = shared.stat().st_mtime_ns
        r = subprocess.run([sys.executable, "-c", BUILD_PB, str(out), str(shared)],
                           cwd=ROOT, env=e, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-2000:]
        assert shared.read_bytes() == shared_before
        assert shared.stat().st_mtime_ns == shared_mtime
        return out.read_bytes(), out.with_suffix(".fallback.html").read_bytes()

    first = build("first")
    _save(shared, _doc(30.0, NOW))
    second = build("second")

    assert first == second
    assert first[0] == first[1]
    assert b"10,0000" in first[0]
    assert isolated.read_bytes() == isolated_before

    # Kontroll: uten isolering gir den endrede fellesfilen en annen side.
    control_env = {k: v for k, v in env.items() if k != "PETER_BROWN_CACHE"}
    control = build("control", control_env)
    assert control[0] != first[0]
    assert b"30,0000" in control[0]

    assert sorted(p.name for p in tmp_path.iterdir()) == ["control", "first", "isolated.json", "second", "shared.json"]


def test_fetch_disabled_does_not_write_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PETER_BROWN_FETCH", "0")
    monkeypatch.setattr(PBP, "fetch_market", _forbid_fetch)
    cache = _save(tmp_path / "cache.json", _doc(10.0))
    monkeypatch.setenv("PETER_BROWN_CACHE", str(cache))
    before = cache.read_bytes()
    os.utime(cache, ns=(1_000_000_000_000_000_000, 1_000_000_000_000_000_000))
    mtime = cache.stat().st_mtime_ns

    assert PBP.refresh_market(now=NOW) == _doc(10.0)
    assert PBP.refresh_market(cache, now=NOW) == _doc(10.0)
    assert cache.read_bytes() == before
    assert cache.stat().st_mtime_ns == mtime

    missing = tmp_path / "missing.json"
    monkeypatch.setenv("PETER_BROWN_CACHE", str(missing))
    assert PBP.refresh_market(now=NOW) == {}
    assert not missing.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cache.json"]


def test_cache_path_priority(tmp_path, monkeypatch):
    explicit = _save(tmp_path / "explicit.json", _doc(10.0))
    from_env = _save(tmp_path / "env.json", _doc(20.0))
    default = _save(tmp_path / "default.json", _doc(30.0))
    monkeypatch.setattr(PBP, "CACHE", default)

    fetched = _doc(40.0, NOW)
    monkeypatch.setattr(PBP, "fetch_market", lambda now=None: fetched)

    def snapshot():
        return {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    monkeypatch.setenv("PETER_BROWN_CACHE", str(from_env))
    assert PBP.load_market(explicit) == _doc(10.0)
    assert PBP.load_market() == _doc(20.0)

    monkeypatch.setenv("PETER_BROWN_FETCH", "0")
    assert PBP.refresh_market(now=NOW) == _doc(20.0)
    assert PBP.refresh_market(explicit, now=NOW) == _doc(10.0)
    monkeypatch.delenv("PETER_BROWN_FETCH")

    # Eksplisitt sti går foran miljøvariabelen.
    before = snapshot()
    assert PBP.refresh_market(explicit, now=NOW) == fetched
    after = snapshot()
    assert _load(explicit) == fetched
    assert after["env.json"] == before["env.json"]
    assert after["default.json"] == before["default.json"]

    # Miljøvariabelen går foran standardfilen.
    before = snapshot()
    assert PBP.refresh_market(now=NOW) == fetched
    after = snapshot()
    assert _load(from_env) == fetched
    assert after["explicit.json"] == before["explicit.json"]
    assert after["default.json"] == before["default.json"]

    # Uten noen av dem brukes standardfilen.
    monkeypatch.delenv("PETER_BROWN_CACHE")
    assert PBP.load_market() == _doc(30.0)
    before = snapshot()
    assert PBP.refresh_market(now=NOW) == fetched
    after = snapshot()
    assert _load(default) == fetched
    assert after["explicit.json"] == before["explicit.json"]
    assert after["env.json"] == before["env.json"]

    # Tom miljøvariabel behandles som ikke satt.
    monkeypatch.setenv("PETER_BROWN_CACHE", "")
    assert PBP.load_market() == fetched
    assert sorted(p.name for p in tmp_path.iterdir()) == ["default.json", "env.json", "explicit.json"]


def test_cache_write_is_atomic_and_leaves_no_temp_files(tmp_path, monkeypatch):
    cache = _save(tmp_path / "cache.json", _doc(10.0))
    os.chmod(cache, 0o644)
    before = cache.read_bytes()
    monkeypatch.setenv("PETER_BROWN_CACHE", str(cache))
    fetched = _doc(40.0, NOW)
    monkeypatch.setattr(PBP, "fetch_market", lambda now=None: fetched)
    real_replace = os.replace
    calls = []

    def spy(src, dst):
        src, dst = Path(src), Path(dst)
        assert src.parent == dst.parent == tmp_path
        assert src != dst
        assert dst.read_bytes() == before
        assert json.loads(src.read_text(encoding="utf-8")) == fetched
        calls.append(dst)
        real_replace(src, dst)

    monkeypatch.setattr(PBP.os, "replace", spy)
    assert PBP.refresh_market(now=NOW) == fetched
    assert calls == [cache]
    assert cache.read_text() == json.dumps(fetched, separators=(",", ":"), ensure_ascii=False)
    assert stat.S_IMODE(cache.stat().st_mode) == 0o644
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cache.json"]


def test_failed_cache_replace_keeps_old_cache_and_removes_temp_file(tmp_path, monkeypatch):
    cache = _save(tmp_path / "cache.json", _doc(10.0))
    before = cache.read_bytes()
    monkeypatch.setattr(PBP, "fetch_market", lambda now=None: _doc(40.0, NOW))

    def fail(src, dst):
        raise OSError("simulert skrivefeil")

    monkeypatch.setattr(PBP.os, "replace", fail)
    with pytest.raises(OSError, match="simulert skrivefeil"):
        PBP.refresh_market(cache, now=NOW)
    assert cache.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cache.json"]
