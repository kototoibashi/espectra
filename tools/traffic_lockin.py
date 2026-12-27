"""Lock-in style test: chop the traffic on/off fast while stepping its load up and down.

Every loaded second is compared with the idle seconds on both sides, so slow
changes in other people's traffic cancel out.
"""
import argparse
import csv
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from traffic_correlation import Traffic, measure  # noqa: E402

GUARD_S = 0.15  # ignored after each on/off edge


def per_step(analyzer, log):
    """Occupancy of every cell and Wi-Fi channel in every step (NaN if not observed)."""
    data = [np.concatenate([db for _, db in s.history]) for s in analyzer.segments]
    stamps = [np.concatenate([np.full(len(db), t) for t, db in s.history]) for s in analyzer.segments]
    hits = [d > f + analyzer.margin_db for d, f in zip(data, analyzer._floors(data))]
    cells = np.full((len(log), len(analyzer.freqs)), np.nan)
    channels = {n: np.full(len(log), np.nan) for n in range(1, 14)}
    for step, (start, end, _, _) in enumerate(log):
        windows = [(t >= start + GUARD_S) & (t < end) for t in stamps]
        count, looks = np.zeros(len(analyzer.freqs)), np.zeros(len(analyzer.freqs))
        for segment, hit, window in zip(analyzer.segments, hits, windows):
            count[segment.cells] += hit[window].sum(axis=0)
            looks[segment.cells] += window.sum()
        np.divide(100 * count, looks, out=cells[step], where=looks > 0)
        for number, _, index, columns in analyzer.channels:
            usable = columns[~analyzer.masked[analyzer.segments[index].cells[columns]]]
            busy = hits[index][windows[index]][:, usable].sum(axis=1) >= 2
            if len(busy):
                channels[number][step] = 100 * busy.mean()
    cells[:, analyzer.masked] = np.nan
    return cells, channels


def step_delta(values, loaded):
    """Loaded step minus the mean of its two idle neighbours."""
    return np.array([values[i] - (values[i - 1] + values[i + 1]) / 2 for i in loaded])


def correlate(x, table):
    """Pearson r of x with every column of table, skipping missing rows."""
    out = np.full(table.shape[1], np.nan)
    for column in range(table.shape[1]):
        ok = ~np.isnan(table[:, column])
        if ok.sum() > 2 and table[ok, column].std() > 0:
            out[column] = np.corrcoef(x[ok], table[ok, column])[0, 1]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--ifindex", type=int, required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--channel", type=int, required=True)
    parser.add_argument("--levels", type=float, nargs="+", default=[2, 5, 10, 20, 40], help="Mbit/s")
    parser.add_argument("--half", type=float, default=1.0, help="seconds on, and seconds off")
    parser.add_argument("--cycles", type=int, default=8, help="on/off cycles per level")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--gain", type=int, default=20)
    parser.add_argument("--out", type=Path, default=Path("measurements"))
    args = parser.parse_args()

    sweep = args.levels + args.levels[-2::-1]  # up, then down
    blocks = sweep * args.repeats
    schedule = [0.0]
    for level in blocks:
        schedule += [level, 0.0] * args.cycles
    traffic = Traffic(args.source, args.ifindex, args.gateway, schedule, args.half)
    print(f"{len(schedule)} steps, about {len(schedule) * args.half / 60:.1f} min", flush=True)
    try:
        analyzer, clips, failures = measure(args, traffic)
    finally:
        traffic.stopping.set()
    log = traffic.log
    args.out.mkdir(exist_ok=True)
    stem = args.out / f"lockin-{time.strftime('%Y%m%d-%H%M%S')}"
    # Keep the raw looks, so the analysis can be redone without measuring again.
    np.savez_compressed(f"{stem}.npz", log=np.array(log), freqs=analyzer.freqs, **{
        f"{name}{i}": np.concatenate([part(t, db) for t, db in segment.history])
        for i, segment in enumerate(analyzer.segments)
        for name, part in (("db", lambda t, db: db), ("time", lambda t, db: np.full(len(db), t)))})
    cells, channels = per_step(analyzer, log)

    sent = np.array([achieved for _, _, _, achieved in log])
    loaded = list(range(1, len(log) - 1, 2))
    control = 1 if args.channel != 1 else 13
    delta = {n: step_delta(channels[n], loaded) for n in (args.channel, control)}
    delta_cells = step_delta(cells, loaded)

    # One point per block of cycles: mean delta and its standard error.
    block_of = np.arange(len(loaded)) // args.cycles
    x = np.array([sent[loaded][block_of == b].mean() for b in range(len(blocks))])
    mean, error = {}, {}
    for n, d in delta.items():
        groups = [d[block_of == b][~np.isnan(d[block_of == b])] for b in range(len(blocks))]
        mean[n] = np.array([g.mean() for g in groups])
        error[n] = np.array([g.std(ddof=1) / np.sqrt(len(g)) for g in groups])
    rising = np.array([(b % len(sweep)) < len(args.levels) for b in range(len(blocks))])
    r_cells = correlate(sent, cells)
    lockin = np.full(len(analyzer.freqs), np.nan)  # points per 10 Mbit/s
    for column in range(len(analyzer.freqs)):
        ok = ~np.isnan(delta_cells[:, column])
        if ok.any():
            x_ok = sent[loaded][ok]
            lockin[column] = 10 * (x_ok @ delta_cells[ok, column]) / (x_ok @ x_ok)

    with open(f"{stem}.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["step", "sent_mbps", *(f"ch{n}_util_pct" for n in range(1, 14))])
        for i, rate in enumerate(sent):
            writer.writerow([i, round(float(rate), 2),
                             *(round(float(channels[n][i]), 2) for n in range(1, 14))])

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    blue, orange, grid = "#257de0", "#f47230", "#e7e7e7"
    fig, (curve, corr, gain) = plt.subplots(3, 1, figsize=(11, 10), height_ratios=(3, 2, 2))
    ap = args.channel
    k = float(x @ mean[ap] / (x @ x))
    for chosen, fill, name in ((rising, blue, "rising"), (~rising, "white", "falling")):
        curve.errorbar(x[chosen], mean[ap][chosen], error[ap][chosen], fmt="o", markersize=8,
                       color=blue, markerfacecolor=fill, label=f"ch{ap} {name}")
    curve.errorbar(x, mean[control], error[control], fmt="x", color=orange, label=f"ch{control} (control)")
    curve.plot([0, x.max()], [0, k * x.max()], color="#666666", linewidth=1, linestyle="--",
               label=f"fit {k:.2f} points/Mbit/s")
    curve.set_xlabel("sent Mbit/s")
    curve.set_ylabel("utilization above idle, points")
    curve.set_title(f"Response curve: {args.half:g} s on minus neighbouring {args.half:g} s off", loc="left")
    curve.legend(frameon=False)
    centre = 2407 + 5 * ap
    for axis, values, label in ((corr, r_cells, "correlation r"), (gain, lockin, "points per 10 Mbit/s")):
        axis.axvspan(centre - 10, centre + 10, color=grid, zorder=0)
        axis.plot(analyzer.freqs, values, color=blue, linewidth=1.8)
        axis.set_ylabel(label)
        axis.set_xlabel(f"MHz (shaded: ch{ap})")
    corr.set_title("Correlation of each frequency with the sent rate", loc="left")
    gain.set_title("Lock-in amplitude by frequency", loc="left")
    for axis in (curve, corr, gain):
        axis.grid(color=grid, linewidth=0.8)
        axis.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(f"{stem}.png", dpi=120)

    print(f"captures {len(clips)}, failed {failures}, mean clip {100 * np.mean([c for _, c in clips]):.2f}%")
    print(f" Mbit/s   dir     ch{ap} delta      ch{control} delta")
    for b, level in enumerate(blocks):
        print(f" {level:5g}   {'up' if rising[b] else 'down':5s}  {mean[ap][b]:+6.1f} ±{error[ap][b]:4.1f}"
              f"   {mean[control][b]:+6.1f} ±{error[control][b]:4.1f}")
    for n in (ap, control):
        print(f"ch{n}: r over blocks = {np.corrcoef(x, mean[n])[0, 1]:+.2f}, "
              f"slope {x @ mean[n] / (x @ x):.3f} points/Mbit/s")
    order = np.argsort(np.nan_to_num(lockin, nan=-1e9))[::-1][:8]
    print("strongest lock-in cells (MHz: points per 10 Mbit/s, r):",
          [(float(analyzer.freqs[i]), round(float(lockin[i]), 1), round(float(r_cells[i]), 2)) for i in order])
    print(f"saved {stem}.png and .csv")


if __name__ == "__main__":
    main()
