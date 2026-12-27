"""Continuous recording of per-channel utilization (1-minute aggregates).

The live view only holds a few minutes in the browser, which cannot answer
"when does it get busy?".  This stores one row per minute, band, channel
and receiver gain in SQLite: the mean and maximum of the per-second
utilization samples seen in that minute.  Channel numbers mean whatever
the band defines (Wi-Fi channel, DECT carrier index, LTE block centre
MHz); the band column keeps them apart, and the gain column keeps apart
samples taken at different receiver gains, whose utilization figures are
not comparable.  Rows recorded before the gain column existed carry
gain = -1 (unknown, in practice the per-band preset of the time).
A year of 13 channels is ~6.8M small rows; the default retention is
400 days.  Completed minutes are batched in memory and committed in
one transaction every 10 minutes (WAL, synchronous=NORMAL, no explicit
fsync); a read-back or clean shutdown flushes everything including the
partial current minute.  A crash therefore loses at most about
10 minutes of aggregates, in exchange for ~0.1 write transactions per
minute instead of one per minute.
"""
import math
import sqlite3
import threading
from pathlib import Path

# Completed minutes are committed in one transaction at most
# this often (read-back and shutdown always flush).
COMMIT_INTERVAL_S = 600


class Recorder:
    def __init__(self, path, channels, retention_days=400):
        self.path = str(path)
        self.channels = list(channels)
        self.retention_s = retention_days * 86400 if retention_days else None
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._create_or_migrate()
        self._conn.commit()
        self._minute = None
        self._acc = {}      # (band, channel, gain) -> [n, sum, max]
        self._flushed = {}  # (band, channel, gain) -> [n, sum] already written
        self._pending = []  # completed-minute rows awaiting batch commit
        self._pending_since = None
        self._pruned_day = None

    _SCHEMA = ("CREATE TABLE IF NOT EXISTS minute_channel ("
               " band TEXT NOT NULL, ts INTEGER NOT NULL, channel INTEGER NOT NULL,"
               " gain INTEGER NOT NULL DEFAULT -1,"
               " n INTEGER NOT NULL, util_sum REAL NOT NULL, util_max REAL NOT NULL,"
               " PRIMARY KEY (band, ts, channel, gain)) WITHOUT ROWID")

    def _backup_before_gain_migration(self):
        backup = Path(self.path + ".pre-gain.bak")
        if backup.exists():
            return
        dest = sqlite3.connect(str(backup))
        try:
            self._conn.backup(dest)
        finally:
            dest.close()

    def _create_or_migrate(self):
        columns = [row[1] for row in
                   self._conn.execute("PRAGMA table_info(minute_channel)")]
        if not columns:
            self._conn.execute(self._SCHEMA)
            return
        if "gain" in columns and "band" in columns:
            return  # current schema; migration is idempotent
        # Older schema (no band and/or no gain): rebuild the table,
        # keeping every row.  Pre-band rows were all the Wi-Fi band;
        # pre-gain rows get gain = -1 (unknown).
        self._backup_before_gain_migration()
        band_expr = "band" if "band" in columns else "'2g4'"
        gain_expr = "gain" if "gain" in columns else "-1"
        self._conn.execute("ALTER TABLE minute_channel RENAME TO minute_channel_old")
        self._conn.execute(self._SCHEMA)
        self._conn.execute(
            "INSERT INTO minute_channel"
            " (band, ts, channel, gain, n, util_sum, util_max)"
            f" SELECT {band_expr}, ts, channel, {gain_expr}, n, util_sum, util_max"
            " FROM minute_channel_old")
        self._conn.execute("DROP TABLE minute_channel_old")

    # -- writing -----------------------------------------------------------
    def add(self, now, utils, band="2g4", channels=None, gain=-1):
        """Add one per-second sample; utils aligns with channels of that band.

        gain is the receiver gain index the sample was taken at; a gain
        change inside a minute splits the minute into separate rows.
        """
        if not isinstance(gain, int) or isinstance(gain, bool):
            gain = -1
        minute = int(now // 60 * 60)
        with self._lock:
            if self._minute is not None and minute != self._minute:
                self._finalize_minute()
                self._acc, self._flushed = {}, {}
            self._minute = minute
            if (self._pending_since is not None
                    and now - self._pending_since >= COMMIT_INTERVAL_S):
                self._write_pending()
            for channel, util in zip(channels or self.channels, utils):
                if util is None or not math.isfinite(util):
                    continue
                acc = self._acc.setdefault((band, channel, gain), [0, 0.0, 0.0])
                acc[0] += 1
                acc[1] += float(util)
                acc[2] = max(acc[2], float(util))
            self._prune(now)

    def _minute_rows(self):
        """Delta rows for the current (possibly partial) minute."""
        rows = []
        for (band, channel, gain), (n, total, peak) in self._acc.items():
            done_n, done_sum = self._flushed.get((band, channel, gain),
                                                 (0, 0.0))
            if n > done_n:
                rows.append((band, self._minute, channel, gain,
                             n - done_n, total - done_sum, peak))
                self._flushed[(band, channel, gain)] = (n, total)
        return rows

    def _finalize_minute(self):
        rows = self._minute_rows()
        if rows:
            if self._pending_since is None:
                self._pending_since = self._minute
            self._pending.extend(rows)

    def _write_rows(self, rows):
        if rows:
            self._conn.executemany(
                "INSERT INTO minute_channel"
                " (band, ts, channel, gain, n, util_sum, util_max)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (band, ts, channel, gain) DO UPDATE SET"
                " n = n + excluded.n, util_sum = util_sum + excluded.util_sum,"
                " util_max = max(util_max, excluded.util_max)", rows)
        self._conn.commit()

    def _write_pending(self):
        rows, self._pending = self._pending, []
        self._pending_since = None
        self._write_rows(rows)

    def _flush(self):
        """Write pending minutes plus the partial current minute.

        Used on read-back and shutdown, preserving the previous
        behaviour that reads always see the latest minute.
        """
        rows, self._pending = self._pending, []
        self._pending_since = None
        rows.extend(self._minute_rows())
        self._write_rows(rows)

    def _prune(self, now):
        if not self.retention_s:
            return
        day = int(now // 86400)
        if day == self._pruned_day:
            return
        self._pruned_day = day
        self._conn.execute("DELETE FROM minute_channel WHERE ts < ?",
                           (int(now - self.retention_s),))
        self._conn.commit()

    def close(self):
        with self._lock:
            self._flush()
            self._conn.close()

    # -- readout -----------------------------------------------------------
    @staticmethod
    def _gain_clause(gain):
        """SQL fragment + params for a gain condition.

        gain is "all"/None (every gain), one gain index, or a list of
        gain indices (e.g. [preset, -1] for preset plus legacy rows).
        """
        if gain is None or gain == "all":
            return "", []
        if isinstance(gain, (list, tuple)):
            marks = ", ".join("?" * len(gain))
            return f" AND gain IN ({marks})", [int(g) for g in gain]
        return " AND gain = ?", [int(gain)]

    def rows_between(self, start, end):
        """All rows in [start, end), sorted for static export."""
        with self._lock:
            self._flush()
            return self._conn.execute(
                "SELECT band, ts, channel, gain, n, util_sum, util_max"
                " FROM minute_channel WHERE ts >= ? AND ts < ?"
                " ORDER BY band, gain, channel, ts",
                (int(start), int(end))).fetchall()

    def recorded_days(self):
        """JST day names (YYYY-MM-DD) that have any rows."""
        with self._lock:
            self._flush()
            return [row[0] for row in self._conn.execute(
                "SELECT DISTINCT date(ts + 32400, 'unixepoch')"
                " FROM minute_channel ORDER BY 1")]

    def coverage_all(self):
        with self._lock:
            self._flush()
            first, last = self._conn.execute(
                "SELECT MIN(ts), MAX(ts) FROM minute_channel").fetchone()
        return first, last

    def coverage(self, band="2g4", gain=None):
        clause, params = self._gain_clause(gain)
        with self._lock:
            self._flush()
            first, last, minutes = self._conn.execute(
                "SELECT MIN(ts), MAX(ts), COUNT(DISTINCT ts) FROM minute_channel"
                " WHERE band = ?" + clause, (band, *params)).fetchone()
        return {"first": first, "last": last, "minutes": minutes or 0}

    def _channels_in(self, start, end, band, gain=None):
        clause, params = self._gain_clause(gain)
        rows = self._conn.execute(
            "SELECT DISTINCT channel FROM minute_channel"
            " WHERE band = ? AND ts >= ? AND ts < ?" + clause +
            " ORDER BY channel",
            (band, start, end, *params)).fetchall()
        return [r[0] for r in rows] or list(self.channels)

    def series(self, start, end, bucket=300, band="2g4", gain=None):
        """Mean/max utilization per bucket; gaps stay absent (no fake zeros)."""
        start, end, bucket = int(start), int(end), max(60, int(bucket))
        clause, params = self._gain_clause(gain)
        with self._lock:
            self._flush()
            channels = self._channels_in(start, end, band, gain)
            rows = self._conn.execute(
                "SELECT ts - ts % ? AS b, channel, SUM(util_sum) / SUM(n),"
                " MAX(util_max), SUM(n) FROM minute_channel"
                " WHERE band = ? AND ts >= ? AND ts < ?" + clause +
                " GROUP BY b, channel ORDER BY b",
                (bucket, band, start, end, *params)).fetchall()
            coverage = self.coverage(band, gain)
        index = {c: i for i, c in enumerate(channels)}
        points = {}
        for b, channel, mean, peak, n in rows:
            point = points.setdefault(b, {"t": b, "util": [None] * len(channels),
                                          "max": [None] * len(channels), "n": 0})
            point["util"][index[channel]] = round(mean, 4)
            point["max"][index[channel]] = round(peak, 4)
            point["n"] = max(point["n"], n)
        return {"band": band, "channels": channels, "bucket": bucket,
                "gain": gain,
                "points": [points[t] for t in sorted(points)], "coverage": coverage}

    def hourly(self, start, end, tz_offset_min=0, band="2g4", gain=None):
        """Mean utilization by local hour of day, over the given span."""
        start, end = int(start), int(end)
        offset = int(tz_offset_min) * 60
        clause, params = self._gain_clause(gain)
        with self._lock:
            self._flush()
            channels = self._channels_in(start, end, band, gain)
            rows = self._conn.execute(
                "SELECT CAST(strftime('%H', ts + ?, 'unixepoch') AS INTEGER) AS h,"
                " channel, SUM(util_sum) / SUM(n), MAX(util_max),"
                " COUNT(DISTINCT date(ts + ?, 'unixepoch'))"
                " FROM minute_channel WHERE band = ? AND ts >= ? AND ts < ?" +
                clause + " GROUP BY h, channel ORDER BY h",
                (offset, offset, band, start, end, *params)).fetchall()
            coverage = self.coverage(band, gain)
        index = {c: i for i, c in enumerate(channels)}
        hours = [{"hour": h, "util": [None] * len(channels),
                  "max": [None] * len(channels), "days": 0} for h in range(24)]
        for h, channel, mean, peak, days in rows:
            hours[h]["util"][index[channel]] = round(mean, 4)
            hours[h]["max"][index[channel]] = round(peak, 4)
            hours[h]["days"] = max(hours[h]["days"], days)
        return {"band": band, "channels": channels, "gain": gain,
                "hours": hours, "coverage": coverage}
