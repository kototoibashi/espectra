"""Send paced UDP through one network interface and see whether the monitor follows it.

The traffic goes to the gateway's discard port, so it crosses the air once
(this PC -> AP). The monitor needs the serial port to itself while this runs.
"""
import argparse
import csv
import socket
import struct
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ismviz.analyzer import ANALOG_BANDWIDTH_MHZ, BANDS, Analyzer  # noqa: E402
from ismviz.espsdr import EspSdr, SdrError  # noqa: E402

IP_UNICAST_IF = 31  # Windows: force the outgoing interface
RATE = 80_000_000
SAMPLES = 512  # short bursts: about 30 independent looks a second
SETTLE_S = 1.0      # ignored after each change of traffic level


class Traffic(threading.Thread):
    def __init__(self, source, ifindex, destination, schedule, step_s):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack("!I", ifindex))
        self.sock.bind((source, 0))
        self.destination = (destination, 9)
        self.schedule, self.step_s = schedule, step_s
        self.log = []  # (start, end, requested Mbit/s, achieved Mbit/s)
        self.stopping = threading.Event()

    def run(self):
        payload = bytes(1400)
        for mbps in self.schedule:
            start, sent = time.time(), 0
            while (now := time.time()) - start < self.step_s and not self.stopping.is_set():
                while sent < (now - start) * mbps * 1e6 / 8:
                    sent += self.sock.sendto(payload, self.destination)
                time.sleep(0.001)
            end = time.time()
            self.log.append((start, end, mbps, sent * 8 / 1e6 / (end - start)))
            if self.stopping.is_set():
                break


def measure(args, traffic):
    sdr = EspSdr.connect(args.port)
    analyzer = Analyzer(BANDS["2g4"], RATE, window_s=1e9, mask_mhz=(2440,))
    sdr.set_bandwidth(ANALOG_BANDWIDTH_MHZ[RATE])
    sdr.set_gain(args.gain)
    mode = analyzer.use_mode(sdr)
    print(f"receiving in {mode} mode, dwell {analyzer.dwell}", flush=True)
    clips, failures = [], 0  # clips: (time, fraction of samples at full scale)
    traffic.start()
    report = time.time() + 60
    while traffic.is_alive():
        if time.time() > report:
            print(f"  {len(traffic.log)}/{len(traffic.schedule)} steps, {len(clips)} captures, "
                  f"{failures} failed", flush=True)
            report += 60
        for index in range(len(analyzer.centers)):
            try:
                stamp = time.time()
                seen, at_full_scale = analyzer.acquire(sdr, index, SAMPLES, mode)
            except SdrError:
                failures += 1
                sdr.sync()
                continue
            clips.append((stamp, at_full_scale / max(seen, 1)))
    sdr.close()
    return analyzer, clips, failures


def level_at(log, stamp):
    """Requested Mbit/s at `stamp`, or None near a transition."""
    for start, end, mbps, _ in log:
        if start + SETTLE_S <= stamp < end:
            return mbps
    return None


def analyse(analyzer, log):
    """Per-slice hits and channel-busy flags, each tagged with its time."""
    stats = analyzer.stats()
    data = [np.concatenate([db for _, db in s.history]) for s in analyzer.segments]
    stamps = [np.concatenate([np.full(len(db), t) for t, db in s.history]) for s in analyzer.segments]
    floors = analyzer._floors(data)
    hits = [d > f + analyzer.margin_db for d, f in zip(data, floors)]
    channels = {}
    for number, _, index, columns in analyzer.channels:
        usable = columns[~analyzer.masked[analyzer.segments[index].cells[columns]]]
        channels[number] = (stamps[index], hits[index][:, usable].sum(axis=1) >= 2)
    levels = sorted({mbps for _, _, mbps, _ in log})
    spectrum = {}
    for level in levels:
        count, looks = np.zeros(len(analyzer.freqs)), np.zeros(len(analyzer.freqs))
        for segment, hit, when in zip(analyzer.segments, hits, stamps):
            chosen = np.array([level_at(log, t) == level for t in when])
            count[segment.cells] += hit[chosen].sum(axis=0)
            looks[segment.cells] += chosen.sum()
        spectrum[level] = 100 * count / np.maximum(looks, 1)
        spectrum[level][analyzer.masked] = np.nan
    return stats, channels, levels, spectrum


def plot(path, args, analyzer, log, channels, levels, spectrum, bins):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    blue, orange, aqua, grid = "#257de0", "#f47230", "#00b894", "#e7e7e7"
    fig, (top, middle, bottom) = plt.subplots(3, 1, figsize=(11, 9), height_ratios=(1, 2, 2))
    origin = log[0][0]
    for start, end, mbps, _ in log:
        top.fill_between([start - origin, end - origin], 0, mbps, color=blue, linewidth=0)
    top.set_ylabel("sent Mbit/s")
    top.set_title("Traffic from this PC", loc="left")
    control = 1 if args.channel != 1 else 13
    for number, color, label in ((args.channel, blue, "AP channel"), (control, orange, "control")):
        middle.plot(bins[:, 0], bins[:, number + 1], color=color, linewidth=1.8,
                    label=f"ch{number} ({label})")
    middle.set_ylabel("channel utilization %")
    middle.set_xlabel("seconds")
    middle.sharex(top)
    middle.set_title("Utilization seen by the ESP32 (2 s bins)", loc="left")
    middle.legend(frameon=False, ncols=2)
    for level, color in zip(levels, (aqua, orange, blue)):
        bottom.plot(analyzer.freqs, spectrum[level], color=color, linewidth=1.8,
                    label=f"{level:g} Mbit/s")
    centre = 2407 + 5 * args.channel
    bottom.axvspan(centre - 10, centre + 10, color=grid, zorder=0)
    bottom.set_xlabel(f"MHz (shaded: ch{args.channel})")
    bottom.set_ylabel("occupancy %")
    bottom.set_title("Occupancy by frequency at each traffic level", loc="left")
    bottom.legend(frameon=False, ncols=3)
    for axis in (top, middle, bottom):
        axis.grid(color=grid, linewidth=0.8)
        axis.spines[["top", "right"]].set_visible(False)
        axis.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(path, dpi=120)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--source", required=True, help="IP address of the Wi-Fi interface")
    parser.add_argument("--ifindex", type=int, required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--channel", type=int, required=True, help="Wi-Fi channel of the AP")
    parser.add_argument("--levels", type=float, nargs="+", default=[0, 10, 30], help="Mbit/s")
    parser.add_argument("--step", type=float, default=20, help="seconds per level")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--gain", type=int, default=20)
    parser.add_argument("--out", type=Path, default=Path("measurements"))
    args = parser.parse_args()

    # Rotate the order each round so slow drifts do not line up with one level.
    schedule = []
    for r in range(args.repeats):
        k = r % len(args.levels)
        schedule += args.levels[k:] + args.levels[:k]
    traffic = Traffic(args.source, args.ifindex, args.gateway, schedule, args.step)
    try:
        analyzer, clips, failures = measure(args, traffic)
    finally:
        traffic.stopping.set()
    log = traffic.log
    _, channels, levels, spectrum = analyse(analyzer, log)

    # 2 s bins: [time, Mbit/s, ch1..ch13 utilization %]
    rows = []
    for start, end, mbps, achieved in log:
        for left in np.arange(start + SETTLE_S, end - 1.0, 2.0):
            row = [left + 1 - log[0][0], achieved]
            for number in range(1, 14):
                when, busy = channels[number]
                chosen = (when >= left) & (when < left + 2)
                row.append(100 * busy[chosen].mean() if chosen.any() else np.nan)
            rows.append(row)
    bins = np.array(rows)

    args.out.mkdir(exist_ok=True)
    stem = args.out / f"traffic-{time.strftime('%Y%m%d-%H%M%S')}"
    with open(f"{stem}.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["seconds", "sent_mbps", *(f"ch{n}_util_pct" for n in range(1, 14))])
        writer.writerows([[round(float(v), 2) for v in row] for row in rows])
    plot(f"{stem}.png", args, analyzer, log, channels, levels, spectrum, bins)

    print("achieved Mbit/s per step:", [(m, round(a, 1)) for _, _, m, a in log])
    print(f"captures {len(clips)}, failed {failures}")
    for level in levels:
        clip = [c for t, c in clips if level_at(log, t) == level]
        means = []
        for number in (1, 3, 6, args.channel, 13):
            when, busy = channels[number]
            chosen = np.array([level_at(log, t) == level for t in when])
            means.append(f"ch{number} {100 * busy[chosen].mean():5.1f}%")
        print(f"{level:>4g} Mbit/s: {'  '.join(means)}  clip {100 * np.mean(clip):.2f}%")
    print("Pearson r (sent Mbit/s vs utilization, 2 s bins):")
    for number in range(1, 14):
        column = bins[:, number + 1]
        ok = ~np.isnan(column)
        print(f"  ch{number:<2d} r = {np.corrcoef(bins[ok, 1], column[ok])[0, 1]:+.2f}")
    print(f"saved {stem}.png and .csv")


if __name__ == "__main__":
    main()
