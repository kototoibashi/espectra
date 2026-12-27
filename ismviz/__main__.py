import argparse

from .analyzer import BANDS
from .espsdr import RATE_CODES, EspSdr
from .recorder import Recorder
from .server import Engine, serve
from .static_export import HistoryExporter
from .waterfall_log import WaterfallLog
from .sim import SimPort


def main():
    parser = argparse.ArgumentParser(prog="ismviz", description="ISM band spectrum utilization monitor")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--port", help="serial port of a board running ESP-SDR, e.g. COM3 or /dev/ttyUSB0")
    source.add_argument("--sim", action="store_true", help="synthetic signals, no hardware")
    parser.add_argument("--band", choices=BANDS, default="2g4", help="5g needs an ESP32-C5")
    parser.add_argument("--rate", type=float, default=80, help="sample rate in MS/s")
    parser.add_argument("--samples", type=int, default=512, help="samples per burst")
    parser.add_argument("--baud", type=int, choices=(1_000_000, 2_000_000),
                        help="default: whichever answers, 2 Mbaud first")
    parser.add_argument("--gain", default="preset",
                        help="gain index, 'mid' of the range, or 'auto' (hardware AGC)")
    parser.add_argument("--window", type=float, default=30, help="statistics window in seconds")
    parser.add_argument("--margin", type=float, default=8, help="occupancy threshold above noise floor, dB")
    parser.add_argument("--mask", type=float, nargs="*",
                        help="spur frequencies in MHz to leave out of occupancy "
                             "(default: 2440 on a classic ESP32; give --mask alone for none)")
    parser.add_argument("--mode", choices=("auto", "look", "cap", "spec"), default="auto",
                        help="look: one FFT per snapshot on the chip (patched firmware); cap: transfer "
                             "short I/Q bursts; spec: stock on-chip spectra (overstates occupancy); "
                             "auto: look if the firmware has it, else cap")
    parser.add_argument("--dwell", type=int,
                        help="look mode: capture this many FFTs in one go (1-63) and keep the strongest; "
                             "covers more time, but a look then means 'seen anywhere in that window' "
                             "(default: 4 if the firmware can, else 1)")
    parser.add_argument("--log", help="append per-second Wi-Fi channel utilization to this CSV")
    parser.add_argument("--db", default=None,
                        help="SQLite file for continuous 1-minute recording "
                             "(default ismviz-history.db; empty string disables; "
                             "off in --sim unless given)")
    parser.add_argument("--retention-days", type=int, default=400,
                        help="days of recorded history to keep (0 = forever)")
    parser.add_argument("--rr-dwell", type=float, default=60,
                        help="enable the Logger round-robin patrol and supply the "
                             "dwell (seconds per visit) for patrol entries that "
                             "omit it; 0 disables the patrol")
    parser.add_argument("--patrol-file", default="data/patrol.json",
                        help="Logger patrol sequence JSON (bands, per-visit gain "
                             "rotation, dwell); reloaded on change, built-in "
                             "default when missing or invalid")
    parser.add_argument("--waterfall-dir", default=None,
                        help="directory for waterfall row recording "
                             "(default data/waterfall; empty string disables; "
                             "off in --sim unless given).  Always lossless "
                             "(1 row/s, 0.25 dB); daily files older than "
                             "--waterfall-lossless-days are converted to "
                             "lossy (10 s mean + minute max, 1 dB)")
    parser.add_argument("--no-waterfall", action="store_true",
                        help="disable waterfall row recording")
    parser.add_argument("--waterfall-lossless-days", type=int, default=15,
                        help="daily lossless files to keep before rolling "
                             "conversion to lossy (default 15)")
    parser.add_argument("--http", type=int, default=8765, help="web UI port")
    parser.add_argument("--history-dir", default=None,
                        help="directory for the static history export "
                             "(daily JSON.gz files the history page "
                             "fetches; default: history/ next to the "
                             "DB file)")
    parser.add_argument("--markers", default="data/markers.json",
                        help="marker profile definitions (JSON, editable in the UI)")
    parser.add_argument("--bind", default="127.0.0.1",
                        help="web UI bind address (default loopback; use 0.0.0.0 to serve "
                             "the LAN/tailnet, private Host headers only)")
    args = parser.parse_args()

    rate = round(args.rate * 1e6)
    if rate not in RATE_CODES:
        parser.error(f"--rate must be one of {sorted(r / 1e6 for r in RATE_CODES)}")
    if args.gain not in ("preset", "mid", "auto") and not args.gain.isdigit():
        parser.error("--gain must be 'preset', 'mid', 'auto' or a number")
    if args.dwell is not None and not 1 <= args.dwell <= 63:
        parser.error("--dwell must be 1 to 63")
    if args.samples < 512:
        parser.error("--samples must be at least 512")

    if args.sim:
        def connect():
            sdr = EspSdr(SimPort(paced=True))
            sdr.identify()
            return sdr
    else:
        def connect():
            return EspSdr.connect(args.port, args.baud)

    db = args.db if args.db is not None else ("" if args.sim else "ismviz-history.db")
    recorder = Recorder(db, [n for n, _ in BANDS[args.band].channels],
                        retention_days=args.retention_days) if db else None
    if recorder is not None:
        print(f"Recording 1-minute aggregates to {db} "
              f"(retention {args.retention_days or 'unlimited'} days)", flush=True)
    wf_dir = args.waterfall_dir
    if wf_dir is None:
        wf_dir = "" if args.sim else "data/waterfall"
    if args.no_waterfall:
        wf_dir = ""
    waterfall_log = (WaterfallLog(
        wf_dir, retention_days=args.retention_days,
        lossless_days=args.waterfall_lossless_days) if wf_dir else None)
    if waterfall_log is not None:
        print(f"Recording waterfall rows to {wf_dir} "
              f"(lossless, rolling {waterfall_log.lossless_days} days, "
              f"lossy retention {waterfall_log.retention_days} days)",
              flush=True)
    history_exporter = None
    if recorder is not None:
        from pathlib import Path
        history_dir = args.history_dir or str(Path(db).parent / "history")
        history_exporter = HistoryExporter(
            recorder, history_dir, retention_days=args.retention_days)
        history_exporter.export_missing()
        print(f"Static history export to {history_dir} "
              f"(daily JSON.gz, refreshed every 10 minutes)", flush=True)
    serve(Engine(connect, band=args.band, rate=rate, samples=args.samples, gain=args.gain, rr_dwell_s=args.rr_dwell,
                 window_s=args.window, margin_db=args.margin, log_path=args.log,
                 simulated=args.sim,
                 mask_mhz=args.mask, mode=args.mode, dwell=args.dwell, recorder=recorder,
                 patrol_path=args.patrol_file, waterfall_log=waterfall_log,
                 history_exporter=history_exporter),
          args.http, args.bind, markers_path=args.markers)


if __name__ == "__main__":
    main()
