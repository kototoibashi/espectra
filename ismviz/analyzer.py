"""Turns bursts of I/Q from several tunings into band-wide occupancy statistics.

The receiver only listens a small fraction of the time, so occupancy is
estimated statistically: every short time slice is one random look at the band,
and occupancy is the share of looks in which a frequency was above threshold.
"""
import math
import time
from collections import deque
from dataclasses import dataclass
from functools import lru_cache

import numpy as np


@dataclass(frozen=True)
class Band:
    lo: float
    hi: float
    channels: tuple  # (number, centre MHz) of the channels judged for utilisation
    width_mhz: float = 20.0  # channel width; busy means >=1 MHz of it over threshold
    # Trustworthy offset window around each tuning, (lo, hi) in MHz.
    # Measured 2026-12-26 on B3 with single-segment scans: outside the
    # 2.4 GHz design band the response is not flat over the usable span --
    # sensitivity holds from about -14 to +3 MHz around the nominal centre,
    # drops into a notch at +4..+9, and what appears beyond +10 is largely
    # an image of the -14..+3 window.  At 2.4 GHz no such notch was seen,
    # so the Wi-Fi bands keep the full usable span (window=None).
    window: tuple = None


def _blocks(lo, hi, width):
    """Equal-width channel blocks covering [lo, hi] as far as they fit."""
    count = int((hi - lo) // width)
    return tuple((round(lo + width * (i + 0.5)), lo + width * (i + 0.5)) for i in range(count))


# The classic ESP32 front end is a 2.4 GHz design, but its PLL tunes well
# beyond the ISM band: DECT at 1.9 GHz was measured receivable (about 7.5 dB
# of extra loss).  The LTE bands are offered on the same basis -- how much
# actually gets through is for the waterfall to say.
BANDS = {
    "2g4": Band(2400.0, 2483.5, tuple((n, 2407 + 5 * n) for n in range(1, 14))),
    "5g": Band(5170.0, 5835.0, tuple(
        (n, 5000 + 5 * n)
        for n in (*range(36, 65, 4), *range(100, 145, 4), *range(149, 166, 4)))),
    # Japanese DECT: 1.728 MHz carriers from 1895.616 MHz.
    "dect": Band(1893.65, 1906.35,
                 tuple((k, 1895.616 + 1.728 * k) for k in range(7)), width_mhz=1.728,
                 window=(-14.0, 3.0)),
    "lte_b40": Band(2300.0, 2400.0, _blocks(2300, 2400, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    "lte_b41": Band(2496.0, 2690.0, _blocks(2496, 2690, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    # FDD bands are the downlink; the _ul entries are the paired uplink,
    # where a nearby phone transmitting can be far louder than the base.
    "lte_b1": Band(2110.0, 2170.0, _blocks(2110, 2170, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    "lte_b1_ul": Band(1920.0, 1980.0, _blocks(1920, 1980, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    "lte_b3": Band(1805.0, 1880.0, _blocks(1805, 1880, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    "lte_b3_ul": Band(1710.0, 1785.0, _blocks(1710, 1785, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    "lte_b8": Band(925.0, 960.0, _blocks(925, 960, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    "lte_b8_ul": Band(880.0, 915.0, _blocks(880, 915, 10), width_mhz=10.0, window=(-14.0, 3.0)),
    "lte_b42": Band(3400.0, 3600.0, _blocks(3400, 3600, 20), width_mhz=20.0, window=(-14.0, 3.0)),
}

CHANNEL_WIDTH_MHZ = 20.0
# Analog low-pass to request at each sample rate (MHz). Left wide open, a strong
# transmitter shows up again one sample rate away (measured on a classic ESP32).
ANALOG_BANDWIDTH_MHZ = {80_000_000: 50, 40_000_000: 34}


SPEC_BINS = 256  # on-chip FFT size: more frames matter more than finer bins here
SPEC_MS = 150    # listening time per tuning in SPEC mode
# About one Wi-Fi beacon interval (102.4 ms). Much shorter runs in a regular loop can stay
# in step with the beacons and see them far too often or too rarely.
LOOK_MS = 100    # listening time per tuning in LOOK mode
# FFTs captured in one go per look when the firmware can (LOOKMAX). Four cover about four
# times more air at nearly the same look rate; beyond that the chip's FFTs slow it down.
DEFAULT_DWELL = 4
# Peak-hold trace, PA-meter style: hold each cell's peak this long, then let
# it fall at this rate; anything above the falling trace is captured and
# held again.
MAX_HOLD_S = 60.0
MAX_DECAY_DB_PER_S = 1.0


def usable_span_mhz(rate):
    """Width around each tuning that is kept."""
    return 44.0 if rate >= 80_000_000 else 0.8 * rate / 1e6


@lru_cache(maxsize=None)
def max_hold_ratio(bins, dwell):
    """20th percentile over the mean noise power, when each bin is the strongest of `dwell`.

    Noise power in one FFT bin is exponentially distributed. Simulated with a
    fixed seed (one cell is the mean of `bins` such maxima).
    """
    rng = np.random.default_rng(0)
    cells = sum(rng.exponential(size=(100_000, dwell)).max(axis=1) for _ in range(bins)) / bins
    return float(np.percentile(cells, 20))


def low_percentile_ratio(bins, averaged):
    """20th percentile divided by the mean, for pure noise.

    One time slice of one cell is the mean of `bins` Hann-windowed FFT bins over
    `averaged` FFTs. The fewer of those, the further the 20th percentile lies
    below the noise mean, and a threshold set from it would fire on noise.
    """
    # Degrees of freedom, allowing for neighbouring Hann bins being correlated.
    k = averaged * bins ** 2 / (bins + 8 / 9 * (bins - 1) + np.maximum(bins - 2, 0) / 18)
    # Wilson-Hilferty approximation of the gamma quantile (z = -0.8416).
    return (1 - 1 / (9 * k) - 0.8416 * np.sqrt(1 / (9 * k))) ** 3


def tune_plan(lo, hi, usable_mhz, window=None):
    """Whole-MHz centre frequencies whose usable spans cover [lo, hi].

    With a trustworthy offset window, tile that window instead: centres are
    placed so the windows [centre+window[0], centre+window[1]] cover the
    band, which puts each centre 14 MHz above the slice it actually sees.
    """
    if window is not None:
        width = window[1] - window[0]
        count = max(1, math.ceil((hi - lo) / width))
        if count == 1:
            return [round((lo + hi) / 2 - (window[0] + window[1]) / 2)]
        first, last = lo - window[0], hi - window[1]
        step = (last - first) / (count - 1)
        return [round(first + i * step) for i in range(count)]
    count = max(1, math.ceil((hi - lo) / usable_mhz))
    if count == 1:
        return [round((lo + hi) / 2)]
    step = (hi - lo - usable_mhz) / (count - 1)
    return [round(lo + usable_mhz / 2 + i * step) for i in range(count)]


class _Segment:
    def __init__(self, center, rate, nfft, usable_mhz, edges, window=None):
        self.center = center
        offsets = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / rate)) / 1e6
        freqs = center + offsets
        if window is not None:
            inside = (offsets >= window[0]) & (offsets <= window[1])
        else:
            inside = np.abs(offsets) <= usable_mhz / 2
        inside &= (freqs >= edges[0]) & (freqs < edges[-1])
        cell_of_bin = np.searchsorted(edges, freqs, side="right") - 1
        self.cells = np.unique(cell_of_bin[inside])
        matrix = np.stack([(inside & (cell_of_bin == c)).astype(np.float32) for c in self.cells], axis=1)
        self.matrix = matrix / matrix.sum(axis=0)
        self.bins_per_cell = matrix.sum(axis=0)
        self.averaged = 1.0     # FFTs behind each time slice, for the noise statistics
        # The zero-IF DC offset / LO leakage is replaced by its surroundings.
        self.dc = np.flatnonzero(np.abs(offsets) <= 0.2)
        self.dc_refs = [self.dc[0] - 2, self.dc[0] - 1, self.dc[-1] + 1, self.dc[-1] + 2]
        self.history = deque()  # (timestamp, dB array of shape [slices, cells])
        self.peak = None        # strongest dB per cell since stats() last reported it
        self.reported = True


class Analyzer:
    def __init__(self, band, rate, nfft=None, avg=1, cell_mhz=0.5, window_s=30.0,
                 margin_db=8.0, mask_mhz=(), dwell=None):
        self.band = band
        self.rate = rate
        self.avg = avg
        self.window_s = window_s
        self.margin_db = margin_db
        self.wanted_dwell = dwell  # None: DEFAULT_DWELL where possible, else 1
        self.dwell = 1             # consecutive FFTs behind one look, strongest per bin kept
        self.usable_mhz = usable_span_mhz(rate)
        count = int(round((band.hi - band.lo) / cell_mhz))
        self.edges = band.lo + cell_mhz * np.arange(count + 1)
        self.freqs = self.edges[:-1] + cell_mhz / 2
        # Receiver spurs: still drawn in the spectrum, but not counted as occupancy.
        self.cell_mhz = cell_mhz
        self.set_mask(mask_mhz)
        self.seg_window = band.window
        self.centers = tune_plan(band.lo, band.hi, self.usable_mhz, band.window)
        self.max_db = np.full(count, -np.inf)   # held peak per cell
        self.max_at = np.full(count, -np.inf)   # when that peak was captured
        self.set_nfft(nfft)

    def set_nfft(self, nfft=None):
        """Change the FFT size; collected statistics are dropped."""
        if nfft is None:  # bins of about 156 kHz, so a time slice is 6.4 us at any rate
            nfft = 1 << round(math.log2(self.rate / 156_250))
        self.nfft = nfft
        self.window = np.hanning(nfft).astype(np.float32)
        self.segments = [_Segment(c, self.rate, nfft, self.usable_mhz, self.edges,
                                  self.seg_window) for c in self.centers]
        self.channels = self._map_channels()
        self.max_db[:] = -np.inf
        self.max_at[:] = -np.inf

    def _map_channels(self):
        """Judge each Wi-Fi channel from the one tuning that sees most of it."""
        mapped = []
        for number, center in self.band.channels:
            inside = np.abs(self.freqs - center) <= self.band.width_mhz / 2
            overlap = [np.flatnonzero(inside[s.cells]) for s in self.segments]
            best = max(range(len(overlap)), key=lambda i: len(overlap[i]))
            mapped.append((number, center, best, overlap[best]))
        return mapped

    def set_mask(self, mask_mhz):
        self.masked = np.zeros(len(self.freqs), dtype=bool)
        for spur in mask_mhz:
            self.masked |= np.abs(self.freqs - spur) < self.cell_mhz

    def prune(self, now):
        """Drop history older than the statistics window.

        add_power prunes the segment it touches; a cached per-gain
        analyzer that sat idle needs the same treatment on reactivation
        so stale looks do not leak into the window statistics.
        """
        cutoff = now - self.window_s
        for segment in self.segments:
            while segment.history and segment.history[0][0] < cutoff:
                segment.history.popleft()

    def reset(self):
        for segment in self.segments:
            segment.history.clear()
        self.max_db[:] = -np.inf
        self.max_at[:] = -np.inf

    def use_mode(self, sdr, mode="auto"):
        """Pick how to receive and set the FFT size for it; returns the mode.

        look: one on-chip FFT per snapshot (patched firmware), cap: I/Q bursts,
        spec: the stock on-chip spectra, which average several snapshots.
        """
        if mode == "auto":
            mode = "look" if "LOOK" in sdr.caps else "cap"
        if mode != "cap" and mode.upper() not in sdr.caps:
            raise ValueError(f"this firmware has no {mode.upper()} command")
        if mode == "look":
            # Estimate the DC offset in every FFT. The default slow tracker leaves a
            # residue beside the LO that reads as a busy channel (like capture's mean removal).
            sdr.command("DC 0")
        possible = mode == "look" and "LOOKMAX" in sdr.caps
        if self.wanted_dwell is None:
            self.dwell = DEFAULT_DWELL if possible else 1
        elif self.wanted_dwell > 1 and not possible:
            raise ValueError("dwell needs the look mode on firmware with LOOKMAX")
        else:
            self.dwell = self.wanted_dwell
        self.set_nfft(None if mode == "cap" else SPEC_BINS)
        return mode

    def acquire(self, sdr, index, samples, mode="cap"):
        """Listen on tuning `index`; returns (samples analysed, samples at full scale)."""
        sdr.tune(self.centers[index])
        start = time.time()  # the receiver starts right after the request
        if mode == "look":
            half = int(self.usable_mhz / 2 / (self.rate / self.nfft / 1e6))
            power = sdr.looks(LOOK_MS, self.nfft, self.rate, half, self.dwell)
            self.add_power(index, power, np.linspace(start, time.time(), len(power)), 1)
            return len(power) * self.nfft * self.dwell, 0  # clipping cannot be seen in spectra
        if mode == "spec":
            power, ffts = sdr.spectra(SPEC_MS, self.nfft, self.rate)
            self.add_power(index, power, np.linspace(start, time.time(), len(power)),
                           ffts / len(power))
            return ffts * self.nfft, 0  # clipping cannot be seen in spectra
        iq = sdr.capture(samples, self.rate)
        self.add(index, iq, start)
        return len(iq), int(np.count_nonzero((np.abs(iq.real) > 0.98) | (np.abs(iq.imag) > 0.98)))

    def add(self, index, iq, now):
        """Analyze one burst captured with segment `index` tuned."""
        blocks = len(iq) // (self.nfft * self.avg) * self.avg
        if blocks == 0:
            raise ValueError("capture shorter than one time slice")
        x = iq[:blocks * self.nfft].reshape(blocks, self.nfft)
        x = (x - x.mean()) * self.window
        power = np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2 / self.window.sum() ** 2
        power = power.reshape(-1, self.avg, self.nfft).mean(axis=1)
        self.add_power(index, power, np.full(len(power), now), self.avg)

    def add_power(self, index, power, times, averaged):
        """Add time slices of linear power [slices, nfft], DC in the middle."""
        segment = self.segments[index]
        segment.averaged = averaged
        power[:, segment.dc] = np.median(power[:, segment.dc_refs], axis=1, keepdims=True)
        db = (10 * np.log10(power @ segment.matrix + 1e-12)).astype(np.float32)
        peak = db.max(axis=0)
        segment.peak = peak if segment.reported else np.maximum(segment.peak, peak)
        segment.reported = False
        for i in range(0, len(db), 4):  # short groups keep the timestamps fine-grained
            segment.history.append((float(np.mean(times[i:i + 4])), db[i:i + 4]))
        while segment.history and segment.history[0][0] < times[-1] - self.window_s:
            segment.history.popleft()
        # Capture whatever rises above the held-or-falling peak trace.
        t = float(times[-1])
        cells = segment.cells
        falling = self.max_db[cells] - MAX_DECAY_DB_PER_S * np.clip(
            t - self.max_at[cells] - MAX_HOLD_S, 0.0, None)
        candidate = db.max(axis=0)
        hit = candidate >= falling
        if hit.any():
            self.max_db[cells[hit]] = candidate[hit]
            self.max_at[cells[hit]] = t

    def _floors(self, data):
        """Per-segment mean noise level per cell.

        A low percentile over time follows the filter roll-off. Cells that are
        busy nearly all the time would hide themselves that way, so each floor is
        also capped near the quietest level seen across all tunings.
        """
        # A couple of thousand looks are plenty for a percentile; more only costs time.
        low = [None if d is None else np.percentile(d[::max(1, len(d) // 1500)], 20, axis=0)
               - 10 * np.log10(self._noise_ratio(s))
               for s, d in zip(self.segments, data)]
        reference = min(np.percentile(v, 30) for v in low if v is not None)
        # The strongest of several noise FFTs reaches higher: raise the floor (and with it
        # the threshold) so that noise alone crosses it about as rarely as in a single FFT.
        raised = 10 * math.log10(1 + math.log(self.dwell) / 10 ** (self.margin_db / 10))
        return [None if v is None else np.minimum(v, reference + 4.0) + raised for v in low]

    def _noise_ratio(self, segment):
        """20th percentile of noise-only cells over the mean noise power, per cell."""
        if self.dwell == 1:
            return low_percentile_ratio(segment.bins_per_cell, segment.averaged)
        return np.array([max_hold_ratio(int(b), self.dwell) for b in segment.bins_per_cell])

    def stats(self, since=None, now=None):
        """Window statistics; `since` limits the channel utilization to newer data."""
        data = [np.concatenate([db for _, db in s.history]) if s.history else None
                for s in self.segments]
        cells = len(self.freqs)
        if all(d is None for d in data):
            return None
        floors = self._floors(data)
        busy_count, looks, linear, floor_sum, floor_n = (np.zeros(cells) for _ in range(5))
        now_db = np.full(cells, -np.inf)
        over = []
        for segment, d, floor in zip(self.segments, data, floors):
            if d is None:
                over.append(None)
                continue
            hit = d > floor + self.margin_db
            over.append(hit)
            c = segment.cells
            busy_count[c] += hit.sum(axis=0)
            looks[c] += len(d)
            linear[c] += (10 ** (d / 10)).sum(axis=0)
            floor_sum[c] += floor
            floor_n[c] += 1
            now_db[c] = np.maximum(now_db[c], segment.peak)
            segment.reported = True

        seen = looks > 0
        nan = np.full(cells, np.nan)
        occupancy = np.divide(busy_count, looks, out=nan.copy(), where=seen)
        avg_db = 10 * np.log10(np.divide(linear, looks, out=nan.copy(), where=seen))
        floor_db = np.divide(floor_sum, floor_n, out=nan.copy(), where=floor_n > 0)

        channels, recent = [], []
        for number, center, index, columns in self.channels:
            hit = over[index]
            if hit is None:
                channels.append((number, center, None))
                recent.append(None)
                continue
            # Busy = at least 1 MHz of the channel above threshold in this look.
            usable = columns[~self.masked[self.segments[index].cells[columns]]]
            busy = hit[:, usable].sum(axis=1) >= 2
            channels.append((number, center, float(busy.mean())))
            if since is not None:
                new = sum(len(db) for t, db in self.segments[index].history if t > since)
                recent.append(float(busy[-new:].mean()) if new else None)

        occupancy[self.masked] = np.nan
        if now is None:
            now = time.time()
        # No floor at now_db: capture already guarantees held >= the latest
        # candidate, and after the hold the trace is meant to fall.
        held = self.max_db - MAX_DECAY_DB_PER_S * np.clip(
            now - self.max_at - MAX_HOLD_S, 0.0, None)
        return {
            "now_db": np.where(seen, now_db, np.nan),
            "avg_db": avg_db,
            "max_db": np.where(np.isfinite(held), held, np.nan),
            "floor_db": floor_db,
            "threshold_db": floor_db + self.margin_db,
            "occupancy": occupancy,
            "channels": channels,
            "recent": recent,
            "looks": int(sum(len(d) for d in data if d is not None)),
        }
