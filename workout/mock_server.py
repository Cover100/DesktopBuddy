#!/usr/bin/env python3
"""Host Python mock API server matching DesktopBuddy architecture.md (§4, §8, §10, §12).

Used for local web UI iteration and pytest API/storage tests without ESP32 hardware.
Storage layout under <data_dir>:
  plan.json              whole-file atomic (.tmp -> .bak -> rename), CRC32 ETag, <= 64 KB
  meta.json              whole-file atomic (.tmp -> .bak -> rename), CRC32 ETag, <= 8 KB
  log/YYYY-MM.ndjson     append-only NDJSON (<= 8 KB/line, no embedded newline); PUT <= 256 KB
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

MAX_PLAN_BYTES = 64 * 1024
MAX_META_BYTES = 8 * 1024
MAX_LOG_LINE_BYTES = 8 * 1024
MAX_LOG_PUT_BYTES = 256 * 1024
MAX_BODY_BYTES = 256 * 1024
PROF_ID_RE = re.compile(r"^p[1-9][0-9]{0,5}$")
PROF_MAX = 8
MONTH_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")

DEFAULT_PLAN: dict[str, Any] = {
    "schema": 1,
    "version": "2026-12-14-w1",
    "effective_from": "2026-12-14",
    "rest_defaults": {"60": 60, "90": 90},
    "days": {},
    "blocks": {
        "warmup": ["wu_arm_circles_passthru", "wu_wgs", "wu_leg_swings"],
        "cooldown": ["cd_deadhang", "cd_hip_flexor", "cd_hamstring", "cd_figure4", "cd_calf"],
    },
}

DEFAULT_META: dict[str, Any] = {
    "schema_version": 1,
    "device_name": "Desktop Buddy",
    "units": "kg",
    "rest_default_s": 60,
}


def crc32_etag(data: bytes) -> str:
    return f'"{zlib.crc32(data) & 0xFFFFFFFF:08x}"'


def normalize_etag(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if s.startswith("W/"):
        s = s[2:].strip()
    if not (s.startswith('"') and s.endswith('"')):
        s = f'"{s}"'
    return s


# ---- History delete + seed cleanup (mirror of buddy_compact_core.h cmpDropKey / cmpIsSeedLine) ----
SEED_SESSION_ID = "20261213-baseline"
DELETE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _top_fields(raw: bytes) -> dict[str, Any] | None:
    """Top-level object of one NDJSON line, or None when it is not one valid object (never matched)."""
    if not raw or len(raw) > CMP_MAX_LINE_BYTES:
        return None
    try:
        o = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    return o if isinstance(o, dict) else None


def is_seed_line(raw: bytes) -> bool:
    """Old 13 Dec seed: explicit markers only (top-level src == "baseline", or the seed session id), never by date."""
    o = _top_fields(raw)
    if o is None:
        return False
    if o.get("src") == "baseline":
        return True
    return o.get("t") == "session" and o.get("id") == SEED_SESSION_ID


def workout_matcher(rid: str, primary: list[int]):
    """Session lines with this id plus the cardio attached to the workout (cardio id == session id), as cmpDropWorkout."""
    def drop(raw: bytes) -> bool:
        o = _top_fields(raw)
        if o is None or o.get("id") != rid:
            return False
        if o.get("t") == "session":
            primary[0] += 1
            return True
        return o.get("t") == "cardio"
    return drop


def key_matcher(t: str, rid: str):
    def drop(raw: bytes) -> bool:
        o = _top_fields(raw)
        return o is not None and o.get("t") == t and o.get("id") == rid
    return drop


def filter_ndjson(data: bytes, drop) -> tuple[int, bytes]:
    """Drop whole lines; every kept line is copied byte-for-byte (a missing final newline is added).
    Raises ValueError on a line over 8 KB (the firmware leaves such a file untouched)."""
    parts = data.split(b"\n")
    if parts and parts[-1] == b"":
        parts.pop()
    out, dropped = [], 0
    for ln in parts:
        if len(ln) > CMP_MAX_LINE_BYTES:
            raise ValueError("line too long")
        if ln and drop(ln):
            dropped += 1
        else:
            out.append(ln + b"\n")
    return dropped, b"".join(out)


CMP_MAX_LINE_BYTES = 8192


class BuddyStore:
    """Atomic file store mirroring LittleFS layout and boot recovery in architecture.md §4."""

    def __init__(self, root: Path, seed_defaults: bool = True) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._tls = threading.local()          # profiles: the profile selected for the current request thread
        self.profiles: list[dict[str, Any]] = []
        self.next_id = 1
        self.cmp_done: dict[str, int] = {}     # Slice 6: NVS cmp_YYYYMM mirror
        self.cmp_skipped: dict[str, int] = {}  # Slice 6: NVS skp_YYYYMM mirror (escaped t/id skip)
        legacy_log = self.root / "log"
        self._recover_dirs([self.root, legacy_log])
        self.migrate_profiles()                  # boot: as profBoot()
        self.recover_at_boot()
        with self._lock:   # as profBoot(): recover every profile dir first, then give each listed profile a plan
            for p in self.profiles:
                pp = self.root / "p" / p["id"] / "plan.json"
                if not pp.exists():
                    pp.write_bytes(b"{}")
        self.seed_cleanup = self.drop_seed_lines()   # boot: as storeInit() -> storeDropSeedLines()
        if seed_defaults:
            # The mock seeds a default plan for p1 (tests rely on it); the firmware writes "{}" instead.
            p1plan = self.root / "p" / "p1" / "plan.json"
            if "p1" in self.profile_ids() and (not p1plan.exists() or p1plan.read_bytes().strip() == b"{}"):
                self.write_whole(p1plan, json.dumps(DEFAULT_PLAN, separators=(",", ":")).encode("utf-8"))
            if not self.meta_path.exists():
                self.write_whole(self.meta_path, json.dumps(DEFAULT_META, separators=(",", ":")).encode("utf-8"))

    # ---- profiles ----
    @property
    def cur(self) -> str:
        return getattr(self._tls, "pid", None) or "p1"

    @cur.setter
    def cur(self, pid: str) -> None:
        self._tls.pid = pid

    @property
    def pdir(self) -> Path:
        return self.root / "p" / self.cur

    @property
    def log_dir(self) -> Path:
        return self.pdir / "log"

    def profile_ids(self) -> list[str]:
        return [p["id"] for p in self.profiles]

    def _profiles_path(self) -> Path:
        return self.root / "profiles.json"

    def _save_profiles(self) -> None:
        doc = {"v": 1, "next": self.next_id, "profiles": self.profiles}
        self.write_whole(self._profiles_path(), json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

    def _load_profiles(self) -> bool:
        try:
            doc = json.loads(self._profiles_path().read_text(encoding="utf-8"))
            ps = [p for p in doc["profiles"] if PROF_ID_RE.match(str(p.get("id", "")))]
        except Exception:
            return False
        if not isinstance(doc["profiles"], list):
            return False
        self.profiles = ps
        self.next_id = max([int(doc.get("next", 1))] + [int(p["id"][1:]) + 1 for p in ps])
        # An empty list is valid (every profile was deleted, B1): stay migrated, recreate nothing.
        # A list with entries but none readable is treated as corrupt, as before.
        if not ps and doc["profiles"]:
            return False
        if not ps and "next" not in doc:
            pd = self.root / "p"
            for d in pd.iterdir() if pd.is_dir() else []:
                if PROF_ID_RE.match(d.name):
                    self.next_id = max(self.next_id, int(d.name[1:]) + 1)
        return True

    def migrate_profiles(self) -> None:
        """One-time move of the pre-profiles layout into p1 "Cody" (mirror of profMigrate): idempotent,
        profiles.json written last."""
        with self._lock:
            if self._profiles_path().exists() and self._load_profiles():
                pass
            else:
                p1 = self.root / "p" / "p1"
                (p1 / "log").mkdir(parents=True, exist_ok=True)
                legacy_plan = self.root / "plan.json"
                if legacy_plan.exists():
                    if (p1 / "plan.json").exists():
                        legacy_plan.unlink()
                    else:
                        os.replace(legacy_plan, p1 / "plan.json")
                legacy_log = self.root / "log"
                if legacy_log.is_dir():
                    for f in sorted(legacy_log.iterdir()):
                        dst = p1 / "log" / f.name
                        if dst.exists():
                            f.unlink()
                        else:
                            os.replace(f, dst)
                    legacy_log.rmdir()
                # (no "{}" plan here: it is created after boot recovery, see __init__)
                nxt = 2
                pd = self.root / "p"
                for d in pd.iterdir():
                    if PROF_ID_RE.match(d.name):
                        nxt = max(nxt, int(d.name[1:]) + 1)
                self.profiles = [{"id": "p1", "name": "Cody", "color": 0, "origin": True}]
                self.next_id = nxt
                self._save_profiles()
            for p in self.profiles:
                d = self.root / "p" / p["id"]
                (d / "log").mkdir(parents=True, exist_ok=True)
                # Plan is created after boot recovery (below), so a missing plan can still be restored from .bak.

    def profile_stats(self, pid: str) -> tuple[int, str | None]:
        last_by_id: dict[str, bool] = {}
        last = None
        d = self.root / "p" / pid / "log"
        for f in sorted(d.glob("*.ndjson")) if d.is_dir() else []:
            for raw in f.read_bytes().split(b"\n"):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    o = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(o, dict) or o.get("t") != "session":
                    continue
                dele = o.get("deleted") is True
                last_by_id[str(o.get("id"))] = dele
                if not dele and isinstance(o.get("date"), str) and (last is None or o["date"] > last):
                    last = o["date"]
        return sum(1 for v in last_by_id.values() if not v), last

    def profiles_json(self) -> dict[str, Any]:
        out = []
        with self._lock:
            for p in self.profiles:
                n, last = self.profile_stats(p["id"])
                e = {"id": p["id"], "name": p["name"], "color": p.get("color", 0), "origin": bool(p.get("origin")), "workouts": n}
                if last:
                    e["last"] = last
                out.append(e)
        return {"v": 1, "max": PROF_MAX, "profiles": out}

    def profile_create(self, name: str, color: int | None) -> str | None:
        with self._lock:
            if len(self.profiles) >= PROF_MAX:
                return None
            pid = f"p{self.next_id}"
            d = self.root / "p" / pid
            (d / "log").mkdir(parents=True, exist_ok=True)
            (d / "plan.json").write_bytes(b"{}")
            c = color if color is not None else len(self.profiles) % 5
            self.profiles.append({"id": pid, "name": name, "color": c})
            self.next_id += 1
            self._save_profiles()
            return pid

    def profile_delete(self, pid: str) -> None:
        with self._lock:
            self.profiles = [p for p in self.profiles if p["id"] != pid]
            self._save_profiles()
            shutil.rmtree(self.root / "p" / pid, ignore_errors=True)

    @property
    def plan_path(self) -> Path:
        return self.pdir / "plan.json"

    @property
    def meta_path(self) -> Path:
        return self.root / "meta.json"

    def month_path(self, month: str) -> Path:
        if not MONTH_RE.match(month):
            raise ValueError("invalid month format (expected YYYY-MM)")
        return self.log_dir / f"{month}.ndjson"

    def recover_at_boot(self) -> None:
        dirs = [self.root]
        for p in self.profiles:
            dirs += [self.root / "p" / p["id"], self.root / "p" / p["id"] / "log"]
        self._recover_dirs(dirs)

    def _recover_dirs(self, dirs: list[Path]) -> None:
        """Delete stray *.tmp files; restore .bak if its target is missing, else drop the .bak (as recoverDir)."""
        with self._lock:
            for directory in dirs:
                if not directory.exists():
                    continue
                for p in list(directory.iterdir()):
                    if p.is_file() and p.name.endswith(".tmp"):
                        p.unlink(missing_ok=True)
                for p in list(directory.iterdir()):
                    if p.is_file() and p.name.endswith(".bak"):
                        target = p.with_name(p.name[:-4])
                        if not target.exists():
                            os.replace(p, target)
                        else:  # mirrors firmware recoverDir(): the commit finished, drop the stale .bak
                            p.unlink(missing_ok=True)

    def read_file(self, path: Path) -> tuple[bytes, str] | None:
        with self._lock:
            if not path.exists():
                return None
            data = path.read_bytes()
            return data, crc32_etag(data)

    def write_whole(self, path: Path, data: bytes, if_match: str | None = None) -> str:
        """Atomic write: stream to .tmp -> verify size -> rename(orig, .bak) -> rename(.tmp, orig)."""
        with self._lock:
            if if_match is not None and if_match.strip() != "*":
                cur = self.read_file(path)
                cur_etag = cur[1] if cur else None
                if cur_etag != normalize_etag(if_match):
                    raise PermissionError("etag_mismatch")
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            bak = path.with_name(path.name + ".bak")
            tmp.write_bytes(data)
            if tmp.stat().st_size != len(data):
                tmp.unlink(missing_ok=True)
                raise IOError("short write")
            if path.exists():
                os.replace(path, bak)
            os.replace(tmp, path)
            return crc32_etag(data)

    def append_log_line(self, month: str, line_bytes: bytes) -> tuple[int, str]:
        """Append one NDJSON line (<= 8 KB, no embedded newline)."""
        if len(line_bytes) == 0:
            raise ValueError("empty body")
        if len(line_bytes) > MAX_LOG_LINE_BYTES:
            raise OverflowError("line too large")
        if b"\n" in line_bytes or b"\r" in line_bytes:
            raise ValueError("newline not allowed in log line")
        path = self.month_path(month)
        with self._lock:
            need_nl = path.exists() and path.stat().st_size > 0
            if need_nl:
                with open(path, "rb") as r:
                    r.seek(-1, os.SEEK_END)
                    need_nl = r.read(1) != b"\n"
            with open(path, "ab") as f:  # M1: never glue onto a last line that lacks "\n"
                f.write((b"\n" if need_nl else b"") + line_bytes + b"\n")
            data = path.read_bytes()
            return len(data), crc32_etag(data)

    def filter_month(self, month: str, drop) -> int:
        """Atomic, locked line-filter rewrite of one month (storeFilterMonth). 0 = untouched."""
        with self._lock:
            path = self.month_path(month)
            if not path.exists():
                return 0
            dropped, out = filter_ndjson(path.read_bytes(), drop)
            if dropped:
                self.write_whole(path, out)
            return dropped

    def filter_all_months(self, drop, write: bool = True) -> tuple[int, int]:
        """(lines removed, months touched) over every month file, under the store lock (storeFilterAllMonths).
        write=False: count only."""
        with self._lock:
            removed = touched = 0
            for item in self.list_months():
                if write:
                    n = self.filter_month(item["m"], drop)
                else:
                    p = self.month_path(item["m"])
                    n = filter_ndjson(p.read_bytes(), drop)[0] if p.exists() else 0
                if n:
                    removed += n
                    touched += 1
            return removed, touched

    def delete_record(self, t: str, rid: str) -> tuple[int, int, int]:
        """(lines removed, months touched, attached cardio lines removed)."""
        if t != "session":
            removed, months = self.filter_all_months(key_matcher(t, rid))
            return removed, months, 0
        # session + attached cardio in one locked operation (storeDeleteWorkout): pass 1 counts the
        # session's own lines; if there are none nothing is written (404), so cardio never goes alone.
        with self._lock:
            primary = [0]
            self.filter_all_months(workout_matcher(rid, primary), write=False)
            if primary[0] == 0:
                return 0, 0, 0
            primary = [0]
            removed, months = self.filter_all_months(workout_matcher(rid, primary))
            return removed, months, removed - primary[0]

    def drop_seed_lines(self) -> tuple[int, int]:
        return self.filter_all_months(is_seed_line)

    def compaction_eligible(self, month: str) -> bool:
        """Marker bookkeeping like the firmware task: a month whose size equals its done marker, or equals
        the size recorded when it was skipped for an escaped t/id, is not re-scanned."""
        with self._lock:
            p = self.month_path(month)
            size = p.stat().st_size if p.exists() else 0
            return size not in (self.cmp_done.get(month), self.cmp_skipped.get(month))

    def compact_month(self, month: str) -> tuple[str, dict[str, Any]]:
        """Slice 6 mock of the firmware compaction task: same rules, atomic .tmp -> .bak -> rename commit,
        rejected lines quarantined to YYYY-MM.rej (<= 4 KB)."""
        with self._lock:
            path = self.month_path(month)
            if not path.exists():
                return "noop", {}
            size = path.stat().st_size
            if not hasattr(self, "cmp_done"):
                self.cmp_done, self.cmp_skipped = {}, {}
            res, out, stats = compact_ndjson(path.read_bytes())
            if stats.get("skipped_escaped"):
                self.cmp_skipped[month] = size   # "skipped" at this size, never "done"
            elif res in ("noop", "skip"):
                self.cmp_done[month] = size
            if res == "rewrite":
                self.write_whole(path, out)
                self.cmp_done[month] = len(out)
                if stats["rejected"]:
                    # N3/N7: append to the quarantine, whole lines only, <= 4 KB in total (as the firmware)
                    rp = path.with_name(month + ".rej")
                    have = rp.stat().st_size if rp.exists() else 0
                    add = b""
                    for r in stats["rejected"]:
                        if have + len(add) + len(r) + 1 > 4096:
                            break
                        add += r + b"\n"
                    if add:
                        with open(rp, "ab") as f:
                            f.write(add)
            return res, stats

    def list_months(self) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for p in sorted(self.log_dir.glob("*.ndjson")):
                m = p.stem
                if not MONTH_RE.match(m):
                    continue
                # Same contract as firmware storeListMonthsJson(): {m, bytes} only, no etag (Slice 6)
                out.append({"m": m, "bytes": p.stat().st_size})
            return out

    def usage_bytes(self) -> int:
        total = 0
        for p in self.root.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
        return total


# ---- Slice 6: monthly NDJSON compaction (reference for xiao/buddy_workout/buddy_compact_core.h) ----
CMP_MAX_LINE = 8192
CMP_MAX_LINES = 4096
CMP_MAX_FILE = 512 * 1024
CMP_MAX_DEPTH = 16


def _cmp_depth_and_escaped_keys(text: str) -> tuple[int, bool]:
    """Max nesting depth (the top-level object is depth 1, as in the C scanner) and whether any depth-1
    key, or a depth-1 "t"/"id" value, was written with an escape. Strings and escapes are tracked so
    user text (notes) never counts."""
    depth = maxd = 0
    esc_key = False
    i, n = 0, len(text)
    ks = ke = -1
    key_escaped = False
    while i < n:
        c = text[i]
        if c == '"':
            j, escaped = i + 1, False
            while j < n and text[j] != '"':
                if text[j] == "\\":
                    escaped = True
                    j += 1
                j += 1
            k = j + 1
            while k < n and text[k] in " \t\r\n":
                k += 1
            if escaped and depth == 1:
                if k < n and text[k] == ":":
                    esc_key = True  # escaped depth-1 key
                elif text[i - 1:i] == ":":
                    key = text[ks:ke] if ks >= 0 else ""
                    if key in ("t", "id") and not key_escaped:
                        esc_key = True  # escaped t/id value (e.g. \u0062)
            if k < n and text[k] == ":":
                ks, ke, key_escaped = i + 1, j, escaped
            i = j + 1
            continue
        if c in "{[":
            depth += 1
            maxd = max(maxd, depth)
        elif c in "}]":
            depth -= 1
        i += 1
    return maxd, esc_key


CMP_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _cmp_reject_const(_name: str) -> Any:
    raise ValueError("NaN/Infinity are not JSON")


def compact_ndjson(data: bytes) -> tuple[str, bytes, dict[str, Any]]:
    """Compact one closed month: keep the last line per t:id (tombstones too), order by (date, original
    position) with date-less lines first, quarantine lines the SPA could not parse (torn, junk, > 8 KB,
    no string t/id). Returns ("noop"|"rewrite"|"skip", new_bytes, stats). Mirrors the firmware core."""
    stats: dict[str, Any] = {"lines": 0, "blanks": 0, "survivors": 0, "rejects": 0, "out": 0, "skip": 0, "rejected": [],
                             "cr": 0, "no_nl": 0, "skipped_escaped": False}
    if len(data) > CMP_MAX_FILE:
        stats["skip"] = 1
        return "skip", data, stats
    parts = data.split(b"\n")
    tail = parts.pop()  # bytes after the last newline: a restored/valid record (M1) or a torn append
    entries: list[tuple[str, int, int, bytes]] = []
    candidates = [(ln, False) for ln in parts]
    if tail:
        # Hale PR #6 M1: keep a final line without "\n" when it parses as a record; otherwise it is torn.
        tail_ok = False
        if len(tail) <= CMP_MAX_LINE:
            try:
                t_obj = json.loads(tail.decode("utf-8", errors="replace"), parse_constant=_cmp_reject_const)
                tail_ok = isinstance(t_obj, dict)
            except ValueError:
                tail_ok = False
        candidates.append((tail, not tail_ok))
        if tail_ok:
            stats["no_nl"] = 1
    for pos, (ln, torn) in enumerate(candidates):
        if not torn:
            trimmed = ln.rstrip(b"\r")  # CRLF: trailing \r trimmed, written back with LF
            if trimmed != ln:
                stats["cr"] += 1
            ln = trimmed
        if not torn and not ln:
            stats["blanks"] += 1
            continue
        stats["lines"] += 1
        obj: Any = None
        if not torn and len(ln) <= CMP_MAX_LINE:
            try:
                obj = json.loads(ln.decode("utf-8", errors="replace"), parse_constant=_cmp_reject_const)
            except ValueError:
                obj = None
        depth, esc_key = _cmp_depth_and_escaped_keys(ln.decode("utf-8", errors="replace")) if isinstance(obj, dict) else (0, False)
        if (not isinstance(obj, dict) or not isinstance(obj.get("t"), str) or not isinstance(obj.get("id"), str)
                or depth > CMP_MAX_DEPTH):  # deeper than 16 => rejected (Sage)
            stats["rejects"] += 1
            stats["rejected"].append(ln)
            continue
        if esc_key or any(ch in v for v in (obj["t"], obj["id"]) for ch in '"\\') or any(ord(ch) < 0x20 for ch in obj["t"] + obj["id"]):
            # escaped t/id value or escaped depth-1 key: the firmware never guesses, the month is skipped
            # untouched and recorded as "skipped" at this size (retried only if the size changes)
            stats["skip"] = 2
            stats["skipped_escaped"] = True
            return "skip", data, stats
        if len(entries) >= CMP_MAX_LINES:
            stats["skip"] = 1
            return "skip", data, stats
        d = obj.get("date")
        date = int(d.replace("-", "")) if isinstance(d, str) and CMP_DATE_RE.match(d) else 0
        entries.append((obj["t"] + ":" + obj["id"], date, pos, ln))
    last: dict[str, tuple[str, int, int, bytes]] = {}
    for e in entries:
        last[e[0]] = e
    surv = sorted(last.values(), key=lambda e: (e[1], e[2]))
    out = b"".join(e[3] + b"\n" for e in surv)
    stats["survivors"] = len(surv)
    stats["out"] = len(out)
    in_order = all(surv[i][2] > surv[i - 1][2] for i in range(1, len(surv)))
    if len(surv) == stats["lines"] and in_order and not stats["rejects"] and not stats["blanks"] and not stats["cr"] and not stats["no_nl"]:
        return "noop", data, stats
    if stats["cr"] or stats["no_nl"]:
        return "rewrite", out, stats
    saved = max(0, len(data) - len(out))
    if not stats["rejects"] and saved < 512 and saved * 20 < len(data):
        return "noop", data, stats
    return "rewrite", out, stats


def parse_ndjson_latest(ndjson_text: str) -> list[dict[str, Any]]:
    """Replay NDJSON lines ignoring malformed lines; later line with same id wins; tombstones omitted."""
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for raw in ndjson_text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        rid = str(obj.get("id") or "")
        if not rid:
            continue
        if rid not in by_id:
            order.append(rid)
        by_id[rid] = obj
    return [by_id[k] for k in order if not by_id[k].get("deleted")]


def build_backup_bundle(store: BuddyStore, exported_at: str | None = None) -> dict[str, Any]:
    plan_res = store.read_file(store.plan_path)
    meta_res = store.read_file(store.meta_path)
    logs: dict[str, str] = {}
    for item in store.list_months():
        m = item["m"]
        res = store.read_file(store.month_path(m))
        if res:
            logs[m] = res[0].decode("utf-8", errors="replace")
    return {
        "schema": 1,
        "exported_at": exported_at or time.strftime("%Y-%m-%dT%H:%M:%S+10:00"),
        "plan": json.loads(plan_res[0].decode("utf-8")) if plan_res else {},
        "meta": json.loads(meta_res[0].decode("utf-8")) if meta_res else {},
        "logs": logs,
    }


def validate_backup_bundle(bundle: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(bundle, dict):
        return ["backup must be a JSON object"]
    if bundle.get("schema") != 1:
        errors.append("unsupported or missing schema (expected 1)")
    if "plan" in bundle and not isinstance(bundle["plan"], dict):
        errors.append("plan must be an object")
    if "meta" in bundle and not isinstance(bundle["meta"], dict):
        errors.append("meta must be an object")
    logs = bundle.get("logs")
    if logs is not None:
        if not isinstance(logs, dict):
            errors.append("logs must be an object mapping YYYY-MM to NDJSON")
        else:
            for m, text in logs.items():
                if not MONTH_RE.match(str(m)):
                    errors.append(f"invalid log month key: {m}")
                if not isinstance(text, str):
                    errors.append(f"log for {m} must be a string")
    return errors


def flatten_sessions_to_csv(ndjson_texts: list[str]) -> str:
    """Flatten session records to architecture.md §10 CSV columns."""
    records: list[dict[str, Any]] = []
    for txt in ndjson_texts:
        records.extend(parse_ndjson_latest(txt))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", "session", "exercise", "set", "reps", "weight_kg", "duration_sec", "completed", "rpe",
                     "reps_l", "reps_r", "level", "clean"])   # Slice 5 columns appended (Sage M5)
    for rec in records:
        if rec.get("t") != "session":
            continue
        date = rec.get("date", "")
        sess = rec.get("session", "")
        rpe = rec.get("effort_rpe", "")
        for ex in rec.get("ex") or []:
            ex_id = ex.get("ex", "")
            for idx, st in enumerate(ex.get("sets") or [], start=1):
                writer.writerow([
                    date,
                    sess,
                    ex_id,
                    idx,
                    st.get("reps", ""),
                    st.get("weight_kg", ""),
                    st.get("duration_sec", ""),
                    str(bool(st.get("completed", True))).lower(),
                    rpe,
                    st.get("reps_l", ""),
                    st.get("reps_r", ""),
                    st.get("level", ""),
                    "" if st.get("clean") is None else str(bool(st["clean"])).lower(),
                ])
    return buf.getvalue()


BUDDY_BODY_MAX = 160
BUDDY_EVENTS = {"rest_start", "rest_end", "set_done", "pr", "workout_start", "nudge_dismiss"}


def parse_buddy_event(body: bytes) -> dict[str, Any] | None:
    """Validate a POST /api/buddy body like hudParseEvent(): None means 400."""
    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("event") not in BUDDY_EVENTS:
        return None
    ev: dict[str, Any] = {"event": payload["event"]}
    if ev["event"] == "rest_start":
        sec = payload.get("s")
        if isinstance(sec, bool) or not isinstance(sec, int) or not 1 <= sec <= 900:
            return None
        ev["s"] = sec
        nxt = payload.get("next")
        if nxt is not None:
            if not isinstance(nxt, str):
                return None
            txt = nxt   # stored as sent, so tests can check that the SPA only sends ASCII (the firmware draws non-ASCII as '?')
            # switch-sides payload "Switch to L|R - <exercise>" (14-char prefix) and lead-in "GET READY - <exercise>" (12-char prefix):
            # the firmware strips the prefix, so the whole text may exceed 24
            lim = 24 + 14 if txt.startswith("Switch to ") else 24 + 12 if txt.startswith("GET READY - ") else 24
            ev["next"] = txt if len(txt) <= lim else txt[:lim - 1] + "."
    return ev


def apply_buddy_settings(settings: dict[str, Any], body: bytes, today_ymd: int) -> bool:
    """Apply a PUT /api/buddy subset like hudApplySettings(); False means 400 (nothing applied)."""
    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception:
        return False
    if not isinstance(payload, dict):
        return False
    known = {k: payload[k] for k in ("rest", "cheer", "nudge", "quiet_today", "days", "day_names") if k in payload}
    if not known:
        return False
    for k in ("rest", "cheer", "nudge", "quiet_today"):
        if k in known and not isinstance(known[k], bool):
            return False
    if "days" in known and (isinstance(known["days"], bool) or not isinstance(known["days"], int) or not 0 <= known["days"] <= 127):
        return False
    names = known.get("day_names")
    if names is not None:
        if not isinstance(names, list) or len(names) != 7 or not all(isinstance(n, str) for n in names):
            return False
        # firmware semantics: limit and sanitise per UTF-8 byte (raw bytes > 126 become '?')
        raw = [n.encode("utf-8") for n in names]
        if any(len(b) > 16 for b in raw):
            return False
        known["day_names"] = ["".join("'" if c in '"\\|' else (c if 32 <= ord(c) <= 126 else "?") for c in b.decode("latin-1")) for b in raw]
    if known.get("quiet_today") is True and not today_ymd:
        return False
    for k in ("rest", "cheer", "nudge", "days", "day_names"):
        if k in known:
            settings[k] = known[k]
    if "quiet_today" in known:
        settings["quiet_ymd"] = today_ymd if known["quiet_today"] else 0
    return True


# ---- Slice 7 OTA: Python reference of buddy_ota_core.h + the hOtaArm / hOtaUpload flow ----
OTA_ARM_TTL_S = 120.0
OTA_ARM_GAP_S = 10.0
OTA_MIN_SIZE = 64 * 1024
OTA_SLOT_SIZE = 0x300000           # custom partitions.csv (and old esp_sr_16): app0/app1 are 3 MB each
OTA_CHIP_ESP32S3 = 0x0009
OTA_DESC_MAGIC = 0xABCD5432
OTA_PROJECT = b"arduino-lib-builder"   # Arduino's generic esp_app_desc_t.project_name
OTA_IMG_TAG = b"DBUDDY-IMG:buddy_workout:v1"


def ota_check_header(b: bytes, running_project: bytes = OTA_PROJECT) -> str:
    """Mirror of otaCheckHeader(): returns "ok" or the firmware's err string."""
    if len(b) < 112:
        return "short_image"
    if b[0] != 0xE9:
        return "bad_magic"
    if b[12] | b[13] << 8 != OTA_CHIP_ESP32S3:
        return "wrong_chip"
    if int.from_bytes(b[32:36], "little") != OTA_DESC_MAGIC:
        return "bad_descriptor"
    if b[80:112].split(b"\0", 1)[0] != running_project:
        return "wrong_project"
    return "ok"


def make_test_image(size: int = 200_000, *, magic: int = 0xE9, chip: int = OTA_CHIP_ESP32S3,
                    desc: int = OTA_DESC_MAGIC, project: bytes = OTA_PROJECT, tag: bool = True, seed: int = 7) -> bytes:
    """A fake app image that passes (or, by argument, fails) the same checks the firmware does."""
    import random as _r
    rnd = _r.Random(seed)
    b = bytearray(rnd.getrandbits(8) for _ in range(size))
    b[0] = magic
    b[12:14] = chip.to_bytes(2, "little")
    b[32:36] = desc.to_bytes(4, "little")
    b[80:112] = project.ljust(32, b"\0")[:32]
    if tag:
        at = size // 2
        b[at:at + len(OTA_IMG_TAG)] = OTA_IMG_TAG
    return bytes(b)


def ota_tag_scan(chunks: list[bytes], tag: bytes = OTA_IMG_TAG) -> bool:
    """Python reference of otaTagFeed()/otaTagComplete(): carries the last len(tag)-1 bytes across chunks."""
    k = len(tag) - 1
    carry = b""
    for c in chunks:
        if tag in carry + c[:k] or tag in c:
            return True
        carry = (carry + c)[-k:] if k else b""
    return False


class OtaSim:
    """Arm state machine + rollback-boot simulation (mirrors otaArmTry / otaUploadGate / otaHealthTick)."""

    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self.armed = False
        self.size = 0
        self.sha = b""
        self.armed_at = 0.0
        self.last_arm_at: float | None = None
        self.phase = "idle"                # idle | armed | receiving | rebooting
        self.bytes = 0
        self.total = 0
        self.last_err = ""
        self.slot, self.next = "app0", "app1"
        self.state = "valid"               # valid | pending | rolled_back
        self.fw = "mock-0.1.0"
        self.force_unhealthy = False       # D-rollback: the new image never passes the health check
        self.reboot_s = 0.4
        self.arm_gap_s = OTA_ARM_GAP_S   # tests may shorten the 1-per-10-s arm rate limit
        self._reboot_at: float | None = None
        self.images: list[bytes] = []

    def arm_valid(self) -> bool:
        return self.armed and self.clock() - self.armed_at < OTA_ARM_TTL_S

    def active(self) -> bool:
        self.tick()
        return self.phase in ("receiving", "rebooting") or (self.phase == "armed" and self.arm_valid())

    def phase_name(self) -> str:
        if self.phase == "armed" and not self.arm_valid():
            return "idle"
        return self.phase

    def arm(self, size: int, sha: bytes, *, compacting: bool, pending: bool = False) -> tuple[int, dict]:
        if pending:   # N4: current image still pending verification
            return 409, {"err": "pending"}
        if self.phase in ("receiving", "rebooting"):
            return 409, {"err": "in_progress"}
        if compacting:
            return 503, {"err": "busy"}
        if size < OTA_MIN_SIZE:
            return 400, {"err": "bad_body"}
        if size > OTA_SLOT_SIZE:
            return 413, {"err": "too_big"}
        now = self.clock()
        if self.last_arm_at is not None and now - self.last_arm_at < self.arm_gap_s:
            return 429, {"err": "rate"}
        self.armed, self.size, self.sha, self.armed_at, self.last_arm_at = True, size, sha, now, now
        self.phase, self.last_err = "armed", ""
        return 200, {"ok": True, "expires_in": int(OTA_ARM_TTL_S), "slot": self.next}

    def gate(self, content_len: int) -> tuple[int, dict] | None:
        """otaUploadGate(): consumes the arm on any attempt."""
        if not self.armed:
            return 403, {"err": "not_armed"}
        expired = self.clock() - self.armed_at >= OTA_ARM_TTL_S
        self.armed = False
        self.phase = "idle"
        if expired:
            return 403, {"err": "arm_expired"}
        if content_len != self.size:
            return 400, {"err": "size_mismatch"}
        return None

    def finish(self, body: bytes) -> tuple[int, dict]:
        err = ota_check_header(body[:512])
        if err == "ok" and hashlib.sha256(body).digest() != self.sha:
            err = "sha_mismatch"
        if err == "ok" and OTA_IMG_TAG not in body:   # marker missing / partial: firmware otaTagComplete()
            err = "bad_image"
        if err != "ok":
            self.phase, self.last_err = "idle", err
            return 422, {"err": err}
        self.images.append(body)
        self.phase = "rebooting"
        self._reboot_at = self.clock() + self.reboot_s
        return 200, {"ok": True, "rebooting": True, "slot": self.next}

    def tick(self) -> None:
        """Simulated reboot: boots the new slot, then marks it valid or rolls back (health gate)."""
        if self._reboot_at is not None and self.clock() >= self._reboot_at:
            self._reboot_at = None
            self.phase, self.bytes, self.total = "idle", 0, 0
            if self.force_unhealthy:
                self.state = "rolled_back"      # old slot keeps running, fw unchanged
            else:
                self.slot, self.next = self.next, self.slot
                self.state = "valid"
                n = len(self.images)
                self.fw = f"mock-0.{n + 1}.0"

    def status(self) -> dict:
        self.tick()
        return {"state": self.state, "slot": self.slot, "next": self.next, "phase": self.phase_name(),
                "bytes": self.bytes, "size": self.total, "last_err": self.last_err}


PAIR_SHOW_S = 60.0
PAIR_CAP_S = 180.0
PAIR_REST_S = 60.0


def pair_show_request(s: dict, now: float) -> bool:
    """Mirror of pairShowRequest() in buddy_pair_show.h."""
    if s["state"] == 2:
        if now < s["rest"]:
            return False
        s["state"] = 0
    if s["state"] == 1 and now >= s["until"]:
        s["state"] = 2
        s["rest"] = s["until"] + PAIR_REST_S
        if now < s["rest"]:
            return False
        s["state"] = 0
    if s["state"] == 0:
        s.update(state=1, start=now, until=now + PAIR_SHOW_S)
        return True
    s["until"] = max(s["until"], min(now + PAIR_SHOW_S, s["start"] + PAIR_CAP_S))
    return True


def pair_show_tick(s: dict, now: float) -> None:
    if s["state"] == 1 and now >= s["until"]:
        s["state"] = 2
        s["rest"] = s["until"] + PAIR_REST_S
    if s["state"] == 2 and now >= s["rest"]:
        s["state"] = 0


class MockBuddyServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        store: BuddyStore,
        index_html: Path | None = None,
        pin: str = "123456",
        api_key: str | None = None,
    ) -> None:
        self.store = store
        self.pin = pin
        self.api_key = api_key or secrets.token_hex(16)
        self.started_at = time.monotonic()
        self.compacting = False  # Slice 6: writes get 503 busy while a month is rewritten
        self.ota = OtaSim()      # Slice 7
        self.ota_throttle_s = 0.0  # E2E: slow the upload so the progress bar is visible
        self.compact_last: dict[str, Any] = {"last_epoch": 0, "saved_bytes": 0}
        self.time_ok = True
        self.epoch_offset = 0.0
        self.failed_pin_tries = 0
        self.pin_locked_until = 0.0
        # Auto pairing PIN: mirrors buddy_pair_show.h (show 60 s, cap 180 s per burst, 60 s rest after a burst)
        self.pair_show = {"state": 0, "start": 0.0, "until": 0.0, "rest": 0.0}
        self.clock = time.monotonic   # tests may replace this with a fake clock

        self.react_events: list[dict[str, Any]] = []
        # Slice 4: /api/buddy mirrors firmware semantics (buddy_hud.h / buddy_web.h)
        self.buddy_events: list[dict[str, Any]] = []
        self.buddy_settings: dict[str, Any] = {"rest": True, "cheer": True, "nudge": True, "quiet_ymd": 0, "days": 127,
                                               "day_names": [""] * 7}
        self._state_lock = threading.Lock()
        self._index_gz: bytes | None = None
        self._index_etag: str = '"mock-empty"'
        if index_html and Path(index_html).is_file():
            self.load_index_html(Path(index_html))
        super().__init__(server_address, MockBuddyHandler)

    def load_index_html(self, path: Path) -> None:
        raw = path.read_bytes()
        gz = gzip.compress(raw, compresslevel=9, mtime=0)
        self._index_gz = gz
        self._index_etag = f'"{hashlib.sha256(gz).hexdigest()[:16]}"'

    def local_ymd(self) -> int:
        """Australia/Brisbane (UTC+10, no DST) date of the mock clock as YYYYMMDD, 0 if unsynced."""
        if not self.time_ok:
            return 0
        t = time.gmtime(time.time() + self.epoch_offset + 10 * 3600)
        return t.tm_year * 10000 + t.tm_mon * 100 + t.tm_mday

    def buddy_settings_json(self) -> dict[str, Any]:
        s = self.buddy_settings
        today = self.local_ymd()
        return {"rest": s["rest"], "cheer": s["cheer"], "nudge": s["nudge"],
                "quiet_today": bool(today and s["quiet_ymd"] == today), "days": s["days"],
                "day_names": list(s["day_names"])}

    def compact_month(self, month: str, hold_s: float = 0.0) -> tuple[str, dict[str, Any]]:
        """Run one compaction like the firmware task; hold_s keeps the busy window open for tests."""
        with self._state_lock:
            self.compacting = True
        try:
            if hold_s:
                time.sleep(hold_s)
            before = self.store.month_path(month).stat().st_size if self.store.month_path(month).exists() else 0
            res, stats = self.store.compact_month(month)
            if res == "rewrite":
                self.compact_last = {"last_epoch": int(time.time() + self.epoch_offset),
                                     "saved_bytes": max(0, before - stats["out"])}
            return res, stats
        finally:
            with self._state_lock:
                self.compacting = False

    def pin_on_lcd(self) -> bool:
        pair_show_tick(self.pair_show, self.clock())
        return self.pair_show["state"] == 1


class MockBuddyHandler(BaseHTTPRequestHandler):
    server: MockBuddyServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if os.environ.get("MOCK_BUDDY_VERBOSE"):
            super().log_message(format, *args)

    def _send_json(self, code: int, obj: Any, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_err(self, code: int, msg: str, extra_headers: dict[str, str] | None = None) -> None:
        self._send_json(code, {"err": msg}, extra_headers=extra_headers)

    def _check_auth(self) -> bool:
        key = self.headers.get("X-Buddy-Key")
        if not key or not secrets.compare_digest(key, self.server.api_key):
            if self._path() == "/api/ota":  # firmware closes instead of draining an unauthenticated image
                self.close_connection = True
            self._send_err(401, "unauthorized")
            return False
        return True

    def _check_write_gate(self, fs_writer: bool = True) -> bool:
        with self.server._state_lock:
            compacting = self.server.compacting
        if self.server.ota.active():  # Slice 7: no writes while an update is armed or running
            self._send_err(503, "ota", {"Retry-After": "30"})
            return False
        if fs_writer and compacting:  # Slice 6 (fs_writer=False: /api/buddy, N1): firmware checkWriteGate -> 503 Retry-After: 3 {"err":"busy"}
            self._send_err(503, "busy", {"Retry-After": "3"})
            return False
        return True

    def _read_body(self, max_bytes: int) -> bytes | None:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_err(411, "content-length required")
            return None
        try:
            length = int(raw_len)
        except ValueError:
            self._send_err(400, "invalid content-length")
            return None
        if length < 0:
            self._send_err(400, "invalid content-length")
            return None
        if length > max_bytes:
            self._send_err(413, "payload too large")
            return None
        data = self.rfile.read(length) if length else b""
        if len(data) != length:
            self._send_err(400, "incomplete body")
            return None
        return data

    def _ota_upload(self) -> None:
        """Mirror of hOtaUpload(): early rejects close the socket without reading the body."""
        ota = self.server.ota

        def reject(code: int, err: str, hdr: dict[str, str] | None = None) -> None:
            self.close_connection = True
            h = {"Connection": "close"}
            h.update(hdr or {})
            self._send_json(code, {"err": err}, h)

        ota.tick()   # a simulated reboot that is due has finished
        with self.server._state_lock:
            if ota.phase in ("receiving", "rebooting"):
                return reject(409, "in_progress")
            try:
                length = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                length = -1
            g = ota.gate(length)
            if g is not None:
                return reject(g[0], g[1]["err"])
            ota.phase, ota.bytes, ota.total = "receiving", 0, length
        if self.server.ota_throttle_s:   # E2E: small receive window so the browser's progress is real
            import socket as _sock
            self.connection.setsockopt(_sock.SOL_SOCKET, _sock.SO_RCVBUF, 32768)
        chunks = []
        got = 0
        while got < length:
            part = self.rfile.read(min(4096, length - got))
            if not part:
                break
            chunks.append(part)
            got += len(part)
            ota.bytes = got
            if self.server.ota_throttle_s:
                time.sleep(self.server.ota_throttle_s)
        body = b"".join(chunks)
        if got != length:
            ota.phase, ota.last_err = "idle", "recv"
            return reject(408, "recv")
        with self.server._state_lock:
            code, obj = ota.finish(body)
        if code != 200:
            return reject(code, obj["err"])
        self._send_json(200, obj)

    def _path(self) -> str:
        return self.path.split("?", 1)[0]

    def _select_profile(self) -> bool:
        """Mirror of profSelect(): X-Buddy-Profile header or ?p=; missing -> p1; unknown/deleted -> 404."""
        from urllib.parse import parse_qs, urlsplit
        store = self.server.store
        pid = self.headers.get("X-Buddy-Profile")
        if not pid:
            pid = (parse_qs(urlsplit(self.path).query).get("p") or [""])[0]
        ids = store.profile_ids()
        if not pid:
            if "p1" not in ids:
                self._send_err(404, "profile_not_found")
                return False
            store.cur = "p1"
            return True
        if pid not in ids:
            self._send_err(404, "profile_not_found")
            return False
        store.cur = pid
        return True

    def _profiles_post(self) -> None:
        store = self.server.store
        if not self._check_write_gate():
            return
        body = self._read_body(512)
        if body is None:
            return
        try:
            j = json.loads(body.decode("utf-8"))
            assert isinstance(j, dict)
        except Exception:
            self._send_err(400, "bad_body")
            return
        op = j.get("op")
        name = j.get("name")
        if isinstance(name, str):
            name = name.strip()
        color = j.get("color")
        if color is not None and (not isinstance(color, int) or isinstance(color, bool) or not 0 <= color <= 4):
            self._send_err(400, "bad_color")
            return
        name_ok = isinstance(name, str) and 1 <= len(name) <= 16 and not any(c in name for c in '"\\') \
            and not any(ord(c) < 0x20 or ord(c) == 0x7F for c in name)
        if op == "create":
            if not name_ok:
                self._send_err(400, "bad_name")
                return
            if store.profile_create(name, color) is None:
                self._send_err(409, "profile_limit")
                return
            self._send_json(201, store.profiles_json())
            return
        pid = j.get("id")
        if pid not in store.profile_ids():
            self._send_err(404, "profile_not_found")
            return
        if op == "update":
            if "name" in j and not name_ok:
                self._send_err(400, "bad_name")
                return
            with store._lock:
                for p in store.profiles:
                    if p["id"] == pid:
                        if name_ok:
                            p["name"] = name
                        if color is not None:
                            p["color"] = color
                store._save_profiles()
        elif op == "delete":
            store.profile_delete(pid)
        else:
            self._send_err(400, "bad_op")
            return
        self._send_json(200, store.profiles_json())

    def do_GET(self) -> None:
        path = self._path()
        if path in ("/", "/index.html"):
            if self.server._index_gz is None:
                body = b"<!doctype html><title>Desktop Buddy</title><h1>Desktop Buddy Mock</h1>"
                gz = gzip.compress(body, compresslevel=9, mtime=0)
                etag = f'"{hashlib.sha256(gz).hexdigest()[:16]}"'
            else:
                gz = self.server._index_gz
                etag = self.server._index_etag
            if normalize_etag(self.headers.get("If-None-Match")) == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(gz)))
            self.end_headers()
            self.wfile.write(gz)
            return

        if path in ("/api/ping", "/api/health"):
            if path == "/api/ping":   # ?pair=1: pairing screen asks the LCD to show the PIN (never returned)
                from urllib.parse import parse_qs, urlsplit
                if (parse_qs(urlsplit(self.path).query).get("pair") or [""])[0] == "1":
                    pair_show_request(self.server.pair_show, self.server.clock())
            self._send_json(200, {"ok": True, "fw": self.server.ota.fw, "name": "Desktop Buddy"})
            return

        if not path.startswith("/api/"):
            self._send_err(404, "not found")
            return

        if path == "/api/profiles":
            if not self._check_auth():
                return
            self._send_json(200, self.server.store.profiles_json())
            return

        if not self._check_auth():
            return
        if path in ("/api/plan", "/api/log") or path.startswith("/api/log/"):
            if not self._select_profile():
                return

        if path == "/api/status":
            used = self.server.store.usage_bytes()
            total = 6 * 1024 * 1024
            self.server.ota.tick()   # finish a due simulated reboot before reporting fw
            self._send_json(200, {
                "fw": self.server.ota.fw,
                "uptime_s": int(time.monotonic() - self.server.started_at),
                "time_ok": self.server.time_ok,
                "epoch": int(time.time() + self.server.epoch_offset),
                "tz": "AEST-10",
                "rssi": -52,
                "fs": {"total": total, "used": used},
                "compact": dict(self.server.compact_last),
                "ota": self.server.ota.status(),
                "heap": {"int_free": 180000, "int_min": 140000, "psram_free": 6200000},
            })
            return

        if path == "/api/buddy":
            self._send_json(200, self.server.buddy_settings_json())
            return

        if path == "/api/plan":
            res = self.server.store.read_file(self.server.store.plan_path)
            if not res:
                self._send_err(404, "plan not found")
                return
            data, etag = res
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/meta":
            res = self.server.store.read_file(self.server.store.meta_path)
            if not res:
                self._send_err(404, "meta not found")
                return
            data, etag = res
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/log":
            self._send_json(200, self.server.store.list_months())
            return

        if path.startswith("/api/log/"):
            month = path[len("/api/log/"):]
            if not MONTH_RE.match(month):
                self._send_err(400, "invalid month")
                return
            res = self.server.store.read_file(self.server.store.month_path(month))
            if not res:
                self._send_err(404, "month not found")
                return
            data, etag = res
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self._send_err(404, "not found")

    def do_POST(self) -> None:
        path = self._path()
        hooks = getattr(self.server, "test_hooks", None)   # tests only: never set by main()
        if hooks and path in hooks:
            hooks[path]()
            self._send_json(200, {"ok": True})
            return

        if path == "/api/pair":
            body = self._read_body(1024)
            if body is None:
                return
            now = time.monotonic()
            with self.server._state_lock:
                if now < self.server.pin_locked_until:
                    retry = max(1, int(self.server.pin_locked_until - now))
                    self._send_err(429, "locked out", {"Retry-After": str(retry)})
                    return
            try:
                payload = json.loads(body.decode("utf-8"))
                pin = str(payload.get("pin", "")).strip()
            except Exception:
                self._send_err(400, "invalid json")
                return
            with self.server._state_lock:
                if secrets.compare_digest(pin, self.server.pin):
                    self.server.failed_pin_tries = 0
                    if self.server.pair_show["state"] == 1:
                        self.server.pair_show["state"] = 0   # paired: clear the automatic PIN overlay
                    self._send_json(200, {"key": self.server.api_key})
                else:
                    self.server.failed_pin_tries += 1
                    if self.server.failed_pin_tries >= 5:
                        self.server.pin_locked_until = now + 60.0
                        self.server.failed_pin_tries = 0
                        self._send_err(429, "locked out", {"Retry-After": "60"})
                    else:
                        self._send_err(401, "invalid pin")
            return

        if path == "/api/profiles":
            if not self._check_auth():
                return
            self._profiles_post()
            return

        if not self._check_auth():
            return
        if path.startswith("/api/log/"):
            if not self._select_profile():
                return

        if path == "/api/ota/arm":
            body = self._read_body(256)
            if body is None:
                return
            try:
                payload = json.loads(body.decode("utf-8"))
                size = payload["size"]
                sha_hex = payload["sha256"]
                if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                    raise ValueError
                if not isinstance(sha_hex, str) or len(sha_hex) != 64:
                    raise ValueError
                sha = bytes.fromhex(sha_hex)
            except Exception:
                self._send_err(400, "bad_body")
                return
            with self.server._state_lock:
                code, obj = self.server.ota.arm(size, sha,
                                                compacting=self.server.compacting,
                                                pending=self.server.ota.state == "pending")
            hdr = {"503": {"Retry-After": "3"},
                   "429": {"Retry-After": "10"}}.get(str(code))
            self._send_json(code, obj, hdr)
            return

        if path == "/api/ota":
            self._ota_upload()
            return

        if path == "/api/time":
            body = self._read_body(1024)
            if body is None:
                return
            try:
                payload = json.loads(body.decode("utf-8"))
                epoch_ms = int(payload["epoch_ms"])
            except Exception:
                self._send_err(400, "invalid epoch_ms")
                return
            self.server.epoch_offset = (epoch_ms / 1000.0) - time.time()
            self.server.time_ok = True
            self._send_json(200, {"ok": True, "epoch": int(epoch_ms / 1000)})
            return

        if path == "/api/buddy":
            if not self._check_write_gate(fs_writer=False):
                return
            body = self._read_body(BUDDY_BODY_MAX)
            if body is None:
                return
            ev = parse_buddy_event(body)
            if ev is None:
                self._send_err(400, "bad_event")
                return
            with self.server._state_lock:
                self.server.buddy_events.append(ev)
            self._send_json(200, {"ok": True, "queued": True})
            return

        if path == "/api/react":
            body = self._read_body(2048)
            if body is None:
                return
            try:
                payload = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                self._send_err(400, "invalid json")
                return
            with self.server._state_lock:
                self.server.react_events.append(payload)
            self._send_json(200, {"ok": True, "queued": True})
            return

        if path.startswith("/api/log/"):
            if not self._check_write_gate():
                return
            month = path[len("/api/log/"):]
            if not MONTH_RE.match(month):
                self._send_err(400, "invalid month")
                return
            body = self._read_body(MAX_LOG_LINE_BYTES)
            if body is None:
                return
            try:
                size, etag = self.server.store.append_log_line(month, body)
            except OverflowError:
                self._send_err(413, "line too large")
                return
            except ValueError as exc:
                self._send_err(400, str(exc))
                return
            self._send_json(200, {"ok": True, "bytes": size, "etag": etag.strip('"')}, {"ETag": etag})
            return

        self._send_err(404, "not found")

    def do_PUT(self) -> None:
        path = self._path()
        if path == "/api/buddy":
            if not self._check_auth() or not self._check_write_gate(fs_writer=False):
                return
            body = self._read_body(512)
            if body is None:
                return
            with self.server._state_lock:
                ok = apply_buddy_settings(self.server.buddy_settings, body, self.server.local_ymd())
            if not ok:
                self._send_err(400, "bad_settings")
                return
            self._send_json(200, self.server.buddy_settings_json())
            return
        if not self._check_auth():
            return
        if path in ("/api/plan",) or path.startswith("/api/log/"):
            if not self._select_profile():
                return
        # N1: PUT /api/buddy writes NVS only (no LittleFS) -> exempt from compaction busy; FS writers are not
        if not self._check_write_gate(fs_writer=(path != "/api/buddy")):
            return
        if_match = self.headers.get("If-Match")

        if path == "/api/plan":
            body = self._read_body(MAX_PLAN_BYTES)
            if body is None:
                return
            try:
                etag = self.server.store.write_whole(self.server.store.plan_path, body, if_match=if_match)
            except PermissionError:
                self._send_err(412, "precondition failed")
                return
            self._send_json(200, {"ok": True, "bytes": len(body), "etag": etag.strip('"')}, {"ETag": etag})
            return

        if path == "/api/meta":
            body = self._read_body(MAX_META_BYTES)
            if body is None:
                return
            try:
                etag = self.server.store.write_whole(self.server.store.meta_path, body, if_match=if_match)
            except PermissionError:
                self._send_err(412, "precondition failed")
                return
            self._send_json(200, {"ok": True, "bytes": len(body), "etag": etag.strip('"')}, {"ETag": etag})
            return

        if path.startswith("/api/log/"):
            month = path[len("/api/log/"):]
            if not MONTH_RE.match(month):
                self._send_err(400, "invalid month")
                return
            body = self._read_body(MAX_LOG_PUT_BYTES)
            if body is None:
                return
            if body and not body.endswith(b"\n"):
                body += b"\n"  # M1: NDJSON months are stored ending in "\n" (as the firmware PUT)
            try:
                etag = self.server.store.write_whole(self.server.store.month_path(month), body, if_match=if_match)
            except PermissionError:
                self._send_err(412, "precondition failed")
                return
            self._send_json(200, {"ok": True, "bytes": len(body), "etag": etag.strip('"')}, {"ETag": etag})
            return

        self._send_err(404, "not found")

    def do_DELETE(self) -> None:
        # History delete: DELETE /api/log?t=session|cardio&id=<id> (hLogDelete). Same auth as OTA, same write gate.
        if self._path() != "/api/log":
            self._send_err(405, "delete not allowed; append tombstone instead")
            return
        if not self._check_auth() or not self._check_write_gate():
            return
        if not self._select_profile():
            return
        from urllib.parse import parse_qs, urlsplit
        q = parse_qs(urlsplit(self.path).query)
        t, rid = (q.get("t") or [""])[0], (q.get("id") or [""])[0]
        if t not in ("session", "cardio") or not DELETE_ID_RE.match(rid):
            self._send_err(400, "bad_record")
            return
        try:
            removed, months, cardio = self.server.store.delete_record(t, rid)
        except ValueError:
            self._send_err(500, "write_failed")
            return
        if not removed:
            self._send_err(404, "not_found")
            return
        self._send_json(200, {"ok": True, "removed": removed, "months": months, "cardio": cardio})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run Desktop Buddy Workout Tracker mock API server.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/buddy-workout-mock"))
    ap.add_argument("--index", type=Path, default=None, help="Path to single-file index.html")
    ap.add_argument("--pin", default="123456")
    args = ap.parse_args(argv)
    store = BuddyStore(args.data_dir)
    srv = MockBuddyServer((args.host, args.port), store, index_html=args.index, pin=args.pin)
    print(f"Mock Buddy server listening on http://{args.host}:{args.port} (PIN={args.pin}, data={args.data_dir})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
