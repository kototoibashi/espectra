"""Under 30 s: idle for 10 s, then 30 Mbit/s for 10 s; does only the AP channel rise?"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from traffic_correlation import (ANALOG_BANDWIDTH_MHZ, BANDS, RATE, SAMPLES,  # noqa: E402
                                 Analyzer, EspSdr, Traffic)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--ifindex", type=int, required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--channel", type=int, required=True)
    parser.add_argument("--gain", type=int, default=20)
    args = parser.parse_args()
    sdr = EspSdr.connect(args.port, None)
    sdr.set_bandwidth(ANALOG_BANDWIDTH_MHZ[RATE])
    sdr.set_gain(args.gain)
    analyzer = Analyzer(BANDS["2g4"], RATE, window_s=1e9, mask_mhz=(2440,))
    mode = analyzer.use_mode(sdr)
    traffic = Traffic(args.source, args.ifindex, args.gateway, [30], 10.0)
    start = time.time()
    while (now := time.time()) - start < 20.5:
        if now - start >= 10 and not traffic.is_alive() and not traffic.log:
            traffic.start()
        for index in range(len(analyzer.centers)):
            analyzer.acquire(sdr, index, SAMPLES, mode)
    traffic.stopping.set()
    sdr.close()

    data = [np.concatenate([db for _, db in s.history]) for s in analyzer.segments]
    stamps = [np.concatenate([np.full(len(db), t) for t, db in s.history]) for s in analyzer.segments]
    hits = [d > f + analyzer.margin_db for d, f in zip(data, analyzer._floors(data))]
    print("channel utilization %   idle -> 30 Mbit/s")
    for number, _, index, columns in analyzer.channels:
        usable = columns[~analyzer.masked[analyzer.segments[index].cells[columns]]]
        busy = hits[index][:, usable].sum(axis=1) >= 2
        t = stamps[index] - start
        idle, load = busy[t < 9.8], busy[(t > 10.5) & (t < 19.8)]
        mark = " <- AP" if number == args.channel else ""
        print(f"  ch{number:<2d} {100 * idle.mean():5.1f} -> {100 * load.mean():5.1f}{mark}")


if __name__ == "__main__":
    main()
