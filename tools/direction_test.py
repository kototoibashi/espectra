"""Idle / upload / idle / download in short steps, seen by the ESP32 as a waterfall.

Upload is UDP from this PC to the gateway, so the PC's radio does the talking.
Download is a throttled HTTPS transfer from a public speed-test server over the
Wi-Fi interface (the data is discarded), so the AP does the talking and the PC
only acknowledges, but it still transmits, and its level overlaps the AP's too
much to tell them apart. So there is a stricter phase too: "cast" sends a small multicast
stream out of a wired interface on the same network. The AP relays it on the air
and nobody acknowledges multicast, so the PC's radio stays silent.
"""
import argparse
import csv
import socket
import ssl
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from traffic_correlation import IP_UNICAST_IF, Traffic, measure  # noqa: E402

HOST = "speed.cloudflare.com"
CHUNK_BYTES = 25_000_000  # per request
GROUP = ("239.255.77.77", 5077)  # administratively scoped multicast, TTL 1
GUARD_S = 0.3             # ignored after each step change
COLORS = {"idle": "#9a9a9a", "up": "#257de0", "down": "#f47230", "cast": "#00b894"}
NAMES = {"idle": "no traffic", "up": "upload (PC sends)", "down": "download (AP sends)",
         "cast": "wired multicast (only the AP can send)"}


class DirectionTraffic(Traffic):
    """Traffic whose schedule is a list of "idle" / "up" / "down" / "cast" steps."""

    def __init__(self, source, ifindex, gateway, schedule, step_s, mbps, wired=None, cast_mbps=0.4):
        super().__init__(source, ifindex, gateway, schedule, step_s)
        self.source, self.ifindex, self.mbps = source, ifindex, mbps
        self.cast_mbps = cast_mbps
        if wired:
            # Join on Wi-Fi so that the network has a reason to relay the group.
            self.member = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.member.bind((source, 0))
            self.member.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                                   socket.inet_aton(GROUP[0]) + socket.inet_aton(source))
            self.caster = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.caster.bind((wired, 0))
            for option, value in ((socket.IP_MULTICAST_IF, socket.inet_aton(wired)),
                                  (socket.IP_MULTICAST_TTL, 1), (socket.IP_MULTICAST_LOOP, 0)):
                self.caster.setsockopt(socket.IPPROTO_IP, option, value)
        self.errors = []
        self.received = 0

    def run(self):
        for kind in self.schedule:
            start = time.time()
            end = start + self.step_s
            moved = 0
            try:
                if kind == "up":
                    moved = self._upload(start, end)
                elif kind == "down":
                    moved = self._download(start, end)
                elif kind == "cast":
                    moved = self._multicast(start, end)
            except (OSError, ssl.SSLError) as exc:
                self.errors.append(f"{kind}: {exc}")
            while time.time() < end and not self.stopping.is_set():
                time.sleep(0.01)
            stop = time.time()
            self.log.append((start, stop, kind, moved * 8 / 1e6 / (stop - start)))
            if self.stopping.is_set():
                break

    def _due(self, start):
        return (time.time() - start) * self.mbps * 1e6 / 8

    def _upload(self, start, end):
        payload, sent = bytes(1400), 0
        while time.time() < end and not self.stopping.is_set():
            while sent < self._due(start):
                sent += self.sock.sendto(payload, self.destination)
            time.sleep(0.001)
        return sent

    def _multicast(self, start, end):
        payload, sent = bytes(1400), 0
        while time.time() < end and not self.stopping.is_set():
            while sent < (time.time() - start) * self.cast_mbps * 1e6 / 8:
                sent += self.caster.sendto(payload, GROUP)
            time.sleep(0.002)
        return sent

    def _download(self, start, end):
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw.settimeout(5)
        # Pin to the Wi-Fi interface: a wired link to the same network would win otherwise.
        raw.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack("!I", self.ifindex))
        raw.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 256 * 1024)
        raw.bind((self.source, 0))
        got = 0
        try:
            raw.connect((socket.gethostbyname(HOST), 443))
            with ssl.create_default_context().wrap_socket(raw, server_hostname=HOST) as tls:
                remaining, head = 0, b""
                while time.time() < end and not self.stopping.is_set():
                    if got >= self._due(start):
                        time.sleep(0.001)
                        continue
                    if remaining <= 0 and not head:
                        tls.sendall((f"GET /__down?bytes={CHUNK_BYTES} HTTP/1.1\r\nHost: {HOST}\r\n"
                                     "User-Agent: speedtest\r\n\r\n").encode())
                    data = tls.recv(65536)
                    if not data:
                        raise OSError("server closed the connection")
                    got += len(data)
                    if remaining <= 0:  # still reading the response headers
                        head += data
                        mark = head.find(b"\r\n\r\n")
                        if mark < 0:
                            continue
                        status = head.split(b"\r\n", 1)[0].decode(errors="replace")
                        if " 200 " not in status:
                            raise OSError(status)
                        remaining, head = CHUNK_BYTES - (len(head) - mark - 4), b""
                    else:
                        remaining -= len(data)
        finally:
            raw.close()
            self.received += got
        return got


def adapter_bytes():
    """(received, sent) byte counters of the Wi-Fi adapter."""
    out = subprocess.check_output(["powershell", "-NoProfile", "-Command",
        "$s = Get-NetAdapterStatistics -Name 'Wi-Fi'; \"$($s.ReceivedBytes) $($s.SentBytes)\""], text=True)
    return tuple(int(v) for v in out.split())


def collect(analyzer, log):
    """Looks of every tuning with their time and phase, and per-channel flags and levels."""
    data = [np.concatenate([db for _, db in s.history]) for s in analyzer.segments]
    stamps = [np.concatenate([np.full(len(db), t) for t, db in s.history]) for s in analyzer.segments]
    hits = [d > f + analyzer.margin_db for d, f in zip(data, analyzer._floors(data))]
    phases = []
    for when in stamps:
        phase = np.full(len(when), "", dtype="U4")
        for start, end, kind, _ in log:
            phase[(when >= start + GUARD_S) & (when < end)] = kind
        phases.append(phase)
    channels = {}
    for number, _, index, columns in analyzer.channels:
        usable = columns[~analyzer.masked[analyzer.segments[index].cells[columns]]]
        channels[number] = (index, hits[index][:, usable].sum(axis=1) >= 2,
                            10 * np.log10((10 ** (data[index][:, usable] / 10)).sum(axis=1)))
    return data, stamps, hits, phases, channels


def by_frequency(analyzer, data, hits, phases, phase):
    """Occupancy % and 90th-percentile power per cell during one phase."""
    count, looks = np.zeros(len(analyzer.freqs)), np.zeros(len(analyzer.freqs))
    power = np.full(len(analyzer.freqs), -np.inf)
    for segment, d, hit, where in zip(analyzer.segments, data, hits, phases):
        chosen = where == phase
        count[segment.cells] += hit[chosen].sum(axis=0)
        looks[segment.cells] += chosen.sum()
        if chosen.any():
            power[segment.cells] = np.maximum(power[segment.cells], np.percentile(d[chosen], 90, axis=0))
    occupancy = 100 * count / np.maximum(looks, 1)
    occupancy[analyzer.masked] = np.nan
    power[analyzer.masked | ~np.isfinite(power)] = np.nan
    return occupancy, power


def waterfall(analyzer, data, stamps, origin, width_s):
    """Strongest look per cell in every time slot: [cells, slots] in dB."""
    last = max(t.max() for t in stamps)
    image = np.full((len(analyzer.freqs), int((last - origin) / width_s) + 1), -np.inf)
    for segment, d, when in zip(analyzer.segments, data, stamps):
        slots = ((when - origin) / width_s).astype(int)
        for slot in np.unique(slots[slots >= 0]):
            column = image[segment.cells, slot]
            image[segment.cells, slot] = np.maximum(column, d[slots == slot].max(axis=0))
    image[~np.isfinite(image)] = np.nan
    image[analyzer.masked] = np.nan
    return image


def plot(path, args, analyzer, log, data, stamps, phases, channels, spectrum):
    kinds = tuple(spectrum)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    grid, ap = "#e7e7e7", args.channel
    origin = log[0][0]
    span = log[-1][1] - origin
    fig = plt.figure(figsize=(13, 13))
    layout = fig.add_gridspec(4, 2, height_ratios=(0.7, 3, 2, 2))
    top = fig.add_subplot(layout[0, :])
    fall = fig.add_subplot(layout[1, :], sharex=top)
    dots = fig.add_subplot(layout[2, :], sharex=top)
    occupancy = fig.add_subplot(layout[3, 0])
    histogram = fig.add_subplot(layout[3, 1])

    for start, end, kind, achieved in log:
        if kind != "idle":
            top.fill_between([start - origin, end - origin], 0, achieved, color=COLORS[kind], linewidth=0)
    for kind in kinds[1:]:
        top.fill_between([], [], color=COLORS[kind], label=NAMES[kind])
    top.set_ylabel("Mbit/s")
    top.set_title("Traffic made by this PC", loc="left")
    top.legend(frameon=False, ncols=3, loc="upper right", bbox_to_anchor=(1, 1.45))

    width = 0.5
    image = waterfall(analyzer, data, stamps, origin, width)
    floor = np.nanpercentile(image, 20)
    fall.imshow(image, aspect="auto", origin="lower", cmap="Blues", vmin=floor, vmax=floor + 40,
                extent=(0, image.shape[1] * width, analyzer.band.lo, analyzer.band.hi),
                interpolation="nearest")
    for edge in (2407 + 5 * ap - 10, 2407 + 5 * ap + 10):
        fall.axhline(edge, color="#444444", linewidth=0.8, linestyle="--")
    fall.set_ylabel("MHz")
    fall.set_title(f"Waterfall seen by the ESP32 (peak per {width:g} s, darker = stronger; "
                   f"dashed: ch{ap})", loc="left")

    index, busy, level = channels[ap]
    for kind in kinds:
        chosen = busy & (phases[index] == kind)
        dots.scatter(stamps[index][chosen] - origin, level[chosen], s=7, color=COLORS[kind],
                     linewidths=0, label=NAMES[kind])
    dots.set_ylabel(f"ch{ap} power, dB (uncalibrated)")
    dots.set_xlabel("seconds")
    dots.set_title(f"Every look that found ch{ap} busy", loc="left")
    dots.set_xlim(0, span)

    for kind in kinds:
        occupancy.plot(analyzer.freqs, spectrum[kind][0], color=COLORS[kind], linewidth=1.6,
                       label=NAMES[kind])
    occupancy.axvspan(2407 + 5 * ap - 10, 2407 + 5 * ap + 10, color=grid, zorder=0)
    occupancy.axvspan(2407 + 5 * ap - 50, 2407 + 5 * ap - 30, facecolor="none", edgecolor="#444444",
                      linestyle=":", zorder=0)
    occupancy.set_xlabel(f"MHz (shaded: ch{ap}, dotted: where the alias used to be)")
    occupancy.set_ylabel("occupancy %")
    occupancy.set_title("Occupancy by frequency", loc="left")
    occupancy.legend(frameon=False)

    bins = np.arange(np.floor(level[busy].min()), level[busy].max() + 2, 1.5)
    for kind in kinds:
        looks = phases[index] == kind
        counts, _ = np.histogram(level[busy & looks], bins)
        histogram.step(bins[:-1], 100 * counts / max(looks.sum(), 1), where="post",
                       color=COLORS[kind], linewidth=1.8, label=NAMES[kind])
    histogram.set_xlabel(f"ch{ap} power of busy looks, dB")
    histogram.set_ylabel("% of all looks")
    histogram.set_title("Received level", loc="left")
    histogram.legend(frameon=False)

    for axis in (top, dots, occupancy, histogram):
        axis.grid(color=grid, linewidth=0.8)
        axis.spines[["top", "right"]].set_visible(False)
    for axis in (top, occupancy, histogram):
        axis.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(path, dpi=110)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--source", required=True, help="IP address of the Wi-Fi interface")
    parser.add_argument("--ifindex", type=int, required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--channel", type=int, required=True, help="Wi-Fi channel of the AP")
    parser.add_argument("--mbps", type=float, default=30, help="rate in both directions")
    parser.add_argument("--step", type=float, default=5, help="seconds per step")
    parser.add_argument("--repeats", type=int, default=8)
    parser.add_argument("--gain", type=int, default=20)
    parser.add_argument("--pattern", nargs="+", choices=("up", "down", "cast"), default=["up", "down"],
                        help="traffic steps of one round, each preceded by an idle step")
    parser.add_argument("--wired-source", help="IP address of a wired interface on the same network (for cast)")
    parser.add_argument("--cast-mbps", type=float, default=0.4)
    parser.add_argument("--out", type=Path, default=Path("measurements"))
    args = parser.parse_args()

    if "cast" in args.pattern and not args.wired_source:
        parser.error("cast needs --wired-source")
    kinds = ("idle", *dict.fromkeys(args.pattern))
    schedule = [k for kind in args.pattern for k in ("idle", kind)] * args.repeats + ["idle"]
    traffic = DirectionTraffic(args.source, args.ifindex, args.gateway, schedule, args.step, args.mbps,
                               args.wired_source, args.cast_mbps)
    print(f"{len(schedule)} steps, about {len(schedule) * args.step / 60:.1f} min", flush=True)
    before = adapter_bytes()
    try:
        analyzer, clips, failures = measure(args, traffic)
    finally:
        traffic.stopping.set()
    after = adapter_bytes()
    log = traffic.log
    data, stamps, hits, phases, channels = collect(analyzer, log)

    args.out.mkdir(exist_ok=True)
    stem = args.out / f"direction-{time.strftime('%Y%m%d-%H%M%S')}"
    np.savez_compressed(f"{stem}.npz", freqs=analyzer.freqs,
                        log_times=np.array([(s, e) for s, e, _, _ in log]),
                        log_kind=np.array([k for _, _, k, _ in log]),
                        log_mbps=np.array([m for _, _, _, m in log]),
                        **{f"db{i}": d for i, d in enumerate(data)},
                        **{f"time{i}": t for i, t in enumerate(stamps)})

    spectrum = {kind: by_frequency(analyzer, data, hits, phases, kind) for kind in kinds}
    index, busy, level = channels[args.channel]
    typical = {kind: np.median(level[busy & (phases[index] == kind)])
               if (busy & (phases[index] == kind)).any() else np.nan for kind in kinds[1:]}

    with open(f"{stem}.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["step", "phase", "mbps", *(f"ch{n}_util_pct" for n in range(1, 14))])
        for i, (start, end, kind, achieved) in enumerate(log):
            row = [i, kind, round(achieved, 2)]
            for number in range(1, 14):
                where, flags, _ = channels[number]
                chosen = (stamps[where] >= start + GUARD_S) & (stamps[where] < end)
                row.append(round(float(100 * flags[chosen].mean()), 2) if chosen.any() else "")
            writer.writerow(row)
    plot(f"{stem}.png", args, analyzer, log, data, stamps, phases, channels, spectrum)

    ap = args.channel
    print(f"captures {len(clips)}, failed {failures}, mean clip {100 * np.mean([c for _, c in clips]):.2f}%")
    for kind in kinds[1:]:
        rates = [m for _, _, k, m in log if k == kind]
        print(f"{NAMES[kind]}: {np.mean(rates):.1f} Mbit/s")
    print(f"download bytes read {traffic.received / 1e6:.0f} MB; Wi-Fi adapter received "
          f"{(after[0] - before[0]) / 1e6:.0f} MB, sent {(after[1] - before[1]) / 1e6:.0f} MB")
    for error in traffic.errors:
        print("traffic error:", error)

    print("\nchannel utilization %      " + "".join(f"{k:>8s}" for k in kinds))
    for number in (1, 3, 6, ap, 13):
        where, flags, _ = channels[number]
        print(f"  ch{number:<2d}{' (AP)' if number == ap else '     '}              "
              + "".join(f"{100 * flags[phases[where] == k].mean():8.1f}" for k in kinds))

    print(f"\nch{ap} median level of busy looks: "
          + ", ".join(f"{k} {typical[k]:.1f} dB" for k in kinds[1:]))
    steps = np.array([100 * busy[(stamps[index] >= s + GUARD_S) & (stamps[index] < e)].mean()
                      for s, e, _, _ in log])
    for kind in kinds[1:]:
        use = np.array([k in ("idle", kind) for _, _, k, _ in log])
        rate = np.array([m for _, _, _, m in log])
        print(f"r(sent rate, ch{ap} utilization) over idle+{kind} steps: "
              f"{np.corrcoef(rate[use], steps[use])[0, 1]:+.2f}")

    # Alias: the AP channel would show up one 40 MHz below if it still folded.
    centre = 2407 + 5 * ap
    print("\n90th-percentile power change from no traffic, dB (median over 18 MHz)")
    for name, mid in (("on the AP channel", centre), ("40 MHz below (old alias)", centre - 40)):
        cells = np.abs(analyzer.freqs - mid) <= 9
        print(f"  {name:26s}" + "".join(
            f"   {k} {np.nanmedian(spectrum[k][1][cells] - spectrum['idle'][1][cells]):+5.1f}" for k in kinds[1:]))
    print(f"saved {stem}.png, .csv and .npz")


if __name__ == "__main__":
    main()
