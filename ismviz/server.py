"""Capture loop and the local web UI (HTTP + server-sent events)."""
import csv
import ipaddress
import json
import math
import queue
import re
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from pathlib import Path

import numpy as np

from .analyzer import ANALOG_BANDWIDTH_MHZ, BANDS, Analyzer, Band, tune_plan
from .espsdr import EspSdr, SdrError

STATIC = Path(__file__).parent / "static"

# Command model: the Logger holds command by default and round-robins all
# bands, recording each.  A human or an investigating agent takes command
# (force) to hold one band; on release, disconnect, or 10 minutes without
# operation the Logger takes command back and resumes the patrol.  Everyone
# else watches the same realtime stream read-only.
LOGGER_ID = "logger"
LOGGER_NAME = "Logger (巡回記録)"
# lte_b40 is not allocated in Japan, so it stays manual-only.
ROUND_ROBIN_BANDS = ("2g4", "dect", "lte_b41", "lte_b1", "lte_b1_ul",
                     "lte_b3", "lte_b3_ul", "lte_b8", "lte_b8_ul", "lte_b42")
# Per-band preset gain, applied on every band change unless the same change
# sets a gain explicitly.  Night-survey values (2026-12-25,
# docs/band-survey-2026-12-25.md) re-judged 2026-12-26 from ~12 h of
# gain-interleaved recording (morning/daytime occupancy per gain) plus
# 15 s/gain level checks: 2g4 occupancy explodes at 30, DECT is flat
# 15-35, B1/B3 DL channels saturate at 40 and empty channels jump at 50
# (noise/image threshold crossing), B1 UL at 55 is crystal-spur dominated,
# B3 UL flattens 40->50.  B41/B8/B8 UL/B42 showed no structured signal
# (uniform noise-like rise); their 40/50 presets are placeholders pending
# the band-probation judgement, not measured optima.
BAND_GAIN = {"2g4": 20, "dect": 25, "lte_b40": 40, "lte_b41": 40,
             "lte_b1": 35, "lte_b1_ul": 40, "lte_b3": 35, "lte_b3_ul": 40,
             "lte_b8": 50, "lte_b8_ul": 50, "lte_b42": 50, "5g": 20}

# Display normalization: with gain interleaving (below) the signal
# traces jump by the gain step every second while the floor stays put
# (it is a digital floor, measured gain-invariant 2026-12-26), so the
# waterfall/spectrum flicker.  The SSE display values therefore shift
# the signal traces (now/avg/max) back to the band's preset gain:
# subtract (gain - preset) * GAIN_DB_PER_INDEX[band].  The floor and
# threshold traces are NOT shifted: they are already gain-invariant,
# and shifting them would cancel the correction in the floor-relative
# waterfall colour scale.  Occupancy/utilization numbers and the
# recording stay raw; ?normalize=0 on /events returns raw levels.
# Coefficients measured 2026-12-26 from signal peaks (2g4: 9.2-10.0 dB
# per 10 indices, dect: 6.2-7.3) and 2026-12-27 from per-gain raw
# traces: the LTE bands are not one coefficient -- the step below
# preset gain is much smaller than above it (b1 ~0.52 then ~0.82,
# b3 ~0.42 then ~0.80), so a uniform 0.8 overstates the low-gain
# phase by ~3 dB.  Values are therefore (below-preset, above-preset)
# dB per index, anchored at the preset gain; bands without a
# measurement keep the provisional uniform 0.8.
GAIN_DB_PER_INDEX = {band: (0.8, 0.8) for band in BANDS}
GAIN_DB_PER_INDEX.update({
    "2g4": (0.95, 0.95), "dect": (0.67, 0.67),
    "lte_b1": (0.52, 0.82), "lte_b3": (0.42, 0.80),
    "lte_b3_ul": (0.67, 0.67), "lte_b41": (0.77, 0.77),
})
# After a gain switch, looks are kept out of the recording this long
# (step response measured clean, but the first looks may still carry
# the switch transient; display statistics are per-gain and unaffected).
GAIN_SETTLE_EXCLUDE_S = 0.5
DEFAULT_INTERLEAVE_S = 1.0

def display_offset_db(band, gain):
    """dB to subtract from signal traces to show preset-gain levels."""
    preset = BAND_GAIN.get(band)
    if preset is None or not isinstance(gain, (int, float)) \
            or isinstance(gain, bool):
        return 0.0
    below, above = GAIN_DB_PER_INDEX.get(band, (0.8, 0.8))
    return (gain - preset) * (below if gain < preset else above)

def normalize_display(message):
    """Copy of an SSE message with signal traces at preset-gain level."""
    config = message.get("config") or {}
    offset = config.get("display_offset_db") or 0.0
    if not offset:
        return message
    out = dict(message)
    for key in ("now_db", "avg_db", "max_db"):
        if isinstance(message.get(key), list):
            out[key] = [None if v is None else round(v - offset, 1)
                        for v in message[key]]
    return out

# Gain-composite display: normalization alone cannot fix the
# interleave artifact, because SNR itself changes with gain -- the
# signal peaks line up after the offset shift, but the noise
# background moves the other way (the digital floor is fixed, so a
# low-gain row's background rises after normalization), the
# waterfall texture alternates every second, and occupancy jumps
# with the gain.  The default display therefore composites the
# per-gain statistics (each gain keeps its own analyzer; the
# outgoing gain's stats are snapshotted at each switch).
#
# The combination rule must not depend on which gain is current:
# an earlier rule let the current gain's fresh value overwrite
# signal bins, so a held peak seen at one gain was overwritten by
# another gain's background-ish max (raw just above the gate) and
# the max trace, the spectrum axis and the waterfall oscillated
# with the interleave period, on top of the 3-4 dB spread the
# provisional normalization coefficients leave between gains.
# Now, per bin, candidates are the gains whose raw value is
# finite and unsaturated (raw < COMPOSITE_SATURATION_DB):
#   signal candidates: now/max take their maximum, avg their
#     median.  A burst seen by only one gain still shows at full
#     level in now/max (it is the only candidate); a persistent
#     signal picks the same candidate in every phase, so nothing
#     steps at a switch.  The candidate gate for the peak traces
#     (now/max) is floor+14 dB, not floor+margin: measured
#     2026-12-27, the raw noise peak itself sits at floor+7..11
#     (now) and floor+9..11 (60 s max-hold) in quiet bands, so a
#     floor+8 gate classifies most background bins as signal and
#     the maximum normalized candidate is then the low gain's
#     noise peak inflated by its offset.  A signal at the
#     floor+margin threshold still clears floor+14 at the highest
#     gain (raw SNR = margin + offset), so sensitivity is kept
#     where the SNR actually is.  The avg trace keeps the
#     floor+margin gate; its noise sits at the floor.
#   no signal candidate: background from the highest unsaturated
#     gain, whose normalized background is the lowest and the same
#     in every phase.
#   no unsaturated candidate (saturated at every gain, or no
#     data): the bin stops updating and keeps the previous
#     composite value instead of being overwritten by a clipped
#     reading; with no previous value the lowest gain's reading
#     (least clipped) seeds it.
# floor/threshold, occupancy, channel util and the avg trace are
# additionally smoothed across publishes (EMA over a few
# interleave cycles): their per-gain medians change source as
# snapshots refresh, and unsmoothed that is a step each cycle.
# The composite max may fall no faster than the analyzer's own
# hold decay, so a candidate leaving the set cannot cliff-drop it.
# The raw current-gain fields ride along in message["raw"] and
# /events?composite=0 (or ?normalize=0) streams them instead, with
# the plain offset normalization applied as before.  Recording (DB
# and waterfall rows) always uses the raw per-gain values.
COMPOSITE_SATURATION_DB = -3.0
# EMA time constants, in interleave cycles (period x gain count).
COMPOSITE_SMOOTH_CYCLES = 2.0     # floor / occupancy / channel util
COMPOSITE_AVG_SMOOTH_CYCLES = 1.0
# Matches analyzer.MAX_DECAY_DB_PER_S: the fastest legitimate fall
# of a held peak once its hold expires.
COMPOSITE_MAX_FALL_DB_PER_S = 1.0
# Peak-trace candidate gate above the floor (see above).
COMPOSITE_PEAK_GATE_DB = 14.0

def _composite_trace(entries, key, floor_db, margin_db, band,
                     previous=None, background_gain=None):
    """Phase-independent HDR composite of one trace.

    entries is [(gain, stats, is_current)]; is_current is accepted
    for the caller's bookkeeping but deliberately unused: which
    gain happens to be live must not change the result.
    """
    cells = len(floor_db)
    out = np.full(cells, np.nan)
    prepared = []
    for gain, stats, _is_current in entries:
        raw = np.asarray(stats[key], dtype=float)
        if len(raw) == cells:
            prepared.append((gain, raw))
    if not prepared:
        if previous is not None:
            out[:] = previous
        return out
    gains = np.array([gain for gain, _ in prepared], dtype=float)
    raw = np.array([values for _, values in prepared])
    normalized = raw - np.array(
        [display_offset_db(band, gain) for gain, _ in prepared])[:, None]
    unsaturated = np.isfinite(raw) & (raw < COMPOSITE_SATURATION_DB)
    gate_db = margin_db if key == "avg_db" else max(
        margin_db + 6.0, COMPOSITE_PEAK_GATE_DB)
    gated = unsaturated & (raw > (floor_db + gate_db)[None, :])
    has_gated = gated.any(axis=0)
    if has_gated.any():
        candidates = np.where(gated, normalized, np.nan)
        combine = np.nanmedian if key == "avg_db" else np.nanmax
        with np.errstate(all="ignore"):
            out[has_gated] = combine(candidates[:, has_gated], axis=0)
    # Background: highest unsaturated gain, same in every phase.
    # During the first segment of a visit only one gain has data;
    # its background is still shown at the highest interleave
    # gain's offset (background_gain) so the trace does not step
    # when the first snapshot arrives and compositing proper
    # begins.
    for index in np.argsort(-gains):
        fill = ~np.isfinite(out) & unsaturated[index]
        if background_gain is not None and len(prepared) == 1:
            out[fill] = raw[index][fill] \
                - display_offset_db(band, background_gain)
        else:
            out[fill] = normalized[index][fill]
    # Saturated at every gain (or no data): stop updating the bin
    # and keep the previous composite value rather than overwrite
    # it with a clipped reading from whichever gain is current.
    if previous is not None:
        hold = ~np.isfinite(out) & np.isfinite(previous)
        out[hold] = previous[hold]
    # Seed a never-seen saturated bin from the lowest gain, whose
    # reading is the least clipped.
    for index in np.argsort(gains):
        fill = ~np.isfinite(out) & np.isfinite(raw[index])
        out[fill] = normalized[index][fill]
    return out

def _ema(previous, target, alpha):
    """Exponential smoothing that keeps unknown visibly unknown:
    a bin with no previous value takes the target, a bin whose
    target vanished holds its previous value."""
    if previous is None or alpha >= 1.0:
        return np.array(target, dtype=float)
    out = np.array(previous, dtype=float)
    both = np.isfinite(previous) & np.isfinite(target)
    out[both] = previous[both] + alpha * (target[both] - previous[both])
    fresh = ~np.isfinite(previous) & np.isfinite(target)
    out[fresh] = target[fresh]
    return out

def composite_stats(entries, band, margin_db, state=None,
                    now_mono=None, period_s=1.0, gains_key=None):
    """Composite display stats from [(gain, stats, is_current)].

    Returns a stats-shaped dict (numpy arrays plus channels/recent
    lists) at preset-gain level, or None with fewer than two gains.
    With a state dict (kept by the caller across publishes of one
    interleave visit) saturated bins hold their previous value,
    floor/occupancy/avg are EMA-smoothed and the max trace falls
    at most COMPOSITE_MAX_FALL_DB_PER_S; the state resets itself
    when band, gain set, cell count or freshness no longer match.
    Without state the result is a pure function of the entries and
    is identical whichever gain is marked current.
    """
    entries = [(g, s, c) for g, s, c in entries if s is not None]
    if not entries or (len({g for g, _, _ in entries}) < 2
                       and not (gains_key and len(gains_key) > 1)):
        return None
    floors = np.array([np.asarray(s["floor_db"], dtype=float)
                       for _, s, _ in entries])
    cells = floors.shape[1]
    cycle_s = max(float(period_s), 0.05) * max(
        len(gains_key) if gains_key is not None else len(entries), 1)
    previous, dt = None, 0.0
    if state is not None:
        key = (band, tuple(gains_key) if gains_key is not None
               else tuple(sorted({g for g, _, _ in entries})), cells)
        stale = (now_mono is not None and state.get("at") is not None
                 and now_mono - state["at"]
                 > max(30.0, 10.0 * cycle_s))
        if state.get("key") != key or stale:
            state.clear()
            state["key"] = key
        else:
            previous = state.get("previous")
            if now_mono is not None and state.get("at") is not None:
                dt = min(max(now_mono - state["at"], 0.0), 30.0)
    def alpha(cycles):
        if previous is None or dt <= 0.0:
            return 1.0
        return 1.0 - math.exp(-dt / (cycles * cycle_s))
    with np.errstate(all="ignore"):
        floor_target = np.nanmedian(floors, axis=0)
        occupancy_target = np.nanmedian(
            np.array([np.asarray(s["occupancy"], dtype=float)
                      for _, s, _ in entries]), axis=0)
    floor_db = _ema(previous["floor_db"] if previous else None,
                    floor_target, alpha(COMPOSITE_SMOOTH_CYCLES))
    occupancy = _ema(previous["occupancy"] if previous else None,
                     occupancy_target, alpha(COMPOSITE_SMOOTH_CYCLES))
    result = {
        "floor_db": floor_db,
        "threshold_db": floor_db + margin_db,
        "occupancy": occupancy,
    }
    for key in ("now_db", "avg_db", "max_db"):
        result[key] = _composite_trace(
            entries, key, floor_db, margin_db, band,
            previous[key] if previous else None,
            background_gain=(max(gains_key) if gains_key else None))
    if previous is not None and dt > 0.0:
        # Held peaks decay; they do not cliff-drop when a snapshot
        # refreshes or leaves the candidate set.
        floor_value = previous["max_db"] \
            - COMPOSITE_MAX_FALL_DB_PER_S * dt
        lift = np.isfinite(result["max_db"]) \
            & np.isfinite(floor_value) \
            & (result["max_db"] < floor_value)
        result["max_db"][lift] = floor_value[lift]
        result["avg_db"] = _ema(previous["avg_db"], result["avg_db"],
                                alpha(COMPOSITE_AVG_SMOOTH_CYCLES))
    # Channel util / recent: median across gains per channel,
    # smoothed like occupancy so the labels do not step per cycle.
    channels, recent = [], []
    base = next(s for _, s, c in entries if c)
    prev_channels = previous["channels"] if previous else []
    prev_recent = previous["recent"] if previous else []
    smooth = alpha(COMPOSITE_SMOOTH_CYCLES)
    for i, (number, center, _util) in enumerate(base["channels"]):
        utils = [s["channels"][i][2] for _, s, _ in entries
                 if i < len(s["channels"])
                 and s["channels"][i][2] is not None]
        util = float(np.median(utils)) if utils else None
        if util is not None and i < len(prev_channels) \
                and prev_channels[i][2] is not None and smooth < 1.0:
            util = prev_channels[i][2] \
                + smooth * (util - prev_channels[i][2])
        elif util is None and i < len(prev_channels):
            util = prev_channels[i][2]
        channels.append((number, center, util))
        recents = [s["recent"][i] for _, s, _ in entries
                   if i < len(s.get("recent") or [])
                   and s["recent"][i] is not None]
        value = float(np.median(recents)) if recents else None
        if value is not None and i < len(prev_recent) \
                and prev_recent[i] is not None and smooth < 1.0:
            value = prev_recent[i] + smooth * (value - prev_recent[i])
        elif value is None and i < len(prev_recent):
            value = prev_recent[i]
        recent.append(value)
    result["channels"] = channels
    result["recent"] = recent
    result["looks"] = base.get("looks", 0)
    if state is not None:
        state["previous"] = {
            key: (np.array(result[key], dtype=float)
                  if key in ("now_db", "avg_db", "max_db",
                             "floor_db", "occupancy")
                  else list(result[key]))
            for key in ("now_db", "avg_db", "max_db", "floor_db",
                        "occupancy", "channels", "recent")}
        state["at"] = now_mono
    return result

def select_display(message, normalize=True, composite=True):
    """Pick composite or raw fields for one SSE subscriber.

    The published message carries composite fields at top level and
    the raw current-gain fields under "raw" while interleaving.
    Composite values are already at preset-gain level; raw values
    get the plain offset normalization unless normalize is off.
    Asking for raw levels (normalize=0) also disables compositing.
    """
    if not message or "raw" not in message:
        return normalize_display(message) if normalize and message \
            else message
    out = dict(message)
    raw = out.pop("raw")
    if composite and normalize:
        return out
    out.update(raw)
    return normalize_display(out) if normalize else out

# The Logger patrol sequence is file-defined (data/patrol.json by
# default, --patrol-file to change) so bands, gain rotation and dwell
# can be edited without a restart: the file's mtime is checked at
# every patrol step and reloaded when it changes.
#   {"sequence": [{"band": "2g4", "gains": [10, 20, 30], "dwell": 60,
#                  "interleave": 1.0},
#                 {"band": "dect", "gain": 25}, ...]}
# "gains" rotate one per visit (the next visit to that entry uses the
# next gain); "gain" is the single-gain shorthand; "dwell" is seconds
# per visit.  With "interleave": seconds, the gains instead cycle
# inside the visit (1 s per gain x 3 gains = 3 s period), each gain
# keeping its own analyzer state and its own recording rows.  The
# right gain per band is not settled yet, so the built-in default
# interleaves preset-10 / preset / preset+10 (clamped to 5..55)
# around each band's preset.  A missing file means the built-in
# default; an invalid file is ignored in favour of the default (with
# a log warning) so a typo never stops the recording.
# Wideband survey: besides the main patrol bands, the whole
# 0.9-3.6 GHz range is swept once an hour at lower priority, tiling
# the trustworthy sensitivity window (-14..+3 MHz around each tuning,
# 17 MHz per segment, ~159 segments at 2 s each = ~5.3 min).  It
# interrupts between main-band visits, never inside one, and does not
# run while an operator holds command.  Survey rows land in the
# waterfall row recording as band "survey" on the full scan-range
# frequency axis (0.5 MHz cells, unobserved cells NaN); they are not
# put in the minute-occupancy DB, which has no channel definition
# for them.
SURVEY_WINDOW = (-14.0, 3.0)
DEFAULT_SURVEY = {"scan": [900, 3600], "dwell_per_segment": 2.0,
                  "every_minutes": 60, "gain": 40}

def survey_centers(lo, hi):
    """Tuning centres whose sensitivity windows tile [lo, hi] MHz."""
    return tune_plan(lo, hi, 44.0, SURVEY_WINDOW)

def default_patrol_sequence(dwell=60):
    sequence = []
    for band in ROUND_ROBIN_BANDS:
        preset = BAND_GAIN[band]
        gains = []
        for gain in (preset - 10, preset, preset + 10):
            gain = min(55, max(5, gain))
            if gain not in gains:
                gains.append(gain)
        sequence.append({"band": band, "gains": gains, "dwell": dwell,
                         "interleave": DEFAULT_INTERLEAVE_S})
    sequence.append(dict(DEFAULT_SURVEY))
    return sequence

def _parse_survey_entry(entry):
    """Normalized survey entry, or None when invalid (entry skipped)."""
    scan = entry.get("scan")
    if not (isinstance(scan, list) and len(scan) == 2 and all(
            isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v) for v in scan)):
        return None
    lo, hi = float(scan[0]), float(scan[1])
    if not (100.0 <= lo < hi <= 6000.0):
        return None
    dwell = entry.get("dwell_per_segment", 2.0)
    if not (isinstance(dwell, (int, float)) and not isinstance(dwell, bool)
            and math.isfinite(dwell) and 0.5 <= dwell <= 60):
        return None
    every = entry.get("every_minutes", 60)
    if not (isinstance(every, (int, float)) and not isinstance(every, bool)
            and math.isfinite(every) and 1 <= every <= 1440):
        return None
    gain = entry.get("gain", 40)
    if not (isinstance(gain, int) and not isinstance(gain, bool)
            and 0 <= gain <= 81):
        return None
    return {"scan": [lo, hi], "dwell_per_segment": float(dwell),
            "every_minutes": every, "gain": gain}

def parse_patrol(doc, default_dwell=60):
    """Validate a patrol document; normalized sequence or None."""
    if not isinstance(doc, dict) or not isinstance(doc.get("sequence"), list):
        return None
    entries = doc["sequence"]
    if not 1 <= len(entries) <= 64:
        return None
    sequence = []
    for entry in entries:
        if isinstance(entry, dict) and "scan" in entry:
            # A bad survey entry is skipped, never fatal: the main
            # patrol must keep recording whatever the survey says.
            survey = _parse_survey_entry(entry)
            if survey is not None:
                sequence.append(survey)
            continue
        if not isinstance(entry, dict) or entry.get("band") not in BANDS:
            return None
        gains = entry.get("gains")
        if gains is None and "gain" in entry:
            gains = [entry["gain"]]
        if not (isinstance(gains, list) and 1 <= len(gains) <= 16 and all(
                isinstance(g, int) and not isinstance(g, bool)
                and 0 <= g <= 81 for g in gains)):
            return None
        dwell = entry.get("dwell", default_dwell)
        if not (isinstance(dwell, (int, float))
                and not isinstance(dwell, bool) and 10 <= dwell <= 3600):
            return None
        interleave = entry.get("interleave")
        if interleave is not None and not (
                isinstance(interleave, (int, float))
                and not isinstance(interleave, bool)
                and math.isfinite(interleave)
                and 0.2 <= interleave <= 3600):
            return None
        sequence.append({"band": entry["band"], "gains": list(gains),
                         "dwell": dwell,
                         "interleave": (float(interleave)
                                        if interleave is not None else None)})
    if not any("band" in entry for entry in sequence):
        return None
    return sequence

class PatrolSource:
    """Patrol sequence from a JSON file, reloaded on mtime change."""

    def __init__(self, path, default_dwell=60):
        self.path = Path(path) if path else None
        self.default_dwell = default_dwell
        self.sequence = default_patrol_sequence(default_dwell)
        self._mtime = object()  # sentinel: nothing read yet
        self.check()

    def check(self):
        """Reload if the file changed; True when the sequence changed."""
        try:
            mtime = self.path.stat().st_mtime if self.path else None
        except OSError:
            mtime = None
        if mtime == self._mtime:
            return False
        self._mtime = mtime
        if mtime is None:
            self.sequence = default_patrol_sequence(self.default_dwell)
            return True
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
            sequence = parse_patrol(doc, self.default_dwell)
            if sequence is None:
                raise ValueError("invalid patrol sequence")
            self.sequence = sequence
        except (OSError, ValueError) as exc:
            print(f"patrol file {self.path}: {exc}; using built-in default",
                  flush=True)
            self.sequence = default_patrol_sequence(self.default_dwell)
        return True

_PRIVATE_NETS = tuple(ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "100.64.0.0/10", "169.254.0.0/16", "::1/128", "fc00::/7", "fe80::/10"))


def _host_allowed(header, port):
    """Allow loopback/private-IP/local names only (DNS-rebinding guard).

    A public name resolving to this host is refused; typing a private
    address, a .local name or a tailnet .ts.net name is allowed.
    """
    if not header:
        return False
    host = header.strip().lower()
    given_port = None
    if host.startswith("["):
        host, _, rest = host[1:].partition("]")
        if rest.startswith(":"):
            given_port = rest[1:]
    elif host.count(":") == 1:
        host, _, given_port = host.partition(":")
    if given_port not in (None, "", str(port)):
        return False
    if host == "localhost" or host.endswith((".local", ".ts.net")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(ip.version == net.version and ip in net for net in _PRIVATE_NETS)


# Frequency-domain marker profiles, drawn over the spectrum / occupancy /
# waterfall charts.  A profile is a list of elements:
#   {"type": "channels", "band": "2g4"|"dect"|...|"*", "select": [1,6,11]|"all"}
#       bracket per channel of that band ("*" = every non-Wi-Fi band)
#   {"type": "bracket", "lo": MHz, "hi": MHz, "label": str, "color": opt}  ("dash": true = dashed bracket)
#   {"type": "tick", "mhz": MHz, "label": str, "color": opt}
#   {"type": "ticks", "items": [{"mhz":..,"label":..}, ...], "color": opt}
# color is "#rrggbb" or a theme token: s1, s2, s3, ink2.
# Marker groups live server-side (data/markers.json) so every viewer shares
# the definitions; each browser keeps its own enable/disable + priority
# order.  A group may carry "enabled": false as its default state, for
# markers only wanted on specific occasions.
def _ble_mhz(channel):
    # BLE channel numbering is not a plain 2 MHz ladder: the three
    # advertising channels sit at 2402/2426/2480 MHz and the data
    # channels 0-36 fill 2404-2478 MHz in 2 MHz steps, skipping
    # the advertising slots.
    if channel == 37:
        return 2402
    if channel == 38:
        return 2426
    if channel == 39:
        return 2480
    return 2404 + 2 * channel + (2 if channel >= 11 else 0)

def _ble_ticks(channels):
    return [{"mhz": _ble_mhz(k), "label": f"BLE{k}"} for k in channels]

# Japanese carrier allocations for the LTE bands this monitor can tune,
# as brackets labelled carrier+direction (DCM docomo, KDD KDDI/au,
# SBM SoftBank, RKT Rakuten; \u2193 downlink, \u2191 uplink, no arrow = TDD).
# B3 1860-1880 is docomo in the Tokyo/Nagoya/Osaka area and Rakuten
# elsewhere.  In B40, only 2330-2370 is assigned to mobile in Japan.
_CARRIER_COLORS = {"DCM": "#e60012", "KDD": "#f39800", "SBM": "#8a8d93",
                   "RKT": "#ff4da6", "UQ": "#00a0e9", "WCP": "#8a8d93",
                   "BWA": "#7ac74f"}
def _alloc(lo, hi, carrier, direction):
    return {"type": "bracket", "lo": lo, "hi": hi,
            "label": carrier + direction, "color": _CARRIER_COLORS[carrier.split("/")[0]]}

LTE_ALLOCATIONS = [
    # Band 8 (SoftBank only)
    _alloc(900, 915, "SBM", "\u2191"), _alloc(945, 960, "SBM", "\u2193"),
    # Band 3
    _alloc(1710, 1730, "KDD", "\u2191"), _alloc(1730, 1750, "RKT", "\u2191"),
    _alloc(1750, 1765, "SBM", "\u2191"), _alloc(1765, 1785, "DCM/RKT", "\u2191"),
    _alloc(1805, 1825, "KDD", "\u2193"), _alloc(1825, 1845, "RKT", "\u2193"),
    _alloc(1845, 1860, "SBM", "\u2193"), _alloc(1860, 1880, "DCM/RKT", "\u2193"),
    # Band 1
    _alloc(1920, 1940, "KDD", "\u2191"), _alloc(1940, 1960, "DCM", "\u2191"),
    _alloc(1960, 1980, "SBM", "\u2191"),
    _alloc(2110, 2130, "KDD", "\u2193"), _alloc(2130, 2150, "DCM", "\u2193"),
    _alloc(2150, 2170, "SBM", "\u2193"),
    # Band 41 TDD (AXGP / regional BWA / WiMAX)
    _alloc(2545, 2575, "WCP", ""), _alloc(2575, 2595, "BWA", ""),
    _alloc(2595, 2645, "UQ", ""),
    # Band 42 TDD
    _alloc(3400, 3440, "SBM", ""), _alloc(3440, 3520, "DCM", ""),
    _alloc(3520, 3560, "KDD", ""), _alloc(3560, 3600, "SBM", ""),
]

# Satellite direct-to-cell (NTN, Starlink Direct) reservations: the
# lowest 5 MHz of each carrier B1 allocation.  docomo keeps the
# terrestrial carrier at 15 MHz so 2130-2135 / 1940-1945 stay clear
# (observed as a ~9 dB notch); KDDI and SoftBank run
# terrestrial 20 MHz overlapping the NTN slice (uplink RB-restricted).
# Drawn dashed in a light tint of the carrier colour.
_NTN_COLORS = {"DCM": "#ff7a85", "KDD": "#ffc266", "SBM": "#c9ccd1"}
def _ntn(lo, hi, carrier, direction):
    return {"type": "bracket", "lo": lo, "hi": hi, "dash": True,
            "label": carrier + " NTN" + direction,
            "color": _NTN_COLORS[carrier]}

NTN_ALLOCATIONS = [
    _ntn(1920, 1925, "KDD", "↑"), _ntn(2110, 2115, "KDD", "↓"),
    _ntn(1940, 1945, "DCM", "↑"), _ntn(2130, 2135, "DCM", "↓"),
    _ntn(1975, 1980, "SBM", "↑"), _ntn(2165, 2170, "SBM", "↓"),
]

DEFAULT_MARKERS = {"groups": [
    {"name": "Wi-Fi ch1/6/11", "elements": [
        {"type": "channels", "band": "2g4", "select": [1, 6, 11]}]},
    {"name": "BLE広告37/38/39", "elements": [
        {"type": "ticks", "items": _ble_ticks([37, 38, 39])}]},
    {"name": "DECTキャリア", "elements": [
        {"type": "channels", "band": "dect", "select": "all"}]},
    {"name": "LTE割当 (事業者・方向)", "elements": list(LTE_ALLOCATIONS)},
    {"name": "衛星ダイレクト (NTN)", "elements": list(NTN_ALLOCATIONS)},
    # Occasional-use groups: default off, listed last.
    {"name": "Wi-Fi全チャネル", "enabled": False, "elements": [
        {"type": "channels", "band": "2g4", "select": "all"}]},
    {"name": "BLE全チャネル", "enabled": False, "elements": [
        {"type": "ticks", "items": _ble_ticks(range(40))}]},
    {"name": "DECT帯域", "enabled": False, "elements": [
        {"type": "bracket", "lo": 1893.65, "hi": 1906.35, "label": "DECT帯"}]},
]}

def _valid_color(value):
    return value is None or value in ("s1", "s2", "s3", "ink2") or (
        isinstance(value, str) and len(value) == 7 and value[0] == "#"
        and all(c in "0123456789abcdefABCDEF" for c in value[1:]))

def _valid_number(value):
    return isinstance(value, (int, float)) and math.isfinite(value) and 0 < value < 100000

def normalize_markers(doc):
    """Accept the legacy {"profiles": [...]} shape as all-enabled groups."""
    if isinstance(doc, dict) and isinstance(doc.get("profiles"), list) \
            and "groups" not in doc:
        return {"groups": [{"name": p.get("name"), "elements": p.get("elements"),
                            "enabled": bool(p.get("elements"))}
                           for p in doc["profiles"] if isinstance(p, dict)]}
    return doc

def validate_markers(doc):
    doc = normalize_markers(doc)
    if not isinstance(doc, dict) or not isinstance(doc.get("groups"), list):
        return False
    groups = doc["groups"]
    if not 1 <= len(groups) <= 32:
        return False
    names = set()
    for group in groups:
        if not isinstance(group, dict):
            return False
        if "enabled" in group and not isinstance(group["enabled"], bool):
            return False
        name, elements = group.get("name"), group.get("elements")
        if not isinstance(name, str) or not 1 <= len(name) <= 40 or name in names:
            return False
        names.add(name)
        if not isinstance(elements, list) or len(elements) > 200:
            return False
        for el in elements:
            if not isinstance(el, dict) or not _valid_color(el.get("color")):
                return False
            label = el.get("label")
            if label is not None and not (isinstance(label, str) and len(label) <= 24):
                return False
            if "dash" in el and not isinstance(el["dash"], bool):
                return False
            kind = el.get("type")
            if kind == "channels":
                select = el.get("select")
                if not isinstance(el.get("band"), str):
                    return False
                if select != "all" and not (
                        isinstance(select, list) and len(select) <= 64
                        and all(isinstance(n, int) for n in select)):
                    return False
            elif kind == "bracket":
                if not (_valid_number(el.get("lo")) and _valid_number(el.get("hi"))
                        and el["lo"] < el["hi"]):
                    return False
            elif kind == "tick":
                if not _valid_number(el.get("mhz")):
                    return False
            elif kind == "ticks":
                items = el.get("items")
                if not isinstance(items, list) or len(items) > 128 or not all(
                        isinstance(it, dict) and _valid_number(it.get("mhz"))
                        and isinstance(it.get("label", ""), str)
                        and len(it.get("label", "")) <= 24 for it in items):
                    return False
            else:
                return False
    return True

class MarkerStore:
    """Marker groups persisted as JSON; defaults until first save."""

    def __init__(self, path):
        self.path = Path(path) if path else None
        self.doc = DEFAULT_MARKERS
        if self.path is not None and self.path.exists():
            try:
                doc = json.loads(self.path.read_text(encoding="utf-8"))
                if validate_markers(doc):
                    self.doc = normalize_markers(doc)
            except (OSError, ValueError):
                pass  # a broken file must not stop the monitor

    def save(self, doc):
        if not validate_markers(doc):
            return False
        doc = normalize_markers(doc)
        self.doc = doc
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1),
                           encoding="utf-8")
            tmp.replace(self.path)
        return True


def _clean(values, digits):
    return [None if not math.isfinite(v) else round(float(v), digits) for v in values]


class Engine(threading.Thread):
    def __init__(self, connect, band="2g4", rate=80_000_000, samples=512, gain="mid",
                 window_s=30.0, margin_db=8.0, log_path=None, simulated=False, mask_mhz=None, mode="auto",
                 dwell=None, recorder=None, rr_dwell_s=60.0,
                 patrol_path="data/patrol.json", waterfall_log=None,
                 history_exporter=None):
        super().__init__(daemon=True)
        self.connect = connect
        self.analyzer = Analyzer(BANDS[band], rate, window_s=window_s, margin_db=margin_db,
                                 mask_mhz=mask_mhz or ())
        self.auto_mask = mask_mhz is None
        self.analyzer.wanted_dwell = dwell
        self.mode, self.active_mode = mode, "cap"
        self.band_name = band
        self.home_band = band
        self.clients = 0
        self.rr_dwell_s = rr_dwell_s
        # Patrol sequence (file-defined); rr_dwell_s > 0 enables the
        # patrol and supplies the dwell for entries that omit it.
        self.patrol_source = (PatrolSource(
            patrol_path,
            default_dwell=int(rr_dwell_s) if rr_dwell_s > 0 else 60)
            if rr_dwell_s > 0 else None)
        self.patrol_index = 0
        self._gain_counters = ([0] * len(self.patrol_source.sequence)
                                if self.patrol_source else [])
        self._patrol_started = False
        # Per-(band, gain) analyzer cache for gain interleaving: each
        # gain keeps its own statistics window, swapped in on switch
        # instead of reset.  Only the current band's entries are kept.
        self._analyzers = {}
        self._analyzer_key = None
        # Last stats snapshot per (band, gain), taken when a gain
        # segment ends, for the composite display (see
        # composite_stats), with the monotonic time it was taken so
        # stale snapshots can be expired instead of mixed into a
        # later visit.  Display only; recording never reads it.
        self._gain_stats = {}
        self._gain_stats_at = {}
        # Composite display state (held saturated bins, smoothing)
        # for the current interleave visit; cleared whenever the
        # interleave stops so a manual hold, survey or reset cannot
        # resurrect pre-stop values on resume.
        self._composite_state = {}
        self._interleave = None  # {entry, gains, period, index, next_at}
        self._survey = None      # active survey state, see _start_survey
        self._survey_last_start = {}  # (lo, hi) -> monotonic start time
        self._survey_next_index = None  # patrol entry after the survey
        self._gain_since = time.monotonic()
        self._segment_since_wall = time.time()
        self._band_since_wall = time.time()
        self._patrol_resume = False
        self._chip = None
        self.band_since = time.monotonic()
        # Who holds command: "logger" (round-robin patrol), "operator"
        # (a human/agent holding one band), or "free" (patrol disabled).
        self.command = "logger" if rr_dwell_s > 0 else "free"
        self.controller_id = None
        self.controller_name = None
        self.hold_until = 0.0  # operator command expires back to the Logger
        self.samples = samples
        self.gain = gain
        self.gain_range = None
        self.log_path = log_path
        self.recorder = recorder
        self.waterfall_log = waterfall_log
        self.history_exporter = history_exporter
        self.simulated = simulated
        self.status = {"state": "connecting", "message": ""}
        self.changes = queue.Queue()
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.latest = None
        self.seq = 0
        self.updated = threading.Condition(self.lock)

    # -- control -----------------------------------------------------------
    def request(self, change, client_id=None, name=None, force=False,
                release=False, internal=False):
        """Queue a change if the caller holds command.

        The Logger holds command by default; taking it requires force.
        An operator's command renews on every accepted operation and
        expires back to the Logger after 10 minutes without one, on
        release, or on disconnect.  Returns (accepted, commander_name).
        """
        now = time.monotonic()
        if release:
            if self.command == "operator" and client_id == self.controller_id:
                self._logger_takes_command()
            return True, self._commander_name()
        if internal:
            if change:
                self.changes.put(change)
            return True, self._commander_name()
        mine = self.command == "operator" and client_id == self.controller_id
        if self.command != "free" and not mine and not force:
            return False, self._commander_name()
        if client_id is not None and self.command != "free":
            self.command = "operator"
            self.controller_id = client_id
            self.controller_name = name or "viewer"
            self.hold_until = now + 600.0
        if change:
            self.changes.put(change)
        return True, self._commander_name()

    def _commander_name(self):
        if self.command == "logger":
            return LOGGER_NAME
        if self.command == "operator":
            return self.controller_name
        return None

    def _logger_takes_command(self):
        self.command = "logger" if self.rr_dwell_s > 0 else "free"
        self.controller_id = self.controller_name = None
        self.hold_until = 0.0
        self.band_since = time.monotonic()  # patrol resumes from this band
        # Re-apply the current band's patrol entry on the next loop so
        # gain interleaving restarts instead of waiting out a dwell at
        # whatever gain the operator left.
        self._patrol_resume = self.patrol_source is not None

    def _sequence(self):
        return self.patrol_source.sequence if self.patrol_source else []

    def _band_entries(self):
        """(sequence index, entry) for main-patrol entries only."""
        return [(i, entry) for i, entry in enumerate(self._sequence())
                if "band" in entry]

    def _entry_dwell(self):
        sequence = self._sequence()
        if sequence and "dwell" in sequence[self.patrol_index % len(sequence)]:
            return sequence[self.patrol_index % len(sequence)]["dwell"]
        return self.rr_dwell_s

    def _next_band_index(self, after_index):
        """Sequence index of the next main-band entry after after_index."""
        entries = self._band_entries()
        if not entries:
            return 0
        for index, _ in entries:
            if index > after_index:
                return index
        return entries[0][0]

    def _next_band(self):
        entries = self._band_entries()
        if not entries:
            return ROUND_ROBIN_BANDS[0]
        if self._survey is not None and self._survey_next_index is not None:
            return self._sequence()[self._survey_next_index]["band"]
        index = self.patrol_index
        if self._sequence()[index % len(self._sequence())].get("band") \
                != self.band_name:
            # An operator moved us off-sequence; report what follows
            # the current band in the sequence, if it is in there.
            for i, entry in entries:
                if entry["band"] == self.band_name:
                    index = i
                    break
        return self._sequence()[self._next_band_index(index)]["band"]

    def _activate_analyzer(self, sdr, band, gain):
        """Swap in the cached analyzer for (band, gain), creating it once.

        Statistics are per gain: levels from another gain are not
        comparable, but they are not discarded either -- returning to
        a gain resumes its window (pruned to the statistics window).
        Entries for other bands are dropped on a band change.
        """
        key = (band, gain)
        if self._analyzer_key == key:
            return
        if self._analyzer_key is not None:
            self._analyzers[self._analyzer_key] = self.analyzer
        if band != self.band_name:
            self._analyzers = {k: v for k, v in self._analyzers.items()
                               if k[0] == band}
            self._gain_stats = {k: v for k, v in self._gain_stats.items()
                                if k[0] == band}
            self._gain_stats_at = {
                k: v for k, v in self._gain_stats_at.items()
                if k[0] == band}
        old = self.analyzer
        analyzer = self._analyzers.get(key)
        if analyzer is None:
            analyzer = Analyzer(
                BANDS[band], old.rate, window_s=old.window_s,
                margin_db=old.margin_db,
                mask_mhz=self._mask_for(band, sdr.chip if sdr else self._chip))
            analyzer.wanted_dwell = old.wanted_dwell
            if sdr is not None:
                self.active_mode = analyzer.use_mode(sdr, self.mode)
            self._analyzers[key] = analyzer
        else:
            analyzer.window_s = old.window_s
            analyzer.margin_db = old.margin_db
            analyzer.wanted_dwell = old.wanted_dwell
            analyzer.prune(time.time())
        self.analyzer = analyzer
        self._analyzer_key = key

    def _rekey_analyzer(self):
        """Register the current analyzer under the resolved gain."""
        key = (self.band_name, self.gain)
        if self._analyzer_key != key:
            self._analyzers.pop(self._analyzer_key, None)
            self._analyzers[key] = self.analyzer
            self._analyzer_key = key

    def _flush_gain_segment(self, now_wall):
        """Record the outgoing interleave segment as one sample.

        The segment's utilization is taken over its span minus the
        settle exclusion after the switch (and minus the band-change
        settling).  Returns True when a sample was recorded.
        """
        if not self._interleave or self.recorder is None:
            return False
        since = max(self._segment_since_wall + GAIN_SETTLE_EXCLUDE_S,
                    self._band_since_wall + 3.0)
        if now_wall - since < 0.2:
            return False
        stats = self.analyzer.stats(since=since)
        if not stats:
            return False
        try:
            self.recorder.add(
                now_wall, stats["recent"], band=self.band_name,
                channels=[n for n, _, _ in stats["channels"]],
                gain=(int(self.gain)
                      if isinstance(self.gain, (int, float))
                      and not isinstance(self.gain, bool) else -1))
        except Exception as exc:  # recording must not stop capture
            print(f"recorder: {exc}", flush=True)
            return False
        return True

    def _clear_composite_cache(self):
        self._gain_stats = {}
        self._gain_stats_at = {}
        self._composite_state = {}

    def _stop_interleave(self, now_wall=None):
        if self._interleave:
            self._flush_gain_segment(
                time.time() if now_wall is None else now_wall)
            self._interleave = None
        # Snapshots and held composite values belong to the visit
        # that just ended; the next interleave (after a manual
        # hold, a survey, or the next patrol visit) rebuilds them
        # from fresh segments instead of mixing in stale ones.
        self._clear_composite_cache()

    def _apply_patrol_entry(self, sdr, index, now_mono=None, now_wall=None):
        """Visit sequence entry index, interleaving gains if configured."""
        now_mono = time.monotonic() if now_mono is None else now_mono
        now_wall = time.time() if now_wall is None else now_wall
        self._stop_interleave(now_wall)
        entry = self._sequence()[index]
        gains = entry["gains"]
        start = self._gain_counters[index] % len(gains)
        self._gain_counters[index] = start + 1
        self.patrol_index = index
        self._set_band(sdr, entry["band"], gain=gains[start])
        self.band_since = now_mono  # dwell counts from the visit
        self._gain_since = now_mono
        self._segment_since_wall = now_wall
        if entry.get("interleave") and len(gains) > 1:
            period = float(entry["interleave"])
            self._interleave = {"entry": index, "gains": list(gains),
                                "period": period, "index": start,
                                "next_at": now_mono + period}

    def _interleave_tick(self, sdr, now_mono=None, now_wall=None):
        """Advance to the next interleave gain when due; True if switched."""
        if not self._interleave or self.command != "logger":
            return False
        now_mono = time.monotonic() if now_mono is None else now_mono
        now_wall = time.time() if now_wall is None else now_wall
        state = self._interleave
        if now_mono < state["next_at"]:
            return False
        # Snapshot the outgoing gain's stats for the composite
        # display before its analyzer goes idle.
        try:
            snapshot = self.analyzer.stats()
        except Exception:
            snapshot = None  # display cache only; never stop capture
        if snapshot is not None:
            self._gain_stats[(self.band_name, self.gain)] = snapshot
            self._gain_stats_at[(self.band_name, self.gain)] = now_mono
        self._flush_gain_segment(now_wall)
        state["index"] = (state["index"] + 1) % len(state["gains"])
        self._gain_counters[state["entry"]] += 1
        gain = state["gains"][state["index"]]
        self._activate_analyzer(sdr, self.band_name, gain)
        self.gain = gain
        self._set_gain(sdr)
        self._rekey_analyzer()
        self._gain_since = now_mono
        self._segment_since_wall = now_wall
        # Keep phase when only slightly late; never burst to catch up.
        state["next_at"] = (now_mono + state["period"]
                            if now_mono - state["next_at"] >= state["period"]
                            else state["next_at"] + state["period"])
        return True

    # -- wideband survey ---------------------------------------------------
    def _survey_due(self, now_mono):
        """Survey entry due to start now, or None.

        Due when every_minutes has passed since its last start (never
        started counts as due, so the first survey runs shortly after
        a restart).  Only consulted at a main-band visit boundary
        while the Logger holds command.
        """
        for entry in self._sequence():
            if "scan" not in entry:
                continue
            last = self._survey_last_start.get(tuple(entry["scan"]))
            if last is None or now_mono - last >= entry["every_minutes"] * 60:
                return entry
        return None

    def _survey_analyzer(self, sdr, entry, center):
        lo, hi = entry["scan"]
        slice_lo = max(lo, center + SURVEY_WINDOW[0])
        slice_hi = min(hi, center + SURVEY_WINDOW[1])
        band = Band(slice_lo, slice_hi, (), width_mhz=17.0,
                    window=SURVEY_WINDOW)
        mask = ()
        if self.auto_mask and (sdr.chip if sdr else self._chip) == "ESP32SDR":
            mask = tuple(f for f in range(40, 6001, 40)
                         if slice_lo <= f <= slice_hi)
        analyzer = Analyzer(band, self.analyzer.rate,
                            window_s=self.analyzer.window_s,
                            margin_db=self.analyzer.margin_db,
                            mask_mhz=mask)
        analyzer.wanted_dwell = self.analyzer.wanted_dwell
        if sdr is not None:
            self.active_mode = analyzer.use_mode(sdr, self.mode)
        return analyzer

    def _start_survey(self, sdr, entry, next_index, now_mono=None,
                      now_wall=None):
        now_mono = time.monotonic() if now_mono is None else now_mono
        now_wall = time.time() if now_wall is None else now_wall
        self._stop_interleave(now_wall)
        centers = survey_centers(*entry["scan"])
        self._survey = {"entry": entry, "centers": centers, "index": 0,
                        "segment_since": now_mono, "started": now_mono}
        self._survey_last_start[tuple(entry["scan"])] = now_mono
        self._survey_next_index = next_index
        self._apply_survey_segment(sdr, now_mono, now_wall)

    def _apply_survey_segment(self, sdr, now_mono, now_wall):
        entry = self._survey["entry"]
        center = self._survey["centers"][self._survey["index"]]
        self.analyzer = self._survey_analyzer(sdr, entry, center)
        self._analyzer_key = ("survey", center)
        self.band_name = "survey"
        self.band_since = now_mono
        self._band_since_wall = now_wall
        self.gain = entry["gain"]
        self._set_gain(sdr)
        self._gain_since = now_mono
        self._segment_since_wall = now_wall
        self._survey["segment_since"] = now_mono

    def _end_survey(self, sdr, now_mono=None, now_wall=None, resume=True):
        """Finish or abort the survey; resume the main patrol if asked."""
        self._survey = None
        next_index, self._survey_next_index = self._survey_next_index, None
        if resume and next_index is not None:
            self._apply_patrol_entry(sdr, next_index,
                                     now_mono=now_mono, now_wall=now_wall)

    def _survey_tick(self, sdr, now_mono=None, now_wall=None):
        """Advance the survey segment when due; True if it changed."""
        if self._survey is None:
            return False
        now_mono = time.monotonic() if now_mono is None else now_mono
        now_wall = time.time() if now_wall is None else now_wall
        if self.command != "logger":
            # An operator took command mid-survey: abort without
            # queueing a retry; the next run is one period after the
            # aborted start, as usual.
            self._end_survey(sdr, resume=False)
            return True
        dwell = self._survey["entry"]["dwell_per_segment"]
        if now_mono - self._survey["segment_since"] < dwell:
            return False
        self._survey["index"] += 1
        if self._survey["index"] >= len(self._survey["centers"]):
            self._end_survey(sdr, now_mono=now_mono, now_wall=now_wall)
        else:
            self._apply_survey_segment(sdr, now_mono, now_wall)
        return True

    def _survey_config(self, now_mono=None):
        now_mono = time.monotonic() if now_mono is None else now_mono
        if self._survey is not None:
            entry = self._survey["entry"]
            remaining = (len(self._survey["centers"])
                         - self._survey["index"] - 1) \
                * entry["dwell_per_segment"] + max(
                    0.0, entry["dwell_per_segment"]
                    - (now_mono - self._survey["segment_since"]))
            return {"active": True, "range": list(entry["scan"]),
                    "center": self._survey["centers"][self._survey["index"]],
                    "progress": [self._survey["index"] + 1,
                                 len(self._survey["centers"])],
                    "gain": entry["gain"],
                    "remaining_s": round(remaining)}
        next_in = None
        for entry in self._sequence():
            if "scan" not in entry:
                continue
            last = self._survey_last_start.get(tuple(entry["scan"]))
            due_in = 0 if last is None else max(
                0, round(last + entry["every_minutes"] * 60 - now_mono))
            next_in = due_in if next_in is None else min(next_in, due_in)
        return {"active": False, "next_in_s": next_in}

    def _survey_row(self, now_db):
        """Embed a segment row in the full scan-range frequency axis."""
        lo, hi = self._survey["entry"]["scan"]
        cells = int(round((hi - lo) / 0.5))
        row = np.full(cells, np.nan)
        offset = int(round((self.analyzer.freqs[0] - 0.25 - lo) / 0.5))
        end = min(cells, offset + len(now_db))
        if 0 <= offset < cells and end > offset:
            row[offset:end] = now_db[:end - offset]
        return row

    def _resume_patrol(self, sdr):
        """Re-apply the current band's patrol entry after command returns."""
        sequence = self._sequence()
        if not sequence:
            return
        index = self.patrol_index % len(sequence)
        for i, entry in self._band_entries():
            if entry["band"] == self.band_name:
                index = i
                break
        self._apply_patrol_entry(sdr, index)

    def _patrol_advance(self, sdr, now_mono=None, now_wall=None):
        """One patrol step: reload the file if changed, visit next entry.

        A due wideband survey interrupts here, between main-band
        visits, and the patrol resumes at the entry that would have
        come next.
        """
        now_mono = time.monotonic() if now_mono is None else now_mono
        now_wall = time.time() if now_wall is None else now_wall
        old_sequence = self._sequence()
        old_entry = (old_sequence[self.patrol_index % len(old_sequence)]
                     if old_sequence else {})
        old_band = old_entry.get("band")
        if self.patrol_source.check():
            sequence = self._sequence()
            counters = [0] * len(sequence)
            for i, entry in enumerate(sequence):
                if i < len(old_sequence) and old_sequence[i] == entry:
                    counters[i] = self._gain_counters[i]
            self._gain_counters = counters
            found = [i for i, entry in self._band_entries()
                     if entry["band"] == old_band]
            if not found:
                # Position cannot be kept: restart from the head.
                self._apply_patrol_entry(sdr, self._band_entries()[0][0],
                                         now_mono=now_mono,
                                         now_wall=now_wall)
                return
            self.patrol_index = found[0]
        next_index = self._next_band_index(self.patrol_index)
        survey = self._survey_due(now_mono)
        if survey is not None:
            self._start_survey(sdr, survey, next_index,
                               now_mono=now_mono, now_wall=now_wall)
            return
        self._apply_patrol_entry(sdr, next_index,
                                 now_mono=now_mono, now_wall=now_wall)

    def _mask_for(self, name, chip):
        if not self.auto_mask or chip != "ESP32SDR":
            return ()
        if name == "2g4":  # the measured 40 MHz crystal spur (x61)
            return (2440,)
        band = BANDS[name]  # elsewhere mask every crystal harmonic in band
        return tuple(f for f in range(40, 6001, 40) if band.lo <= f <= band.hi)

    def _set_band(self, sdr, name, gain=None):
        if name not in BANDS:
            return
        changed = name != self.band_name
        target = gain if gain is not None else BAND_GAIN.get(name, self.gain)
        if not changed and target == self.gain \
                and self._analyzer_key == (name, target):
            return
        self._activate_analyzer(sdr, name, target)
        self.band_name = name
        if changed:
            self.band_since = time.monotonic()
            self._band_since_wall = time.time()
        self.gain = target
        self._set_gain(sdr)
        self._rekey_analyzer()
        self._gain_since = time.monotonic()
        self._segment_since_wall = time.time()

    def _apply_changes(self, sdr):
        while not self.changes.empty():
            change = self.changes.get()
            if "margin_db" in change:
                self._clear_composite_cache()
                margin = min(40.0, max(1.0, float(change["margin_db"])))
                for analyzer in {id(a): a for a in
                                 [*self._analyzers.values(), self.analyzer]}.values():
                    analyzer.margin_db = margin
            if "window_s" in change:
                self._clear_composite_cache()
                window = min(600.0, max(2.0, float(change["window_s"])))
                for analyzer in {id(a): a for a in
                                 [*self._analyzers.values(), self.analyzer]}.values():
                    analyzer.window_s = window
            if change.get("band") in BANDS:
                # A manual band/gain fixes the receiver: no interleaving
                # until the Logger resumes the patrol.
                self._stop_interleave()
                if self._survey is not None:
                    self._end_survey(sdr, resume=False)
                self._set_band(sdr, change["band"])  # applies the preset gain
            if "gain" in change:  # an explicit gain overrides the preset
                self._stop_interleave()
                if self._survey is not None:
                    self._end_survey(sdr, resume=False)
                self._activate_analyzer(sdr, self.band_name, change["gain"])
                self.gain = change["gain"]
                self._set_gain(sdr)
                self._rekey_analyzer()
                self._gain_since = time.monotonic()
                self._segment_since_wall = time.time()
            if change.get("reset"):
                for analyzer in {id(a): a for a in
                                 [*self._analyzers.values(), self.analyzer]}.values():
                    analyzer.reset()
                self._clear_composite_cache()

    def _set_gain(self, sdr):
        if "GAIN" not in sdr.caps and not self.gain_range:
            return
        if self.gain == "auto":
            sdr.set_gain(None)
            return
        if self.gain == "preset":
            self.gain = BAND_GAIN.get(self.band_name, 20)
        lo, hi = self.gain_range or (0, 127)
        if self.gain == "mid":
            self.gain = (lo + hi) // 2
        self.gain = min(hi, max(lo, int(self.gain)))
        sdr.set_gain(self.gain)

    def _configure(self, sdr):
        self._chip = sdr.chip
        self.analyzer.set_mask(self._mask_for(self.band_name, sdr.chip))
        limits = sdr.limits
        rates = limits.get("rates")
        if rates and self.analyzer.rate not in rates:
            raise SdrError(f"sample rate {self.analyzer.rate} not supported; device offers {rates}")
        if limits.get("gain"):
            self.gain_range = tuple(limits["gain"][:2])
        self.samples = min(self.samples, sdr.max_samples)
        if limits.get("bandwidth"):
            sdr.set_bandwidth(ANALOG_BANDWIDTH_MHZ.get(self.analyzer.rate, 0))
        self._set_gain(sdr)
        self._rekey_analyzer()
        self.active_mode = self.analyzer.use_mode(sdr, self.mode)
        if (self.command == "logger" and self.patrol_source
                and not self._patrol_started):
            self._patrol_started = True
            self.patrol_source.check()
            if len(self._gain_counters) != len(self._sequence()):
                self._gain_counters = [0] * len(self._sequence())
            self._apply_patrol_entry(sdr, self.patrol_index)

    # -- main loop ---------------------------------------------------------
    def run(self):
        sdr = None
        while not self.stopping.is_set():
            try:
                if sdr is None:
                    self._publish_status("connecting", "")
                    sdr = self.connect()
                    self._configure(sdr)
                    self.status = {"state": "running", "message": ""}
                self._run_device(sdr)
            except (SdrError, OSError, ValueError) as exc:
                self._publish_status("error", str(exc))
                if sdr is not None:
                    sdr.close()
                    sdr = None
                self.stopping.wait(2.0)
        if sdr is not None:
            sdr.close()

    def _run_device(self, sdr):
        sweeps, clipped, total, failures, retries = 0, 0, 0, 0, 0
        mark = time.monotonic()
        last_publish = 0.0
        last_history = time.time()
        rate = {"sweeps_per_s": 0.0, "observed_pct": 0.0, "clip_pct": 0.0}
        while not self.stopping.is_set():
            self._apply_changes(sdr)
            now_mono = time.monotonic()
            if self.command == "operator" and now_mono >= self.hold_until:
                self._logger_takes_command()  # 10 min without operation
            if self.command != "logger" and self._interleave:
                self._stop_interleave()  # operator holds: gain stays fixed
            if self._survey is not None:
                self._survey_tick(sdr, now_mono=now_mono)
            if self.command == "logger" and self.patrol_source \
                    and self._patrol_resume:
                self._patrol_resume = False
                self._resume_patrol(sdr)
            elif (self.command == "logger" and self.patrol_source
                    and self._survey is None
                    and now_mono - self.band_since >= self._entry_dwell()):
                self._patrol_advance(sdr)
            for index in range(len(self.analyzer.centers)):
                # Gain interleaving switches between tunings, so even a
                # many-centre band whose sweep exceeds the period keeps
                # the 1 s/gain cadence (each gain covers rotating slices).
                self._interleave_tick(sdr)
                try:
                    seen, at_full_scale = self.analyzer.acquire(sdr, index, self.samples, self.active_mode)
                except SdrError:
                    failures += 1
                    retries += 1
                    if failures > 3:
                        raise
                    sdr.sync()  # a damaged burst: realign and carry on
                    continue
                failures = 0
                clipped += at_full_scale
                total += seen
            sweeps += 1
            elapsed = time.monotonic() - mark
            if elapsed >= 1.0:
                rate = {"sweeps_per_s": round(sweeps / elapsed, 2),
                        "observed_pct": round(100 * total / self.analyzer.rate / elapsed, 3),
                        "clip_pct": round(100 * clipped / max(total, 1), 2),
                        "retries": retries}
                sweeps, clipped, total = 0, 0, 0
                mark = time.monotonic()
            now = time.time()
            if now - last_publish < 0.15:
                continue
            last_publish = now
            if self.history_exporter is not None:
                try:
                    self.history_exporter.maybe_export(now)
                except Exception as exc:  # export must not stop capture
                    print(f"history_export: {exc}", flush=True)
            add_history = now - last_history >= 1.0
            stats = self.analyzer.stats(since=last_history if add_history else None)
            if stats is None:
                continue
            if add_history:
                last_history = now
                if self.waterfall_log is not None:
                    try:
                        self.waterfall_log.add(
                            now, self.band_name,
                            int(self.gain)
                            if isinstance(self.gain, (int, float))
                            and not isinstance(self.gain, bool) else -1,
                            self._survey_row(stats["now_db"])
                            if self._survey is not None
                            else stats["now_db"])
                    except Exception as exc:  # recording must not stop capture
                        print(f"waterfall_log: {exc}", flush=True)
                if self.band_name == self.home_band:
                    self._log(now, stats["recent"])
                # Skip the first seconds after a band change (floor
                # estimate settling) and the settle exclusion after a
                # gain switch.  While interleaving, samples are instead
                # recorded per gain segment at each switch.
                if (self.recorder is not None and not self._interleave
                        and self._survey is None
                        and time.monotonic() - self.band_since >= 3.0
                        and time.monotonic() - self._gain_since
                        >= GAIN_SETTLE_EXCLUDE_S):
                    try:
                        self.recorder.add(
                            now, stats["recent"], band=self.band_name,
                            channels=[n for n, _, _ in stats["channels"]],
                            gain=(int(self.gain)
                                  if isinstance(self.gain, (int, float))
                                  and not isinstance(self.gain, bool)
                                  else -1))
                    except Exception as exc:  # recording must not stop capture
                        print(f"recorder: {exc}", flush=True)
            self._publish(sdr, stats, rate)

    def _log(self, now, recent):
        if not self.log_path:
            return
        new = not Path(self.log_path).exists()
        with open(self.log_path, "a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            if new:
                writer.writerow(["time", *(f"ch{n}" for n, _ in self.analyzer.band.channels)])
            writer.writerow([datetime.fromtimestamp(now).isoformat(timespec="seconds"),
                             *("" if u is None else round(u, 4) for u in recent)])

    # -- publishing ----------------------------------------------------------
    def _publish(self, sdr, stats, rate):
        message = {
            "status": {**self.status, "chip": sdr.chip, "simulated": self.simulated, **rate,
                       "looks": stats["looks"]},
            "config": {"band": self.band_name, "home_band": self.home_band,
                       "command": self.command,
                       "controller": ({"id": LOGGER_ID, "name": LOGGER_NAME}
                                      if self.command == "logger" else
                                      {"id": self.controller_id,
                                       "name": self.controller_name}
                                      if self.command == "operator" else None),
                       "next_band": self._next_band() if self.command == "logger" else None,
                       "switch_in": (self._survey_config()["remaining_s"]
                                     if self._survey is not None else
                                     round(max(0.0, self._entry_dwell()
                                               - (time.monotonic()
                                                  - self.band_since))))
                       if self.command == "logger" else None,
                       "survey": self._survey_config(),
                       "hold_in": round(max(0.0, self.hold_until - time.monotonic()))
                       if self.command == "operator" else None,
                       "preset_gain": BAND_GAIN.get(self.band_name),
                       "patrol": list(dict.fromkeys(
                           entry["band"] for _, entry
                           in self._band_entries())),
                       "patrol_sequence": [dict(entry)
                                           for entry in self._sequence()],
                       "patrol_index": self.patrol_index,
                       "interleave": (
                           {"period_s": self._interleave["period"],
                            "gains": list(self._interleave["gains"]),
                            "index": self._interleave["index"]}
                           if self._interleave else None),
                       "display_offset_db": round(
                           display_offset_db(self.band_name, self.gain), 2),
                       "gain_db_per_index": (
                           GAIN_DB_PER_INDEX.get(self.band_name,
                                                 (0.8, 0.8))[0]
                           if isinstance(self.gain, (int, float))
                           and not isinstance(self.gain, bool)
                           and self.gain < BAND_GAIN.get(
                               self.band_name, self.gain)
                           else GAIN_DB_PER_INDEX.get(
                               self.band_name, (0.8, 0.8))[1]),
                       "waterfall": (
                           self.waterfall_log.status()
                           if self.waterfall_log is not None else None),
                       "width_mhz": self.analyzer.band.width_mhz,
                       "margin_db": self.analyzer.margin_db,
                       "window_s": self.analyzer.window_s, "gain": self.gain,
                       "gain_range": self.gain_range, "rate": self.analyzer.rate,
                       "samples": self.samples, "centers": self.analyzer.centers, "mode": self.active_mode,
                       "dwell": self.analyzer.dwell},
            "freqs": _clean(self.analyzer.freqs, 3),
        }
        def display_fields(source):
            return {
                "occupancy": _clean(source["occupancy"], 4),
                **{key: _clean(source[key], 1)
                   for key in ("now_db", "avg_db", "max_db",
                               "floor_db", "threshold_db")},
                "channels": [
                    {"n": n, "mhz": mhz,
                     "util": None if u is None else round(u, 4),
                     "label": str(n) if self.band_name in ("2g4", "5g")
                     else f"{mhz:.1f}" if self.band_name == "dect"
                     else str(round(mhz))}
                    for n, mhz, u in source["channels"]],
            }
        # While interleaving, the top-level fields are the gain
        # composite (see composite_stats) and the raw current-gain
        # fields ride along under "raw" for ?composite=0 subscribers.
        composite = None
        if self._interleave and self._survey is None:
            now_mono = time.monotonic()
            # A snapshot older than two full cycles cannot belong to
            # this visit (a live cycle refreshes every gain); expire
            # it rather than composite stale values into the display.
            ttl = (self._interleave["period"]
                   * len(self._interleave["gains"]) * 2.0 + 1.0)
            entries = []
            for gain in self._interleave["gains"]:
                if gain == self.gain:
                    continue
                taken = self._gain_stats_at.get((self.band_name, gain))
                if taken is not None and now_mono - taken <= ttl:
                    entries.append(
                        (gain,
                         self._gain_stats.get((self.band_name, gain)),
                         False))
            entries.append((self.gain, stats, True))
            composite = composite_stats(
                entries, self.band_name, self.analyzer.margin_db,
                state=self._composite_state, now_mono=now_mono,
                period_s=self._interleave["period"],
                gains_key=tuple(self._interleave["gains"]))
        message["config"]["composite"] = (
            {"gains": list(self._interleave["gains"])}
            if composite is not None else None)
        if composite is not None:
            message.update(display_fields(composite))
            message["raw"] = display_fields(stats)
        else:
            message.update(display_fields(stats))
        with self.updated:
            self.latest = message
            self.seq += 1
            self.updated.notify_all()

    def _publish_status(self, state, message):
        self.status = {"state": state, "message": message}
        with self.updated:
            self.latest = {"status": {**self.status, "simulated": self.simulated}}
            self.seq += 1
            self.updated.notify_all()


def make_server(engine, port, bind="127.0.0.1", markers=None):
    markers = markers if markers is not None else MarkerStore(None)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _host_ok(self):
            if _host_allowed(self.headers.get("Host"), port):
                return True
            self.send_error(403)
            return False

        def _send(self, body, content_type, extra=()):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in extra:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, obj, status=200):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        # Past data is served as static files (see static_export.py
        # and waterfall_log.py): the browser fetches the recorded
        # files themselves and decodes/aggregates client-side.  Only
        # these exact name shapes are public; everything else under
        # data/ (patrol.json, markers.json, DB backups) stays private.
        _WFL_RE = re.compile(
            r"^/data/waterfall/(\d{4}-\d{2}-\d{2}\.(?:lossless|lossy)\.wfl)$")
        _HIST_RE = re.compile(
            r"^/data/history/(\d{4}-\d{2}-\d{2}\.json\.gz|index\.json)$")

        def _send_file(self, path, content_type, encoding=None):
            try:
                stat = path.stat()
            except OSError:
                self.send_error(404)
                return
            etag = f'"{stat.st_size:x}-{stat.st_mtime_ns:x}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "private, no-cache")
                self.end_headers()
                return
            start, end, status = 0, stat.st_size - 1, 200
            range_header = self.headers.get("Range")
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)",
                                     range_header.strip())
                if not match or (not match.group(1)
                                 and not match.group(2)):
                    self.send_error(416)
                    return
                if match.group(1):
                    start = int(match.group(1))
                    if match.group(2):
                        end = min(end, int(match.group(2)))
                else:  # suffix range: last N bytes
                    start = max(0, stat.st_size - int(match.group(2)))
                if start > end or start >= stat.st_size:
                    self.send_response(416)
                    self.send_header(
                        "Content-Range", f"bytes */{stat.st_size}")
                    self.end_headers()
                    return
                status = 206
            length = end - start + 1
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            if encoding:
                self.send_header("Content-Encoding", encoding)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", etag)
            # Files change only by append (waterfall) or atomic
            # rewrite (history export); revalidation is one 304.
            self.send_header("Cache-Control", "private, no-cache")
            if status == 206:
                self.send_header(
                    "Content-Range",
                    f"bytes {start}-{end}/{stat.st_size}")
            self.end_headers()
            with open(path, "rb") as handle:
                handle.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = handle.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def _send_static_data(self, path):
            match = self._WFL_RE.match(path)
            if match and engine.waterfall_log is not None:
                self._send_file(engine.waterfall_log.dir / match.group(1),
                                "application/octet-stream")
                return True
            match = self._HIST_RE.match(path)
            if match and engine.history_exporter is not None:
                name = match.group(1)
                if name.endswith(".gz"):
                    self._send_file(engine.history_exporter.dir / name,
                                    "application/json", encoding="gzip")
                else:
                    self._send_file(engine.history_exporter.dir / name,
                                    "application/json")
                return True
            return False

        def do_GET(self):
            if not self._host_ok():
                return
            parsed = urlparse(self.path)
            path, query = parsed.path, parse_qs(parsed.query)
            if path == "/api/markers":
                self._send_json(markers.doc)
            elif path == "/":
                self._send((STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/wall.html":
                self._send((STATIC / "wall.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/history.html":
                self._send((STATIC / "history.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/client-config.js":
                self._send((STATIC / "client-config.js").read_bytes(),
                           "text/javascript; charset=utf-8")
            elif path == "/events":
                self._events()
            elif not self._send_static_data(path):
                self.send_error(404)

        def _events(self):
            query = parse_qs(urlparse(self.path).query)
            client_id = query.get("client", [None])[0]
            # Display levels are the gain composite at preset-gain
            # level by default; ?composite=0 streams the current
            # gain with plain offset normalization, and
            # ?normalize=0 streams raw dBFS values.
            normalize = query.get("normalize", ["1"])[0] not in (
                "0", "false", "off")
            composite = query.get("composite", ["1"])[0] not in (
                "0", "false", "off")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen = 0
            with engine.lock:
                engine.clients += 1
            try:
                while not engine.stopping.is_set():
                    with engine.updated:
                        engine.updated.wait_for(lambda: engine.seq != seen, timeout=5)
                        fresh, seen, latest = engine.seq != seen, engine.seq, engine.latest
                    shown = (select_display(latest, normalize, composite)
                             if latest else latest)
                    body = f"data: {json.dumps(shown)}\n\n" if fresh and latest else ": ping\n\n"
                    self.wfile.write(body.encode("utf-8"))
                    self.wfile.flush()
            except OSError:
                pass  # the browser went away
            finally:
                with engine.lock:
                    engine.clients -= 1
                    last = engine.clients == 0
                # Only the commander's own disconnect returns command to
                # the Logger; an observer leaving must not, and an
                # API-only operator has no SSE connection at all.  Their
                # command expires after 10 minutes without operation.
                if client_id is not None and client_id == engine.controller_id:
                    engine.request({}, client_id=client_id, release=True)

        def do_POST(self):
            if not self._host_ok():
                return
            # The JSON content type forces a CORS preflight for cross-site pages.
            if self.headers.get("Content-Type") != "application/json" or \
                    self.path not in ("/config", "/api/markers"):
                self.send_error(400)
                return
            if self.path == "/api/markers":
                # Display configuration, shared by viewers; not device
                # control, so it does not need command.
                try:
                    length = min(int(self.headers.get("Content-Length", 0)), 65536)
                    doc = json.loads(self.rfile.read(length))
                except ValueError:
                    self.send_error(400)
                    return
                if markers.save(doc):
                    self._send_json({"ok": True})
                else:
                    self._send_json({"error": "invalid marker profiles"}, 400)
                return
            try:
                length = min(int(self.headers.get("Content-Length", 0)), 4096)
                change = json.loads(self.rfile.read(length))
                if not isinstance(change, dict):
                    raise ValueError
                client_id = change.pop("_client", None)
                name = change.pop("_name", None)
                force = change.pop("_force", False) is True
                release = change.pop("_release", False) is True
                if client_id is not None and not isinstance(client_id, str):
                    raise ValueError
                if name is not None and not isinstance(name, str):
                    raise ValueError
                def valid(key, value):
                    if key in ("margin_db", "window_s"):
                        return isinstance(value, (int, float)) and math.isfinite(value)
                    if key == "gain":
                        return value == "auto" or \
                            isinstance(value, (int, float)) and math.isfinite(value)
                    if key in ("reset", "activity"):
                        return value is True
                    if key == "band":
                        return value in BANDS
                    return False
                if not all(valid(key, value) for key, value in change.items()):
                    raise ValueError
            except ValueError:
                self.send_error(400)
                return
            accepted, controller = engine.request(
                change, client_id=client_id, name=(name or "")[:40] or None,
                force=force, release=release)
            if not accepted:
                self._send_json({"error": "read-only: another operator holds control",
                                 "controller": controller,
                                 "command": engine.command}, 409)
                return
            self._send_json({"controller": controller})

    server = ThreadingHTTPServer((bind, port), Handler)
    server.daemon_threads = True
    return server


def serve(engine, port, bind="127.0.0.1", markers_path="data/markers.json"):
    server = make_server(engine, port, bind, MarkerStore(markers_path))
    engine.start()
    print(f"ISM band monitor: http://{bind}:{port}/  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        engine.stopping.set()
        engine.join(timeout=5)
        if engine.recorder is not None:
            engine.recorder.close()
        if engine.waterfall_log is not None:
            engine.waterfall_log.close()
        server.server_close()


__all__ = ["Engine", "EspSdr", "MarkerStore", "PatrolSource",
           "default_patrol_sequence", "parse_patrol", "survey_centers",
           "validate_markers",
           "display_offset_db", "normalize_display",
           "composite_stats", "select_display",
           "make_server", "serve"]
