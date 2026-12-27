"""Waterfall row recording: spectrum rows for later replay/analysis.

The minute-occupancy DB cannot answer "show me the waterfall from last
night" or be re-thresholded, and it stores no power levels.  This module
appends the current band's ``now_db`` spectrum row once per second to
daily files under ``data/waterfall/``.

Recording is always **lossless**: one row per second, raw levels (no
display gain normalization) quantized to 0.25 dB.  Encoding is exact
with respect to that quantized representation.

Retention is rolling: the most recent 15 daily files stay lossless.
Once a daily file is older than that, it is converted in place to a
**lossy** file (one row per 10 s holding the linear-power mean
spectrum over those 10 s, plus one row per minute holding the
per-cell maximum, both quantized to 1 dB) and the lossless original
is deleted.  Conversion runs at startup and on JST date change; the
lossy file is written to a temporary name, fsynced and renamed over
its final name before the original is removed, so a crash mid-way
leaves the original intact and the next run simply reconverts.

Quantization: lossless values are ``q = round(dB / 0.25)`` clamped to
[-400, 111] (-100.00 .. +27.75 dBFS); lossy values are
``q = round(dB)`` clamped to [-100, 27].  Values outside the range are
clamped to the nearest end, so a decoded -100 dBFS may mean "at or
below -100" and +27.75/+27 may mean "at or above".  Non-finite cells
(not observed in that second) are carried in a validity bitmap and
decode as NaN.

File format: daily files ``YYYY-MM-DD.<mode>.wfl`` (JST date of the
rows) made of appended blocks.  Each block is a small header (magic,
mode, payload length, CRC32) plus a zlib-compressed payload of records.
Inside a block, records delta-encode timestamps and cell values against the
last record with the same band/gain/kind/cell-count (gain interleaving
makes that row a few rows back); a first sighting is absolute.  Blocks
flush at most once every 10 minutes, so a crash loses at most about
10 minutes of rows.  A truncated
or corrupt tail block is skipped by the reader.

Retention: lossless daily files are kept for the most recent 15 days
(about 7 MB/day, so about 105 MB), then converted to lossy as above.
Lossy daily files older than the retention period (default 400 days,
matching the occupancy DB; about 2 MB/day, so about 800 MB) are
removed.  Total footprint is bounded at roughly 900 MB.
"""
import argparse
import csv
import json
import math
import os
import struct
import sys
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))

# Stable band ids for the on-disk format.  Append only; never reorder.
BAND_IDS = ["2g4", "5g", "dect", "lte_b40", "lte_b41", "lte_b1",
            "lte_b1_ul", "lte_b3", "lte_b3_ul", "lte_b8", "lte_b8_ul",
            "lte_b42",
            # Wideband survey rows: full scan-range axis (default
            # 900-3600 MHz, 0.5 MHz cells), NaN outside the segment
            # being observed.  Appended 2026-12-26; never reorder.
            "survey"]

KIND_NOW, KIND_AVG10, KIND_MAXMIN = 0, 1, 2
KIND_NAMES = {KIND_NOW: "now", KIND_AVG10: "avg10", KIND_MAXMIN: "maxmin"}

# mode -> (quantization step dB, q min, q max)
QUANT = {"lossless": (0.25, -400, 111), "lossy": (1.0, -100, 27)}

_MAGIC = b"WFB1"
_HEADER = struct.Struct(">4sBII")  # magic, mode code, payload len, crc32
_MODE_CODE = {"lossless": 0, "lossy": 1}
_CODE_MODE = {v: k for k, v in _MODE_CODE.items()}

# Flush at most every 10 minutes (or when the estimated pending size
# grows large, e.g. wide survey rows): storage writes are batched and
# a crash loses at most about 10 minutes of rows, which is acceptable.
BLOCK_FLUSH_S = 600.0
BLOCK_FLUSH_BYTES = 2 * 1024 * 1024


def quantize(values_db, mode):
    """dB values -> (list of int q, list of bool valid)."""
    step, q_lo, q_hi = QUANT[mode]
    qs, valid = [], []
    for value in values_db:
        if value is None or not math.isfinite(float(value)):
            qs.append(q_lo)
            valid.append(False)
        else:
            qs.append(min(q_hi, max(q_lo, round(float(value) / step))))
            valid.append(True)
    return qs, valid


def dequantize(qs, valid, mode):
    step, _, _ = QUANT[mode]
    return [q * step if ok else float("nan") for q, ok in zip(qs, valid)]


# -- varint helpers ---------------------------------------------------------

def _put_uvarint(out, value):
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return


def _put_svarint(out, value):
    _put_uvarint(out, (value << 1) ^ (value >> 63))


class _Reader:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def uvarint(self):
        result = shift = 0
        while True:
            byte = self.data[self.pos]
            self.pos += 1
            result |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return result
            shift += 7

    def svarint(self):
        raw = self.uvarint()
        return (raw >> 1) ^ -(raw & 1)

    def byte(self):
        value = self.data[self.pos]
        self.pos += 1
        return value

    def bytes(self, count):
        value = self.data[self.pos:self.pos + count]
        self.pos += count
        return value


def _encode_block(records, mode):
    """records: list of dicts with ts_ms, band, gain, kind, q, valid."""
    out = bytearray()
    _put_uvarint(out, len(records))
    prev = None
    # Delta reference is the last record with the same band/gain/kind/
    # cell-count, not simply the previous record: gain interleaving
    # cycles gain every second, so the comparable row is 3 rows back.
    refs = {}
    for record in records:
        _put_svarint(out, record["ts_ms"] - (prev["ts_ms"] if prev else 0))
        _put_uvarint(out, BAND_IDS.index(record["band"]))
        _put_svarint(out, record["gain"])
        _put_uvarint(out, record["kind"])
        _put_uvarint(out, len(record["q"]))
        has_bitmap = not all(record["valid"])
        key = (record["band"], record["gain"], record["kind"],
               len(record["q"]))
        ref = refs.get(key)
        out.append((1 if has_bitmap else 0) | (2 if ref else 0))
        if has_bitmap:
            bitmap = bytearray((len(record["q"]) + 7) // 8)
            for i, ok in enumerate(record["valid"]):
                if ok:
                    bitmap[i // 8] |= 1 << (i % 8)
            out += bitmap
        if ref:
            for q, pq in zip(record["q"], ref["q"]):
                _put_svarint(out, q - pq)
        else:
            for q in record["q"]:
                _put_svarint(out, q)
        refs[key] = record
        prev = record
    payload = zlib.compress(bytes(out), 6)
    header = _HEADER.pack(_MAGIC, _MODE_CODE[mode], len(payload),
                          zlib.crc32(payload) & 0xFFFFFFFF)
    return header + payload


def _decode_block(payload, mode):
    reader = _Reader(zlib.decompress(payload))
    records = []
    prev = None
    refs = {}
    for _ in range(reader.uvarint()):
        ts_ms = (prev["ts_ms"] if prev else 0) + reader.svarint()
        band = BAND_IDS[reader.uvarint()]
        gain = reader.svarint()
        kind = reader.uvarint()
        cells = reader.uvarint()
        flags = reader.byte()
        if flags & 1:
            bitmap = reader.bytes((cells + 7) // 8)
            valid = [bool(bitmap[i // 8] >> (i % 8) & 1)
                     for i in range(cells)]
        else:
            valid = [True] * cells
        key = (band, gain, kind, cells)
        if flags & 2:
            qs = [pq + reader.svarint() for pq in refs[key]["q"]]
        else:
            qs = [reader.svarint() for _ in range(cells)]
        record = {"ts_ms": ts_ms, "band": band, "gain": gain,
                  "kind": kind, "q": qs, "valid": valid}
        records.append(record)
        refs[key] = record
        prev = record
    return records


def _day_name(ts):
    return datetime.fromtimestamp(ts, JST).strftime("%Y-%m-%d")


def _lossy_records(rows):
    """Lossless now rows -> lossy avg10/maxmin records (quantized)."""
    avg_acc, max_acc = {}, {}
    for row in rows:
        if row["kind"] != "now":
            continue
        values = row["values_db"]
        bucket = int(row["ts"] // 10 * 10)
        minute = int(row["ts"] // 60 * 60)
        key = (row["band"], row["gain"], bucket, len(values))
        acc = avg_acc.get(key)
        if acc is None:
            acc = avg_acc[key] = [[0.0] * len(values),
                                  [0] * len(values)]
        for i, value in enumerate(values):
            if math.isfinite(value):
                acc[0][i] += 10.0 ** (value / 10.0)
                acc[1][i] += 1
        key = (row["band"], row["gain"], minute, len(values))
        peak = max_acc.get(key)
        if peak is None:
            peak = max_acc[key] = [float("nan")] * len(values)
        for i, value in enumerate(values):
            if math.isfinite(value) and not (peak[i] >= value):
                peak[i] = value
    records = []
    for (band, gain, bucket, _cells), (power, count) in avg_acc.items():
        mean = [10.0 * math.log10(p / c) if c else float("nan")
                for p, c in zip(power, count)]
        qs, valid = quantize(mean, "lossy")
        records.append({"ts_ms": bucket * 1000, "band": band,
                        "gain": gain, "kind": KIND_AVG10,
                        "q": qs, "valid": valid})
    for (band, gain, minute, _cells), peak in max_acc.items():
        qs, valid = quantize(peak, "lossy")
        records.append({"ts_ms": minute * 1000, "band": band,
                        "gain": gain, "kind": KIND_MAXMIN,
                        "q": qs, "valid": valid})
    records.sort(key=lambda r: r["ts_ms"])
    return records


def _record_key(record):
    return (record["ts_ms"], record["band"], record["gain"],
            record["kind"], len(record["q"]))


class WaterfallLog:
    """Append spectrum rows to daily files; see module docstring."""

    def __init__(self, directory, retention_days=400, lossless_days=15,
                 now_fn=time.time):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.retention_days = retention_days
        self.lossless_days = lossless_days
        self.now_fn = now_fn
        self._lock = threading.RLock()
        self._pending = []        # encoded-ready records, one mode/day
        self._pending_mode = None
        self._pending_day = None
        self._pending_since = None
        self._pending_bytes = 0
        self._maintained_day = None
        self._maintain(now_fn())

    @property
    def mode(self):
        return "lossless"  # recording is always lossless; see docstring

    def status(self):
        return {"mode": self.mode,
                "lossless_days": self.lossless_days,
                "lossy_retention_days": self.retention_days}

    # -- writing -----------------------------------------------------------
    def add(self, now, band, gain, values_db):
        """Add one per-second now row (raw dBFS, may contain NaN)."""
        if band not in BAND_IDS:
            return
        gain = int(gain) if isinstance(gain, (int, float)) \
            and not isinstance(gain, bool) else -1
        values = [float(v) for v in values_db]
        if not any(math.isfinite(v) for v in values):
            return  # nothing observed yet (just after a band change)
        with self._lock:
            self._emit(now, band, gain, KIND_NOW, values, "lossless")
            self._maybe_flush(now)
            self._maintain(now)

    def _maintain(self, now):
        """Daily: convert aged lossless files, prune old lossy files."""
        day = _day_name(now)
        if day == self._maintained_day:
            return
        self._maintained_day = day
        if self.lossless_days:
            keep_from = _day_name(
                now - (self.lossless_days - 1) * 86400)
            for path in sorted(self.dir.glob("*.lossless.wfl")):
                if path.name[:10] < keep_from:
                    try:
                        self._convert(path)
                    except Exception as exc:  # keep original, retry later
                        print(f"waterfall_log: convert {path.name}: {exc}",
                              flush=True)
                        self._maintained_day = None
        if self.retention_days:
            cutoff = _day_name(now - self.retention_days * 86400)
            for path in self.dir.glob("*.lossy.wfl"):
                if path.name[:10] < cutoff:
                    try:
                        path.unlink()
                    except OSError:
                        pass

    def _convert(self, path):
        """Rewrite one lossless daily file as lossy, then delete it.

        Crash order: write temp file, fsync, rename over the lossy
        name, only then unlink the lossless original.  A crash before
        the rename leaves the original untouched; a crash after it
        leaves both files, and the next run reconverts (deduplicated
        against the existing lossy rows) and removes the original.
        """
        day = path.name[:10]
        records = _lossy_records(_iter_file_rows(path))
        lossy_path = self.dir / f"{day}.lossy.wfl"
        if lossy_path.exists():
            seen = {_record_key(r) for r in records}
            for row in _iter_file_rows(lossy_path):
                qs, valid = quantize(row["values_db"], "lossy")
                record = {"ts_ms": int(round(row["ts"] * 1000)),
                          "band": row["band"], "gain": row["gain"],
                          "kind": {"avg10": KIND_AVG10,
                                   "maxmin": KIND_MAXMIN}.get(
                                       row["kind"]),
                          "q": qs, "valid": valid}
                if record["kind"] is not None \
                        and _record_key(record) not in seen:
                    seen.add(_record_key(record))
                    records.append(record)
            records.sort(key=lambda r: r["ts_ms"])
        tmp_path = self.dir / f"{day}.lossy.wfl.tmp"
        with open(tmp_path, "wb") as handle:
            for i in range(0, len(records), 2000):
                handle.write(_encode_block(records[i:i + 2000], "lossy"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, lossy_path)
        path.unlink()

    def _emit(self, ts, band, gain, kind, values_db, mode):
        day = _day_name(ts)
        if self._pending and (mode != self._pending_mode
                              or day != self._pending_day):
            self._flush()
        qs, valid = quantize(values_db, mode)
        if not self._pending:
            self._pending_mode, self._pending_day = mode, day
            self._pending_since = self.now_fn()
        self._pending.append({"ts_ms": int(round(ts * 1000)), "band": band,
                              "gain": gain, "kind": kind, "q": qs,
                              "valid": valid})
        self._pending_bytes += len(qs) * 2 + 16

    def _maybe_flush(self, now):
        if not self._pending:
            return
        if (now - (self._pending_since or now) >= BLOCK_FLUSH_S
                or self._pending_bytes >= BLOCK_FLUSH_BYTES):
            self._flush()

    def _flush(self):
        if not self._pending:
            return
        records = sorted(self._pending, key=lambda r: r["ts_ms"])
        path = self.dir / f"{self._pending_day}.{self._pending_mode}.wfl"
        with open(path, "ab") as handle:
            handle.write(_encode_block(records, self._pending_mode))
        self._pending, self._pending_bytes = [], 0
        self._pending_mode = self._pending_day = self._pending_since = None

    def flush(self):
        with self._lock:
            self._flush()

    def close(self):
        with self._lock:
            self._flush()

    # -- reading -----------------------------------------------------------
    def rows(self, start=None, end=None, band=None):
        with self._lock:
            self._flush()
        return list(iter_rows(self.dir, start, end, band))


def _iter_file_rows(path, start=None, end=None, band=None):
    data = Path(path).read_bytes()
    pos = 0
    while pos + _HEADER.size <= len(data):
        magic, code, length, crc = _HEADER.unpack_from(data, pos)
        if magic != _MAGIC or code not in _CODE_MODE:
            break  # corrupt tail; stop this file
        payload = data[pos + _HEADER.size:pos + _HEADER.size + length]
        if len(payload) < length:
            break  # truncated tail block (crash mid-append)
        pos += _HEADER.size + length
        if zlib.crc32(payload) & 0xFFFFFFFF != crc:
            continue
        mode = _CODE_MODE[code]
        try:
            records = _decode_block(payload, mode)
        except Exception:
            continue
        for record in records:
            ts = record["ts_ms"] / 1000.0
            if start is not None and ts < start:
                continue
            if end is not None and ts >= end:
                continue
            if band is not None and record["band"] != band:
                continue
            yield {"ts": ts, "band": record["band"],
                   "gain": record["gain"],
                   "kind": KIND_NAMES.get(record["kind"],
                                          str(record["kind"])),
                   "mode": mode, "q": record["q"],
                   "values_db": dequantize(record["q"],
                                           record["valid"], mode)}


def iter_rows(directory, start=None, end=None, band=None):
    """Yield decoded rows as dicts, oldest first.

    Each row: ts (epoch s), band, gain, kind (name), mode,
    values_db (list, NaN where not observed), q (quantized ints).
    """
    directory = Path(directory)
    files = sorted(directory.glob("*.wfl")) if directory.exists() else []
    for path in files:
        day = path.name[:10]
        if start is not None and day < _day_name(start):
            continue
        if end is not None and day > _day_name(end):
            continue
        yield from _iter_file_rows(path, start, end, band)


def _parse_time(text):
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return datetime.fromisoformat(text).timestamp()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ismviz.waterfall_log",
        description="Inspect waterfall row recordings")
    parser.add_argument("--dir", default="data/waterfall")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="files and row counts")
    dump = sub.add_parser("dump", help="rows as CSV or JSON lines")
    dump.add_argument("--from", dest="start")
    dump.add_argument("--to", dest="end")
    dump.add_argument("--band")
    dump.add_argument("--step", type=float, default=0,
                      help="thin to at most one row per this many seconds")
    dump.add_argument("--format", choices=("csv", "json"), default="csv")
    args = parser.parse_args(argv)
    directory = Path(args.dir)

    if args.command == "info":
        counts = {}
        for row in iter_rows(directory):
            key = (row["mode"], row["band"], row["kind"])
            counts[key] = counts.get(key, 0) + 1
        for path in sorted(directory.glob("*.wfl")):
            print(f"{path.name}: {path.stat().st_size} bytes")
        for key in sorted(counts):
            print(f"rows {key[0]} {key[1]} {key[2]}: {counts[key]}")
        return 0

    start, end = _parse_time(args.start), _parse_time(args.end)
    writer = csv.writer(sys.stdout) if args.format == "csv" else None
    if writer:
        writer.writerow(["epoch", "time_jst", "band", "gain", "kind",
                         "mode", "cells_db"])
    last_kept = None
    for row in iter_rows(directory, start, end, args.band):
        if args.step and last_kept is not None \
                and row["ts"] - last_kept < args.step:
            continue
        last_kept = row["ts"]
        stamp = datetime.fromtimestamp(row["ts"], JST).isoformat(
            timespec="seconds")
        if writer:
            writer.writerow([row["ts"], stamp, row["band"], row["gain"],
                             row["kind"], row["mode"],
                             " ".join("" if math.isnan(v) else f"{v:g}"
                                      for v in row["values_db"])])
        else:
            print(json.dumps({"ts": row["ts"], "time_jst": stamp,
                              "band": row["band"], "gain": row["gain"],
                              "kind": row["kind"], "mode": row["mode"],
                              "values_db": [None if math.isnan(v) else v
                                            for v in row["values_db"]]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
