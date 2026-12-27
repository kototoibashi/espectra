"""Static export of the minute-occupancy history for the web UI.

Past data is served as plain files, not through a query API: the
server periodically writes one gzipped JSON file per JST day under
``data/history/`` (plus a small ``index.json``), and ``history.html``
fetches those files and aggregates in the browser.  The files are
immutable once their day is over (today's and yesterday's are
rewritten on each export), so browsers and any static mirror can
cache them; the server only has to hand out bytes.

Format (v1): ``{"v": 1, "day": "YYYY-MM-DD", "series": [...]}`` where
each series is ``[band, gain, channel, t0, [dt, ...], [n, ...],
[mean_e4, ...], [max_e4, ...]]`` -- minute rows for one
(band, gain, channel), ``dt`` seconds from the previous row (first
is 0), ``mean_e4``/``max_e4`` the mean/max utilization scaled by
10000 and rounded (the old API rounded to 4 decimals too).  A day is
roughly 600 KB of JSON, about 130 KB gzipped.

Exports run at startup (backfilling any missing days) and then
every ``EXPORT_INTERVAL_S`` from the engine loop, aligned with the
recorder's 10-minute batch commits: the static files lag the DB by
at most that interval, which is fine for history graphs.  Writes
are atomic (temp file + rename) so a reader never sees a torn file.
"""
import gzip
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
EXPORT_INTERVAL_S = 600.0


def _day_name(ts):
    return datetime.fromtimestamp(ts, JST).strftime("%Y-%m-%d")


def _day_bounds(day):
    start = datetime.strptime(day, "%Y-%m-%d").replace(
        tzinfo=JST).timestamp()
    return int(start), int(start + 86400)


def encode_day(day, rows):
    """rows: (band, ts, channel, gain, n, util_sum, util_max) sorted
    by band, gain, channel, ts.  Returns the v1 document dict."""
    series = []
    current = None
    for band, ts, channel, gain, n, util_sum, util_max in rows:
        key = (band, gain, channel)
        if current is None or current[0] != key:
            current = [key, [band, gain, channel, ts, [], [], [], []], ts]
            series.append(current[1])
        entry = current[1]
        entry[4].append(ts - current[2] if entry[5] else 0)
        current[2] = ts
        entry[5].append(n)
        entry[6].append(round(util_sum / n * 10000) if n else 0)
        entry[7].append(round(util_max * 10000))
    return {"v": 1, "day": day, "series": series}


class HistoryExporter:
    """Writes data/history/YYYY-MM-DD.json.gz + index.json."""

    def __init__(self, recorder, directory, retention_days=400):
        self.recorder = recorder
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.retention_days = retention_days
        self._lock = threading.Lock()
        self._last_export = 0.0

    def _write_atomic(self, name, payload):
        tmp = self.dir / (name + ".tmp")
        tmp.write_bytes(payload)
        os.replace(tmp, self.dir / name)

    def export_day(self, day):
        start, end = _day_bounds(day)
        rows = self.recorder.rows_between(start, end)
        doc = encode_day(day, rows)
        payload = gzip.compress(
            json.dumps(doc, separators=(",", ":")).encode(), 6)
        self._write_atomic(f"{day}.json.gz", payload)
        return len(rows)

    def export_index(self, now):
        days = sorted(p.name[:10] for p in self.dir.glob("*.json.gz"))
        first, last = self.recorder.coverage_all()
        doc = {"v": 1, "generated_at": int(now), "first": first,
               "last": last, "days": days}
        self._write_atomic("index.json", json.dumps(doc).encode())

    def export_missing(self, now=None):
        """Startup: write every recorded day that has no file yet,
        plus today/yesterday (still changing), then the index."""
        now = time.time() if now is None else now
        with self._lock:
            today = _day_name(now)
            yesterday = _day_name(now - 86400)
            have = {p.name[:10] for p in self.dir.glob("*.json.gz")}
            for day in self.recorder.recorded_days():
                if day not in have or day in (today, yesterday):
                    self.export_day(day)
            self._prune(now)
            self.export_index(now)
            self._last_export = now

    def maybe_export(self, now=None):
        """Periodic: refresh today/yesterday + index, at most every
        EXPORT_INTERVAL_S.  Returns True when an export ran."""
        now = time.time() if now is None else now
        if now - self._last_export < EXPORT_INTERVAL_S:
            return False
        with self._lock:
            if now - self._last_export < EXPORT_INTERVAL_S:
                return False
            self.export_day(_day_name(now))
            self.export_day(_day_name(now - 86400))
            self._prune(now)
            self.export_index(now)
            self._last_export = now
            return True

    def _prune(self, now):
        if not self.retention_days:
            return
        cutoff = _day_name(now - self.retention_days * 86400)
        for path in self.dir.glob("*.json.gz"):
            if path.name[:10] < cutoff:
                try:
                    path.unlink()
                except OSError:
                    pass
