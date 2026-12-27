import unittest

import numpy as np

from ismviz.analyzer import BANDS, Analyzer, tune_plan
from ismviz.espsdr import EspSdr, SdrError
from ismviz.recorder import Recorder
from ismviz.sim import Emitter, SimPort

RATE = 40_000_000


def device(emitters, seed=1):
    sdr = EspSdr(SimPort(emitters, seed=seed))
    sdr.sync()
    sdr.identify()
    return sdr


def measure(emitters, sweeps=600, band="2g4"):
    sdr = device(emitters)
    analyzer = Analyzer(BANDS[band], RATE, window_s=1e9)
    for sweep in range(sweeps):
        for index, center in enumerate(analyzer.centers):
            sdr.tune(center)
            analyzer.add(index, sdr.capture(4096, RATE), float(sweep))
    return analyzer, analyzer.stats()


def channel(stats, number):
    return next(u for n, _, u in stats["channels"] if n == number)


class ProtocolTest(unittest.TestCase):
    def test_identify(self):
        sdr = device(())
        self.assertEqual(sdr.max_samples, 16380)
        self.assertIn(RATE, sdr.limits["rates"])

    def test_tone_above_the_tuned_frequency_stays_above(self):
        sdr = device((Emitter("tone", 2447, 0.2, 1.0, 1.0, 40),))
        sdr.tune(2442)
        iq = sdr.capture(4096, RATE)
        peak = np.fft.fftfreq(len(iq), 1 / RATE)[np.argmax(np.abs(np.fft.fft(iq)))]
        self.assertAlmostEqual(peak / 1e6, 5.0, delta=0.2)

    def test_damaged_payload_is_rejected(self):
        port = SimPort(())
        sdr = EspSdr(port)
        original = port.read

        def corrupt(count):
            data = bytearray(original(count))
            if count > 1000:
                data[0] ^= 1
            return bytes(data)

        port.read = corrupt
        with self.assertRaisesRegex(SdrError, "CRC"):
            sdr.capture(4096, RATE)

    def test_error_reply_raises(self):
        with self.assertRaisesRegex(SdrError, "ERR"):
            device(()).command("NOPE")


class PlanTest(unittest.TestCase):
    def test_tunings_cover_each_band(self):
        for name, band in BANDS.items():
            centers = tune_plan(band.lo, band.hi, 32)
            covered_to = band.lo
            for center in centers:
                self.assertLessEqual(center - 16, covered_to + 1e-9, name)
                covered_to = center + 16
            self.assertGreaterEqual(covered_to, band.hi, name)

    def test_window_bands_tile_the_trustworthy_offset_window(self):
        # Outside the 2.4 GHz design band only offsets -14..+3 MHz around
        # each tuning are trustworthy (measured notch/image beyond +3);
        # the plan must tile that window and observe every cell.
        for name, band in BANDS.items():
            if band.window is None:
                continue
            centers = tune_plan(band.lo, band.hi, 44, band.window)
            covered_to = band.lo
            for center in centers:
                self.assertLessEqual(center + band.window[0], covered_to + 0.51, name)
                covered_to = max(covered_to, center + band.window[1])
            self.assertGreaterEqual(covered_to, band.hi - 0.51, name)
            analyzer = Analyzer(band, 80_000_000)
            seen = np.zeros(len(analyzer.freqs), dtype=bool)
            for segment in analyzer.segments:
                seen[segment.cells] = True
            self.assertTrue(seen.all(), name)

    def test_default_80_msps_plan_needs_two_tunings_and_covers_the_band(self):
        analyzer = Analyzer(BANDS["2g4"], 80_000_000)
        self.assertEqual((len(analyzer.centers), analyzer.nfft), (2, 512))
        seen = np.zeros(len(analyzer.freqs), dtype=bool)
        for segment in analyzer.segments:
            seen[segment.cells] = True
        self.assertTrue(seen.all())

    def test_every_frequency_cell_is_observed(self):
        _, stats = measure((), sweeps=2)
        self.assertFalse(np.isnan(stats["occupancy"]).any())


class SpectrumModeTest(unittest.TestCase):
    def test_on_chip_spectra_recover_the_duty_cycle(self):
        sdr = device((Emitter("wifi", 2437, 17, 0.4, 1.0e-3, 22),))
        analyzer = Analyzer(BANDS["2g4"], 80_000_000, window_s=1e9)
        analyzer.set_nfft(256)
        for _ in range(60):
            for index in range(len(analyzer.centers)):
                analyzer.acquire(sdr, index, 4096, "spec")
        stats = analyzer.stats()
        self.assertAlmostEqual(channel(stats, 6), 0.4, delta=0.05)
        self.assertLess(channel(stats, 13), 0.02)


class LookModeTest(unittest.TestCase):
    def test_single_fft_looks_recover_the_duty_cycle_and_level(self):
        sdr = device((Emitter("wifi", 2437, 17, 0.4, 1.0e-3, 22),))
        analyzer = Analyzer(BANDS["2g4"], 80_000_000, window_s=1e9)
        self.assertEqual(analyzer.use_mode(sdr), "look")
        self.assertEqual(analyzer.nfft, 256)
        for _ in range(12):
            for index in range(len(analyzer.centers)):
                analyzer.acquire(sdr, index, 512, "look")
        stats = analyzer.stats()
        self.assertAlmostEqual(channel(stats, 6), 0.4, delta=0.06)
        self.assertLess(channel(stats, 13), 0.03)

    def test_packed_levels_match_the_iq_of_the_same_signal(self):
        sdr = device((Emitter("tone", 2427, 0.2, 1.0, 1.0, 40),))
        sdr.tune(2422)
        power = sdr.looks(20, 256, 80_000_000, 70)
        peak = np.argmax(power.mean(axis=0))
        self.assertAlmostEqual((peak - 128) * 80 / 256, 5.0, delta=0.4)
        self.assertGreater(10 * np.log10(power[:, peak].mean() / np.median(power[power > 0])), 30)
        self.assertEqual(int(np.count_nonzero(power[0])), 141)

    def test_every_receive_method_puts_a_signal_on_the_same_side(self):
        sdr = device((Emitter("tone", 2432, 0.2, 1.0, 1.0, 40),))
        sdr.tune(2422)
        iq = sdr.capture(4096, 80_000_000)
        offset = np.fft.fftfreq(len(iq), 1 / 80e6)[np.argmax(np.abs(np.fft.fft(iq)))] / 1e6
        self.assertAlmostEqual(offset, 10.0, delta=0.4)
        for power in (sdr.looks(20, 256, 80_000_000, 70), sdr.spectra(20, 256, 80_000_000)[0]):
            self.assertAlmostEqual((np.argmax(power.mean(axis=0)) - 128) * 80 / 256, 10.0, delta=0.4)


class MaxHoldTest(unittest.TestCase):
    def measure(self, emitters, dwell):
        sdr = device(emitters)
        analyzer = Analyzer(BANDS["2g4"], 80_000_000, window_s=1e9, dwell=dwell)
        analyzer.use_mode(sdr)
        for _ in range(12):
            for index in range(len(analyzer.centers)):
                seen, _ = analyzer.acquire(sdr, index, 512, "look")
        return analyzer.stats(), seen

    def test_noise_stays_idle_and_coverage_grows(self):
        single, seen_single = self.measure((), 1)
        held, seen_held = self.measure((), 16)
        self.assertEqual(seen_held, 16 * seen_single)
        self.assertLess(max(u for _, _, u in held["channels"]), 0.03)
        self.assertLess(np.nanmean(held["occupancy"]), 0.01)
        # The floor is mean noise (raised by about 1.6 dB for 16 FFTs), not the higher maxima.
        self.assertAlmostEqual(np.nanmedian(held["floor_db"]) - np.nanmedian(single["floor_db"]), 1.6, delta=0.8)

    def test_a_weak_tone_and_a_duty_cycle_are_still_seen(self):
        stats, _ = self.measure((Emitter("wifi", 2437, 17, 0.4, 1.0e-3, 22),), 16)
        self.assertAlmostEqual(channel(stats, 6), 0.4, delta=0.07)
        self.assertLess(channel(stats, 13), 0.03)

    def test_old_firmware_is_refused(self):
        sdr = device(())
        sdr.caps.discard("LOOKMAX")
        analyzer = Analyzer(BANDS["2g4"], 80_000_000, dwell=4)
        with self.assertRaises(ValueError):
            analyzer.use_mode(sdr)

    def test_default_dwell_is_four_where_the_firmware_can(self):
        analyzer = Analyzer(BANDS["2g4"], 80_000_000)
        for caps_without, mode, expected in (((), "auto", 4), ((), "cap", 1), (("LOOKMAX",), "auto", 1),
                                             (("LOOK", "LOOKMAX"), "auto", 1)):
            sdr = device(())
            sdr.caps -= set(caps_without)
            analyzer.use_mode(sdr, mode)
            self.assertEqual(analyzer.dwell, expected, (caps_without, mode))


class PeakHoldDecayTest(unittest.TestCase):
    def test_peak_holds_a_minute_then_falls_and_recaptures(self):
        analyzer = Analyzer(BANDS["2g4"], 80_000_000, window_s=1e9)
        analyzer.set_nfft(256)

        def feed(peak_power, t):
            power = np.full((4, 256), 1e-6)
            power[:, 128 + 16] = peak_power  # 5 MHz above the 2422 tuning
            analyzer.add_power(0, power, np.full(4, t), 1)
            return np.nanmax(analyzer.stats(now=t)["max_db"])

        strong = feed(1e-2, 1000.0)
        feed(1e-6, 1030.0)  # quiet again, still inside the hold
        self.assertAlmostEqual(np.nanmax(analyzer.stats(now=1059.0)["max_db"]), strong, delta=0.1)
        # 10 s past the hold: fallen 10 dB at 1 dB/s.
        self.assertAlmostEqual(np.nanmax(analyzer.stats(now=1070.0)["max_db"]), strong - 10, delta=0.6)
        # A burst 10 dB under the old peak is above the falling trace
        # (strong - 15 by then), so it is captured and held afresh.
        medium = feed(1e-3, 1075.0)
        self.assertAlmostEqual(medium, strong - 10, delta=0.6)
        self.assertAlmostEqual(np.nanmax(analyzer.stats(now=1130.0)["max_db"]), medium, delta=0.1)
        self.assertAlmostEqual(np.nanmax(analyzer.stats(now=1140.0)["max_db"]), medium - 5, delta=0.6)


class ExtraBandTest(unittest.TestCase):
    def test_dect_band_has_one_tuning_and_the_measured_carrier(self):
        analyzer = Analyzer(BANDS["dect"], 80_000_000, window_s=1e9)
        # Centre sits 14 MHz above the lowest carrier so every carrier is
        # inside the trustworthy -14..+3 MHz offset window.
        self.assertEqual(analyzer.centers, [1906])
        self.assertTrue(any(abs(mhz - 1902.528) < 1e-9 for _, mhz in BANDS["dect"].channels))
        power = np.full((8, 256), 1e-7)
        analyzer.set_nfft(256)
        analyzer.add_power(0, power, np.arange(8, dtype=float), 1)
        stats = analyzer.stats(now=8.0)
        self.assertEqual(len(stats["channels"]), 7)

    def test_band_change_applies_preset_gain_and_masks(self):
        from ismviz.server import Engine

        class FakeSdr:
            chip = "ESP32SDR"
            caps = {"LOOK", "LOOKMAX"}
            def command(self, text):
                return "OK"

        engine = Engine(connect=lambda: None, band="2g4")
        engine._set_band(FakeSdr(), "dect")
        self.assertEqual(engine.band_name, "dect")
        self.assertEqual(engine.gain, 25)  # DECT preset
        self.assertFalse(engine.analyzer.masked.any())  # no crystal harmonic in band
        engine._set_band(FakeSdr(), "lte_b40")
        masked = [round(float(engine.analyzer.freqs[i]))
                  for i in engine.analyzer.masked.nonzero()[0]]
        self.assertIn(2320, masked)
        engine._set_band(FakeSdr(), "2g4")
        self.assertEqual(engine.band_name, "2g4")
        self.assertEqual(engine.gain, 20)  # Wi-Fi preset


class NoiseOnlyTest(unittest.TestCase):
    def test_noise_is_not_called_busy_whatever_the_averaging(self):
        rng = np.random.default_rng(1)
        for samples, nfft, avg in ((4096, 512, 4), (512, 512, 1), (256, 256, 1)):
            analyzer = Analyzer(BANDS["2g4"], 80_000_000, nfft=nfft, avg=avg, window_s=1e9)
            for look in range(200):
                for index in range(len(analyzer.centers)):
                    noise = rng.standard_normal(samples) + 1j * rng.standard_normal(samples)
                    analyzer.add(index, 0.01 * noise, look)
            busy = [u for _, _, u in analyzer.stats()["channels"]]
            self.assertLess(max(busy), 0.05, (samples, nfft, avg, busy))


class WaterfallRowTest(unittest.TestCase):
    def test_a_row_keeps_the_peak_of_all_looks_since_the_previous_row(self):
        analyzer = Analyzer(BANDS["2g4"], 80_000_000)
        rng = np.random.default_rng(1)
        quiet = 0.001 * (rng.standard_normal(512) + 1j * rng.standard_normal(512))
        tone = quiet + 0.5 * np.exp(2j * np.pi * 5e6 / 80e6 * np.arange(512))
        cell = np.argmin(np.abs(analyzer.freqs - (analyzer.centers[0] + 5.0)))
        analyzer.add(0, tone, 1.0)
        analyzer.add(0, quiet, 1.1)
        first = analyzer.stats()["now_db"][cell]
        analyzer.add(0, quiet, 1.2)
        second = analyzer.stats()["now_db"][cell]
        self.assertGreater(first - second, 30)


class OccupancyTest(unittest.TestCase):
    def test_noise_only_reads_idle(self):
        _, stats = measure((), sweeps=100)
        self.assertLess(stats["occupancy"].max(), 0.01)
        self.assertLess(max(u for _, _, u in stats["channels"]), 0.01)

    def test_duty_cycle_is_recovered(self):
        for duty in (0.1, 0.5):
            _, stats = measure((Emitter("wifi", 2437, 17, duty, 1.0e-3, 22),))
            self.assertAlmostEqual(channel(stats, 6), duty, delta=0.04)
            self.assertLess(channel(stats, 13), 0.02)

    def test_constant_carrier_is_not_absorbed_into_the_floor(self):
        analyzer, stats = measure((Emitter("cw", 2476, 1.0, 1.0, 1.0, 20),), sweeps=50)
        cell = np.argmin(np.abs(analyzer.freqs - 2476))
        self.assertGreater(stats["occupancy"][cell], 0.95)

    def test_masked_spur_is_not_counted(self):
        # A narrow line like the one measured on the board.
        sdr = device((Emitter("spur", 2440, 0.1, 1.0, 1.0, 30),))
        analyzer = Analyzer(BANDS["2g4"], RATE, window_s=1e9, mask_mhz=(2440,))
        for sweep in range(20):
            for index, center in enumerate(analyzer.centers):
                sdr.tune(center)
                analyzer.add(index, sdr.capture(4096, RATE), float(sweep))
        stats = analyzer.stats()
        self.assertTrue(np.isnan(stats["occupancy"][analyzer.masked]).all())
        self.assertLess(channel(stats, 6), 0.02)

    def test_always_busy_wide_signal_still_reads_busy(self):
        _, stats = measure((Emitter("wifi", 2437, 17, 1.0, 1.0, 22),), sweeps=50)
        self.assertGreater(channel(stats, 6), 0.98)


class RecorderTest(unittest.TestCase):
    def test_minute_aggregates_and_hourly_readout(self):
        import os
        import tempfile
        path = tempfile.mktemp(suffix=".db")
        try:
            recorder = Recorder(path, [1, 6, 11])
            base = 1766707200  # 2025-12-26 00:00 UTC = 09:00 JST
            for s in range(180):
                recorder.add(base + s, [0.1, 0.5 if s < 60 else 0.2, None])
            points = recorder.series(base, base + 180, 60)["points"]
            self.assertEqual([p["util"] for p in points],
                             [[0.1, 0.5], [0.1, 0.2], [0.1, 0.2]])
            hours = [h for h in recorder.hourly(base, base + 86400, 540)["hours"]
                     if h["days"]]
            self.assertEqual([(h["hour"], h["util"]) for h in hours],
                             [(9, [0.1, 0.3])])
            # Reopening keeps the record; a partial minute merges, not doubles.
            recorder.close()
            recorder = Recorder(path, [1, 6, 11])
            recorder.add(base + 180, [0.4, 0.4, 0.4])
            self.assertEqual(recorder.coverage()["minutes"], 4)
            recorder.close()
        finally:
            for suffix in ("", "-wal", "-shm"):
                if os.path.exists(path + suffix):
                    os.unlink(path + suffix)


class RecorderBatchTest(unittest.TestCase):
    def test_minutes_batched_until_interval_or_readout(self):
        import os
        import sqlite3
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.db")
            recorder = Recorder(path, [1, 6, 11])
            base = 1766707200
            for minute in range(5):
                recorder.add(base + minute * 60, [0.1, 0.2, 0.3])
            # 5 completed minutes are still only in memory.
            probe = sqlite3.connect(path)
            self.assertEqual(probe.execute(
                "SELECT COUNT(*) FROM minute_channel").fetchone()[0], 0)
            # Crossing the 10-minute commit interval writes them.
            recorder.add(base + 11 * 60, [0.1, 0.2, 0.3])
            self.assertGreater(probe.execute(
                "SELECT COUNT(*) FROM minute_channel").fetchone()[0], 0)
            probe.close()
            # Read-back still flushes the partial current minute.
            self.assertEqual(recorder.coverage()["minutes"], 6)
            recorder.close()


class RecorderBandTest(unittest.TestCase):
    def test_bands_record_side_by_side_and_old_schema_migrates(self):
        import os
        import sqlite3
        import tempfile
        path = tempfile.mktemp(suffix=".db")
        base = 1766707200
        try:
            # A database from before the band column existed.
            conn = sqlite3.connect(path)
            conn.execute(
                "CREATE TABLE minute_channel (ts INTEGER NOT NULL,"
                " channel INTEGER NOT NULL, n INTEGER NOT NULL,"
                " util_sum REAL NOT NULL, util_max REAL NOT NULL,"
                " PRIMARY KEY (ts, channel)) WITHOUT ROWID")
            conn.execute("INSERT INTO minute_channel VALUES (?, 6, 60, 30.0, 0.9)",
                         (base,))
            conn.commit(); conn.close()

            recorder = Recorder(path, [1, 6, 11])
            # The migrated row reads back as the Wi-Fi band.
            points = recorder.series(base, base + 60, 60)["points"]
            self.assertEqual(points[0]["util"], [0.5])
            # DECT carriers record in the same minute without colliding.
            for s in range(60):
                recorder.add(base + 60 + s, [0.02, 0.08], band="dect",
                             channels=[4, 5])
                recorder.add(base + 60 + s, [0.1, 0.2, 0.3])
            dect = recorder.series(base, base + 180, 60, band="dect")
            self.assertEqual(dect["channels"], [4, 5])
            self.assertEqual(dect["points"][0]["util"], [0.02, 0.08])
            wifi = recorder.series(base, base + 180, 60)
            self.assertEqual(wifi["points"][1]["util"], [0.1, 0.2, 0.3])
            self.assertEqual(recorder.coverage("dect")["minutes"], 1)
            recorder.close()
        finally:
            for suffix in ("", "-wal", "-shm"):
                if os.path.exists(path + suffix):
                    os.unlink(path + suffix)


class CommandModelTest(unittest.TestCase):
    def test_logger_holds_command_and_retakes_it(self):
        from ismviz.server import BAND_GAIN, ROUND_ROBIN_BANDS, Engine
        engine = Engine(connect=lambda: None, band="2g4")
        self.assertEqual(engine.command, "logger")
        # Without force, nobody overrides the Logger's patrol.
        ok, who = engine.request({"band": "dect"}, client_id="browser", name="ブラウザ")
        self.assertFalse(ok)
        self.assertIn("Logger", who)
        # Taking command requires force; then operations flow.
        ok, _ = engine.request({"band": "dect"}, client_id="browser",
                               name="ブラウザ", force=True)
        self.assertTrue(ok)
        self.assertEqual(engine.command, "operator")
        ok, _ = engine.request({"gain": 40}, client_id="muse", name="Muse")
        self.assertFalse(ok)
        # Release hands command back to the Logger.
        engine.request({}, client_id="browser", release=True)
        self.assertEqual(engine.command, "logger")
        # Round-robin order and preset coverage.
        engine.band_name = ROUND_ROBIN_BANDS[-1]
        self.assertEqual(engine._next_band(), ROUND_ROBIN_BANDS[0])
        for band in ROUND_ROBIN_BANDS:
            self.assertIn(band, BAND_GAIN)


class MarkerGroupTest(unittest.TestCase):
    def test_defaults_valid_and_bad_docs_rejected(self):
        from ismviz.server import DEFAULT_MARKERS, MarkerStore, validate_markers
        self.assertTrue(validate_markers(DEFAULT_MARKERS))
        ble = {item["label"]: item["mhz"]
               for group in DEFAULT_MARKERS["groups"]
               for element in group["elements"]
               for item in element.get("items", [])}
        self.assertEqual(ble["BLE37"], 2402)
        self.assertEqual(ble["BLE38"], 2426)
        self.assertEqual(ble["BLE39"], 2480)
        self.assertEqual(ble["BLE0"], 2404)
        self.assertEqual(ble["BLE10"], 2424)
        self.assertEqual(ble["BLE11"], 2428)
        self.assertEqual(ble["BLE36"], 2478)
        ntn = {element["label"]: (element["lo"], element["hi"])
               for group in DEFAULT_MARKERS["groups"]
               if group["name"] == "衛星ダイレクト (NTN)"
               for element in group["elements"]}
        self.assertEqual(ntn["DCM NTN↓"], (2130, 2135))
        self.assertEqual(ntn["DCM NTN↑"], (1940, 1945))
        self.assertEqual(ntn["KDD NTN↓"], (2110, 2115))
        self.assertEqual(ntn["KDD NTN↑"], (1920, 1925))
        self.assertEqual(ntn["SBM NTN↓"], (2165, 2170))
        self.assertEqual(ntn["SBM NTN↑"], (1975, 1980))
        self.assertFalse(validate_markers({"groups": [
            {"name": "x", "elements": [{"type": "bracket", "lo": 1, "hi": 2,
                                        "dash": "yes"}]}]}))
        self.assertFalse(validate_markers({"groups": []}))
        self.assertFalse(validate_markers({"groups": [
            {"name": "x", "elements": [{"type": "bracket", "lo": 10, "hi": 5}]}]}))
        self.assertFalse(validate_markers({"groups": [
            {"name": "x", "elements": [{"type": "tick", "mhz": 2402,
                                        "color": "red"}]}]}))
        self.assertFalse(validate_markers({"groups": [
            {"name": "x", "elements": []}, {"name": "x", "elements": []}]}))
        store = MarkerStore(None)
        self.assertTrue(store.save({"groups": [{"name": "mine", "elements": [
            {"type": "tick", "mhz": 2450, "label": "レンジ"}]}]}))
        self.assertEqual(store.doc["groups"][0]["name"], "mine")


class PatrolSequenceTest(unittest.TestCase):
    def test_parse_valid_and_invalid(self):
        from ismviz.server import parse_patrol
        seq = parse_patrol({"sequence": [
            {"band": "2g4", "gains": [10, 20, 30], "dwell": 60,
             "interleave": 1.0},
            {"band": "dect", "gain": 25}]})
        self.assertEqual(seq, [
            {"band": "2g4", "gains": [10, 20, 30], "dwell": 60,
             "interleave": 1.0},
            {"band": "dect", "gains": [25], "dwell": 60,
             "interleave": None}])
        for bad in (None, {}, {"sequence": []},
                    {"sequence": [{"band": "nope", "gain": 20}]},
                    {"sequence": [{"band": "2g4", "gains": []}]},
                    {"sequence": [{"band": "2g4", "gains": [82]}]},
                    {"sequence": [{"band": "2g4", "gains": [-1]}]},
                    {"sequence": [{"band": "2g4", "gain": True}]},
                    {"sequence": [{"band": "2g4", "gain": 20, "dwell": 5}]},
                    {"sequence": [{"band": "2g4", "gain": 20, "dwell": 3601}]},
                    {"sequence": [{"band": "2g4", "gains": [10, 20],
                                   "interleave": 0}]},
                    {"sequence": [{"band": "2g4", "gains": [10, 20],
                                   "interleave": -1}]},
                    {"sequence": [{"band": "2g4", "gains": [10, 20],
                                   "interleave": True}]},
                    {"sequence": [{"band": "2g4", "gains": [10, 20],
                                   "interleave": "1"}]},
                    {"sequence": [{"band": "2g4", "gains": [10, 20],
                                   "interleave": 3601}]},
                    {"sequence": [{"band": "2g4", "gain": 20}] * 65}):
            self.assertIsNone(parse_patrol(bad), bad)

    def test_default_sequence_rotates_around_preset(self):
        from ismviz.server import BAND_GAIN, ROUND_ROBIN_BANDS, \
            default_patrol_sequence
        seq = default_patrol_sequence(60)
        bands = [e for e in seq if "band" in e]
        self.assertEqual([e["band"] for e in bands], list(ROUND_ROBIN_BANDS))
        self.assertEqual(seq[-1], {"scan": [900, 3600],
                                   "dwell_per_segment": 2.0,
                                   "every_minutes": 60, "gain": 40})
        for entry in bands:
            preset = BAND_GAIN[entry["band"]]
            self.assertEqual(entry["gains"], sorted(set(
                min(55, max(5, preset + d)) for d in (-10, 0, 10))))
            self.assertEqual(entry["dwell"], 60)
            self.assertEqual(entry["interleave"], 1.0)

    def test_gain_rotation_and_reload(self):
        import json
        import os
        import tempfile
        import time
        from ismviz.server import Engine

        class FakeSdr:
            chip = "ESP32SDR"
            caps = {"LOOK", "LOOKMAX"}
            def command(self, text):
                return "OK"

        fd, path = tempfile.mkstemp(suffix=".json")
        try:
            with os.fdopen(fd, "w") as handle:
                json.dump({"sequence": [
                    {"band": "2g4", "gains": [10, 20], "dwell": 10},
                    {"band": "dect", "gain": 25, "dwell": 10}]}, handle)
            engine = Engine(connect=lambda: None, band="2g4",
                            patrol_path=path)
            sdr = FakeSdr()
            engine._apply_patrol_entry(sdr, 0)
            self.assertEqual((engine.band_name, engine.gain), ("2g4", 10))
            engine._patrol_advance(sdr)
            self.assertEqual((engine.band_name, engine.gain), ("dect", 25))
            engine._patrol_advance(sdr)  # revisit: next gain in rotation
            self.assertEqual((engine.band_name, engine.gain), ("2g4", 20))
            engine._patrol_advance(sdr)
            engine._patrol_advance(sdr)  # rotation wraps
            self.assertEqual((engine.band_name, engine.gain), ("2g4", 10))
            self.assertEqual(engine._next_band(), "dect")
            # A broken file falls back to the built-in default.
            with open(path, "w") as handle:
                handle.write("{not json")
            future = time.time() + 2
            os.utime(path, (future, future))
            engine._patrol_advance(sdr)
            self.assertEqual(len(engine._sequence()), 11)  # 10 bands + survey
        finally:
            os.unlink(path)


class SurveyTest(unittest.TestCase):
    class FakeSdr:
        chip = "ESP32SDR"
        caps = {"LOOK", "LOOKMAX"}
        def command(self, text):
            return "OK"

    def _engine(self, sequence):
        import json
        import os
        import tempfile
        from ismviz.server import Engine
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as handle:
            json.dump({"sequence": sequence}, handle)
        self.addCleanup(os.unlink, path)
        return Engine(connect=lambda: None, band="2g4", patrol_path=path)

    def test_centers_tile_the_range_with_the_sensitivity_window(self):
        from ismviz.server import survey_centers
        centers = survey_centers(900, 3600)
        self.assertEqual(len(centers), 159)
        self.assertLessEqual(centers[0] - 14, 900)
        self.assertGreaterEqual(centers[-1] + 3, 3600)
        for a, b in zip(centers, centers[1:]):
            # Windows [c-14, c+3] overlap or touch: no coverage gap.
            self.assertLessEqual(b - 14, a + 3 + 1)  # +1: whole-MHz rounding

    def test_parse_scan_entries_and_skip_invalid_ones(self):
        from ismviz.server import parse_patrol
        seq = parse_patrol({"sequence": [
            {"band": "2g4", "gain": 20},
            {"scan": [900, 3600], "dwell_per_segment": 2,
             "every_minutes": 60, "gain": 40},
            {"scan": [3600, 900]},          # reversed: skipped
            {"scan": [10, 3600]},           # out of range: skipped
            {"scan": [900, 3600], "dwell_per_segment": 0},
            {"scan": [900, 3600], "every_minutes": 0},
            {"scan": [900, 3600], "gain": 82},
            {"scan": "900-3600"}]})
        self.assertEqual(len(seq), 2)
        self.assertEqual(seq[1], {"scan": [900.0, 3600.0],
                                  "dwell_per_segment": 2.0,
                                  "every_minutes": 60, "gain": 40})
        # A sequence with no main band at all is still invalid.
        self.assertIsNone(parse_patrol(
            {"sequence": [{"scan": [900, 3600]}]}))
        # Defaults fill in omitted survey fields.
        seq = parse_patrol({"sequence": [{"band": "2g4", "gain": 20},
                                         {"scan": [1700, 2700]}]})
        self.assertEqual(seq[1]["gain"], 40)
        self.assertEqual(seq[1]["every_minutes"], 60)

    def test_survey_interrupts_between_visits_and_resumes(self):
        engine = self._engine([
            {"band": "2g4", "gain": 20, "dwell": 10},
            {"band": "dect", "gain": 25, "dwell": 10},
            {"scan": [900, 1000], "dwell_per_segment": 2,
             "every_minutes": 60, "gain": 40}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=0.0, now_wall=0.0)
        # First advance: survey is due (never run), interrupts before dect.
        engine._patrol_advance(sdr, now_mono=10.0, now_wall=10.0)
        self.assertEqual(engine.band_name, "survey")
        self.assertEqual(engine.gain, 40)
        centers = engine._survey["centers"]
        self.assertEqual(len(centers), 6)  # ceil(100/17)
        self.assertEqual(engine._next_band(), "dect")
        # Segment ticks every dwell; not before.
        self.assertFalse(engine._survey_tick(sdr, now_mono=11.9,
                                             now_wall=11.9))
        for i in range(1, len(centers)):
            self.assertTrue(engine._survey_tick(
                sdr, now_mono=10.0 + 2 * i, now_wall=10.0 + 2 * i))
            self.assertEqual(engine._survey["index"], i)
        # Last segment ends: back to the main patrol at dect.
        engine._survey_tick(sdr, now_mono=22.0, now_wall=22.0)
        self.assertIsNone(engine._survey)
        self.assertEqual((engine.band_name, engine.gain), ("dect", 25))
        # Not due again within the hour; due after it.
        engine._patrol_advance(sdr, now_mono=100.0, now_wall=100.0)
        self.assertEqual(engine.band_name, "2g4")
        engine._patrol_advance(sdr, now_mono=10.0 + 3600,
                               now_wall=10.0 + 3600)
        self.assertEqual(engine.band_name, "survey")

    def test_operator_aborts_survey_without_backlog(self):
        engine = self._engine([
            {"band": "2g4", "gain": 20, "dwell": 10},
            {"scan": [900, 1000], "dwell_per_segment": 2,
             "every_minutes": 60, "gain": 40}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=0.0, now_wall=0.0)
        engine._patrol_advance(sdr, now_mono=10.0, now_wall=10.0)
        self.assertEqual(engine.band_name, "survey")
        engine.request({}, client_id="browser", name="b", force=True)
        self.assertEqual(engine.command, "operator")
        engine._survey_tick(sdr, now_mono=11.0, now_wall=11.0)
        self.assertIsNone(engine._survey)
        # Next due is one period after the aborted start, not immediate.
        self.assertIsNone(engine._survey_due(11.0))
        self.assertIsNotNone(engine._survey_due(10.0 + 3600))

    def test_survey_row_embeds_in_full_range_axis(self):
        import numpy as np
        engine = self._engine([
            {"band": "2g4", "gain": 20, "dwell": 10},
            {"scan": [900, 3600], "dwell_per_segment": 2,
             "every_minutes": 60, "gain": 40}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=0.0, now_wall=0.0)
        engine._patrol_advance(sdr, now_mono=10.0, now_wall=10.0)
        row = engine._survey_row(np.full(len(engine.analyzer.freqs), -50.0))
        self.assertEqual(len(row), 5400)
        finite = np.flatnonzero(np.isfinite(row))
        # First segment covers 900..917 MHz = cells 0..33.
        self.assertEqual((finite[0], finite[-1]), (0, 33))


class InterleaveTest(unittest.TestCase):
    class FakeSdr:
        chip = "ESP32SDR"
        caps = {"LOOK", "LOOKMAX"}
        def command(self, text):
            return "OK"

    def _engine(self, sequence):
        import json
        import os
        import tempfile
        from ismviz.server import Engine
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as handle:
            json.dump({"sequence": sequence}, handle)
        self.addCleanup(os.unlink, path)
        return Engine(connect=lambda: None, band="2g4", patrol_path=path)

    def test_schedule_switches_each_period_and_keeps_gain_state(self):
        import time
        engine = self._engine([
            {"band": "2g4", "gains": [10, 20, 30], "dwell": 60,
             "interleave": 1.0}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=100.0, now_wall=1000.0)
        self.assertEqual(engine.gain, 10)
        first = engine.analyzer
        # Plant a history entry in gain 10's analyzer.
        seg = first.segments[0]
        seg.history.append((time.time(),
                            np.zeros((1, len(seg.cells)), dtype=np.float32)))
        self.assertFalse(engine._interleave_tick(
            sdr, now_mono=100.9, now_wall=1000.9))
        self.assertEqual(engine.gain, 10)
        self.assertTrue(engine._interleave_tick(
            sdr, now_mono=101.0, now_wall=1001.0))
        self.assertEqual(engine.gain, 20)
        self.assertIsNot(engine.analyzer, first)
        self.assertTrue(engine._interleave_tick(
            sdr, now_mono=102.0, now_wall=1002.0))
        self.assertEqual(engine.gain, 30)
        self.assertTrue(engine._interleave_tick(
            sdr, now_mono=103.0, now_wall=1003.0))
        self.assertEqual(engine.gain, 10)  # 3 s cycle wraps
        self.assertIs(engine.analyzer, first)  # state kept, not reset
        self.assertEqual(len(first.segments[0].history), 1)

    def test_without_interleave_gain_rotates_per_visit_only(self):
        engine = self._engine([
            {"band": "2g4", "gains": [10, 20], "dwell": 60},
            {"band": "dect", "gain": 25, "dwell": 60}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=0.0, now_wall=0.0)
        self.assertIsNone(engine._interleave)
        self.assertFalse(engine._interleave_tick(
            sdr, now_mono=1000.0, now_wall=1000.0))
        self.assertEqual(engine.gain, 10)
        engine._patrol_advance(sdr)
        engine._patrol_advance(sdr)  # revisit: next gain
        self.assertEqual((engine.band_name, engine.gain), ("2g4", 20))

    def test_segment_recording_excludes_settle_time(self):
        engine = self._engine([
            {"band": "2g4", "gains": [10, 20], "dwell": 60,
             "interleave": 1.0}])
        sdr = self.FakeSdr()
        added, sinces = [], []

        class FakeRecorder:
            def add(self, now, utils, band=None, channels=None, gain=-1):
                added.append((now, band, gain, list(utils)))

        engine.recorder = FakeRecorder()
        engine._band_since_wall = 0.0  # band long settled
        engine._apply_patrol_entry(sdr, 0, now_mono=0.0, now_wall=1000.0)
        engine.analyzer.stats = lambda since=None: (
            sinces.append(since),
            {"recent": [0.1] * 13,
             "channels": [(n, 0, 0.1) for n in range(1, 14)]})[1]
        # Segment ending 0.4 s after the switch: all inside the
        # 0.5 s settle exclusion, nothing recorded.
        self.assertFalse(engine._flush_gain_segment(1000.4))
        self.assertEqual(added, [])
        # A full 1 s segment records, with since = switch + 0.5 s.
        self.assertTrue(engine._flush_gain_segment(1001.0))
        self.assertEqual(sinces[-1], 1000.5)
        self.assertEqual(added[-1][1:3], ("2g4", 10))

    def test_manual_gain_stops_interleave_and_logger_resume_restarts(self):
        engine = self._engine([
            {"band": "2g4", "gains": [10, 20, 30], "dwell": 60,
             "interleave": 1.0}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=0.0, now_wall=0.0)
        self.assertIsNotNone(engine._interleave)
        engine.changes.put({"gain": 33})
        engine._apply_changes(sdr)
        self.assertIsNone(engine._interleave)  # manual gain stays fixed
        self.assertEqual(engine.gain, 33)
        self.assertFalse(engine._interleave_tick(
            sdr, now_mono=100.0, now_wall=100.0))
        # Command returns to the Logger: patrol entry re-applied,
        # interleaving resumes.
        engine.request({}, client_id="browser", name="b", force=True)
        engine.request({}, client_id="browser", release=True)
        self.assertTrue(engine._patrol_resume)
        engine._resume_patrol(sdr)
        self.assertIsNotNone(engine._interleave)
        self.assertIn(engine.gain, (10, 20, 30))


    def test_stop_and_reset_clear_composite_snapshots(self):
        engine = self._engine([
            {"band": "2g4", "gains": [10, 20, 30], "dwell": 60,
             "interleave": 1.0}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=0.0, now_wall=0.0)
        engine._gain_stats[("2g4", 10)] = {"stale": True}
        engine._gain_stats_at[("2g4", 10)] = 0.0
        engine._composite_state = {"previous": {"now_db": [0.0]}}
        # Manual gain stops the interleave: snapshots and held
        # composite values from before the hold must not be mixed
        # back in when the Logger resumes.
        engine.changes.put({"gain": 33})
        engine._apply_changes(sdr)
        self.assertEqual(engine._gain_stats, {})
        self.assertEqual(engine._gain_stats_at, {})
        self.assertEqual(engine._composite_state, {})
        engine._gain_stats[("2g4", 10)] = {"stale": True}
        engine._composite_state = {"previous": {"now_db": [0.0]}}
        engine.changes.put({"reset": True})
        engine._apply_changes(sdr)
        self.assertEqual(engine._gain_stats, {})
        self.assertEqual(engine._composite_state, {})

    def test_snapshot_timestamp_recorded_on_switch(self):
        engine = self._engine([
            {"band": "2g4", "gains": [10, 20, 30], "dwell": 60,
             "interleave": 1.0}])
        sdr = self.FakeSdr()
        engine._apply_patrol_entry(sdr, 0, now_mono=100.0,
                                   now_wall=1000.0)
        seg = engine.analyzer.segments[0]
        seg.history.append((1000.0, np.zeros(
            (1, len(seg.cells)), dtype=np.float32)))
        seg.peak = np.full(len(seg.cells), -68.0)
        self.assertTrue(engine._interleave_tick(
            sdr, now_mono=101.0, now_wall=1001.0))
        self.assertIn(("2g4", 10), engine._gain_stats)
        self.assertEqual(engine._gain_stats_at[("2g4", 10)], 101.0)


class ClientJsTest(unittest.TestCase):
    """stableAxisRange / Backfill rules, run under node if present."""

    def test_axis_and_backfill_do_not_oscillate(self):
        import os
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        script = r"""
const fs = require("fs"), vm = require("vm");
const store = {};
const sandbox = { console,
  localStorage: { getItem: k => store[k] ?? null,
                  setItem: (k, v) => { store[k] = v; },
                  removeItem: k => { delete store[k]; } } };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(
  "ismviz/static/client-config.js", "utf8")
  + ";globalThis.ClientConfig = ClientConfig;"
  + "globalThis.Backfill = Backfill;", sandbox);
const { ClientConfig, Backfill } = sandbox;
const assert = require("assert");
// Axis: target hi alternates across a 10 dB boundary with the
// interleave period; the displayed range must not follow it.
const state = {};
let range = ClientConfig.stableAxisRange(state, [-68, -12], 0);
assert.strictEqual(range.lo, -80);
assert.strictEqual(range.hi, 0);
for (let t = 1000; t <= 120000; t += 1000) {
  const peak = (t / 1000) % 3 === 0 ? -12 : -22;
  range = ClientConfig.stableAxisRange(state, [-68, peak], t);
  assert.strictEqual(range.hi, 0, "axis oscillated at " + t);
  assert.strictEqual(range.lo, -80);
}
// Sustained smaller data shrinks one step after the 30 s hold.
const state2 = {};
ClientConfig.stableAxisRange(state2, [-68, -2], 0);
range = ClientConfig.stableAxisRange(state2, [-68, -32], 1000);
assert.strictEqual(range.hi, 10);
range = ClientConfig.stableAxisRange(state2, [-68, -32], 31000);
assert.strictEqual(range.hi, 0);
// Backfill: peak seen by the high gain in a bucket is not
// overwritten by a later low-gain background row, and a bucket
// saturated at every gain holds the previous bucket's value.
const rows = [
  { band: "2g4", gain: 30, t: 0, kind: "now",
    values_db: [-68, -12] },
  { band: "2g4", gain: 10, t: 1, kind: "now",
    values_db: [-68, -57] },
  { band: "2g4", gain: 20, t: 2, kind: "now",
    values_db: [-68, -50] },
  { band: "2g4", gain: 10, t: 3, kind: "now",
    values_db: [-68, -2] },
  { band: "2g4", gain: 20, t: 4, kind: "now",
    values_db: [-68, -1] },
  { band: "2g4", gain: 30, t: 5, kind: "now",
    values_db: [-68, -0.5] },
];
const entries = Backfill.compositeRows(rows, "2g4", 20)
  .filter(e => !e.gap);
assert.strictEqual(entries.length, 2);
assert.ok(Math.abs(entries[0].now[1] - -21.5) < 1e-9,
          "peak overwritten: " + entries[0].now[1]);
assert.ok(Math.abs(entries[1].now[1] - -21.5) < 1e-9,
          "saturated bucket not held: " + entries[1].now[1]);
assert.ok(Math.abs(entries[0].now[0] - -77.5) < 1e-9);
assert.ok(Math.abs(entries[0].floor[0] - -68) < 1e-9);
console.log("js ok");
"""
        result = subprocess.run(
            [node, "-e", script], capture_output=True, text=True,
            cwd=os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))))
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("js ok", result.stdout)


class DisplayNormalizeTest(unittest.TestCase):
    def test_offset_uses_measured_coefficients(self):
        from ismviz.server import display_offset_db
        self.assertAlmostEqual(display_offset_db("dect", 35), 6.7)
        self.assertAlmostEqual(display_offset_db("dect", 15), -6.7)
        self.assertAlmostEqual(display_offset_db("2g4", 30), 9.5)
        self.assertAlmostEqual(display_offset_db("lte_b3", 45), 8.0)
        # Below-preset steps are smaller on the LTE bands
        # (measured 2026-12-27): uniform 0.8 overstates the
        # low-gain phase by ~3 dB.
        self.assertAlmostEqual(display_offset_db("lte_b3", 25), -4.2)
        self.assertAlmostEqual(display_offset_db("lte_b1", 25), -5.2)
        self.assertAlmostEqual(display_offset_db("lte_b1", 45), 8.2)
        self.assertAlmostEqual(display_offset_db("lte_b3_ul", 30), -6.7)
        self.assertAlmostEqual(display_offset_db("lte_b41", 50), 7.7)
        self.assertEqual(display_offset_db("2g4", 20), 0.0)
        self.assertEqual(display_offset_db("2g4", "auto"), 0.0)

    def test_signal_traces_shift_floor_and_occupancy_do_not(self):
        from ismviz.server import normalize_display
        message = {"config": {"display_offset_db": 6.7},
                   "now_db": [-20.0, None], "avg_db": [-30.0, -40.0],
                   "max_db": [-10.0, -12.0], "floor_db": [-68.0, -68.0],
                   "threshold_db": [-60.0, -60.0],
                   "occupancy": [0.5, 0.1]}
        shown = normalize_display(message)
        self.assertEqual(shown["now_db"], [-26.7, None])
        self.assertEqual(shown["avg_db"], [-36.7, -46.7])
        self.assertEqual(shown["max_db"], [-16.7, -18.7])
        # Floor is a gain-invariant digital floor: unshifted, so the
        # floor-relative waterfall contrast becomes gain-independent.
        self.assertEqual(shown["floor_db"], [-68.0, -68.0])
        self.assertEqual(shown["threshold_db"], [-60.0, -60.0])
        self.assertEqual(shown["occupancy"], [0.5, 0.1])
        self.assertEqual(message["now_db"], [-20.0, None])  # raw kept


class CompositeDisplayTest(unittest.TestCase):
    def _stats(self, now, occupancy, util):
        import numpy as np
        return {"now_db": np.array(now, dtype=float),
                "avg_db": np.array(now, dtype=float),
                "max_db": np.array(now, dtype=float),
                "floor_db": np.array([-68.0] * len(now)),
                "threshold_db": np.array([-60.0] * len(now)),
                "occupancy": np.array(occupancy, dtype=float),
                "channels": [(1, 2412.0, util)],
                "recent": [util], "looks": 10}

    def test_background_stable_signal_fresh_saturation_falls_back(self):
        from ismviz.server import composite_stats
        # 2g4 preset 20, coefficient 0.95: offsets -9.5/0/+9.5.
        # Bin 0: background at every gain (raw floor -68); the
        # composite must take the highest gain every time, so the
        # normalized background (-77.5) does not alternate.
        # Bin 1: signal; current gain (10) is fresh and unsaturated.
        # Bin 2: current gain saturated, fall back to highest
        # unsaturated gain (20 here; 30 is also saturated).
        low = self._stats([-68.0, -30.0, -1.0], [0.1, 0.2, 0.9], 0.1)
        mid = self._stats([-68.0, -21.0, -20.0], [0.2, 0.3, 0.8], 0.2)
        high = self._stats([-68.0, -12.0, -2.0], [0.9, 0.4, 1.0], 0.9)
        entries = [(10, low, True), (20, mid, False), (30, high, False)]
        out = composite_stats(entries, "2g4", 8.0)
        self.assertAlmostEqual(out["now_db"][0], -77.5)
        self.assertAlmostEqual(out["now_db"][1], -20.5)  # -30 + 9.5
        self.assertAlmostEqual(out["now_db"][2], -20.0)  # mid fallback
        # Occupancy and channel util are medians, not the current
        # gain's jumping values.
        self.assertAlmostEqual(out["occupancy"][0], 0.2)
        self.assertAlmostEqual(out["channels"][0][2], 0.2)
        self.assertAlmostEqual(out["floor_db"][0], -68.0)
        self.assertAlmostEqual(out["threshold_db"][0], -60.0)
        # Same composite when a different gain is current: the
        # background bin is identical (no 1 s alternation).
        entries2 = [(10, low, False), (20, mid, False), (30, high, True)]
        out2 = composite_stats(entries2, "2g4", 8.0)
        self.assertAlmostEqual(out2["now_db"][0], out["now_db"][0])

    def test_held_peak_survives_every_phase(self):
        from ismviz.server import composite_stats
        # Regression: a peak captured at the high gain (raw -12,
        # normalized -21.5) was overwritten in other phases by the
        # current gain's background-ish max (raw -57, just above
        # the floor+8 gate, normalized -47.5), so the max trace
        # fell ~26 dB every interleave cycle.  The composite must
        # be identical whichever gain is current, for every trace.
        def stats(now, avg, peak, occ):
            return {"now_db": np.array(now, dtype=float),
                    "avg_db": np.array(avg, dtype=float),
                    "max_db": np.array(peak, dtype=float),
                    "floor_db": np.array([-68.0, -68.0]),
                    "threshold_db": np.array([-60.0, -60.0]),
                    "occupancy": np.array(occ, dtype=float),
                    "channels": [(1, 2412.0, occ[0])],
                    "recent": [occ[0]], "looks": 10}
        per_gain = [
            (10, stats([-68.0, -40.0], [-68.0, -45.0],
                       [-68.0, -57.0], [0.0, 0.1])),
            (20, stats([-68.0, -31.0], [-68.0, -36.0],
                       [-68.0, -50.0], [0.0, 0.2])),
            (30, stats([-68.0, -20.0], [-68.0, -27.0],
                       [-68.0, -12.0], [0.0, 0.3])),
        ]
        outputs = []
        for current in (10, 20, 30):
            entries = [(gain, s, gain == current)
                       for gain, s in per_gain]
            outputs.append(composite_stats(entries, "2g4", 8.0))
        for key in ("now_db", "avg_db", "max_db", "floor_db",
                    "threshold_db", "occupancy"):
            for out in outputs[1:]:
                np.testing.assert_allclose(out[key], outputs[0][key])
        # Held peak and burst now come from the gain that saw them;
        # avg is the median candidate; background is the highest
        # gain's normalized floor in every phase.
        self.assertAlmostEqual(outputs[0]["max_db"][1], -21.5)
        self.assertAlmostEqual(outputs[0]["now_db"][1], -29.5)
        self.assertAlmostEqual(outputs[0]["avg_db"][1], -36.0)
        self.assertAlmostEqual(outputs[0]["max_db"][0], -77.5)

    def test_noise_peak_is_not_a_signal_candidate(self):
        from ismviz.server import composite_stats
        # Raw noise peaks sit at floor+9..11 in every gain
        # (measured 2026-12-27); with a floor+8 gate the maximum
        # normalized candidate would be the low gain's noise peak
        # inflated by its offset (-57 + 9.5 = -47.5).  The peak
        # gate (floor+14) leaves the bin as background from the
        # highest gain in every phase.
        per_gain = [(10, self._stats([-57.0], [0.0], 0.0)),
                    (20, self._stats([-57.0], [0.0], 0.0)),
                    (30, self._stats([-57.0], [0.0], 0.0))]
        for current in (10, 20, 30):
            entries = [(g, s, g == current) for g, s in per_gain]
            out = composite_stats(entries, "2g4", 8.0)
            self.assertAlmostEqual(out["max_db"][0], -66.5)
            self.assertAlmostEqual(out["now_db"][0], -66.5)

    def test_saturated_bin_holds_previous_value(self):
        from ismviz.server import composite_stats
        state = {}
        entries = [(10, self._stats([-30.0], [0.5], 0.5), True),
                   (20, self._stats([-21.0], [0.5], 0.5), False),
                   (30, self._stats([-12.0], [0.5], 0.5), False)]
        out = composite_stats(entries, "2g4", 8.0, state=state,
                              now_mono=100.0, period_s=1.0)
        self.assertAlmostEqual(out["now_db"][0], -20.5)
        # Now saturated at every gain: the bin stops updating and
        # keeps the previous composite instead of showing a clipped
        # reading that depends on the phase.
        saturated = [(10, self._stats([-2.0], [1.0], 1.0), False),
                     (20, self._stats([-1.0], [1.0], 1.0), True),
                     (30, self._stats([-0.5], [1.0], 1.0), False)]
        out = composite_stats(saturated, "2g4", 8.0, state=state,
                              now_mono=101.0, period_s=1.0)
        self.assertAlmostEqual(out["now_db"][0], -20.5)
        self.assertAlmostEqual(out["max_db"][0], -20.5)
        # Without a previous value, seed from the lowest gain
        # (least clipped): -2 + 9.5.
        out = composite_stats(saturated, "2g4", 8.0)
        self.assertAlmostEqual(out["now_db"][0], 7.5)

    def test_max_falls_at_decay_rate_not_in_a_cliff(self):
        from ismviz.server import composite_stats
        state = {}
        peak = [(10, self._stats([-57.0], [0.1], 0.1), False),
                (20, self._stats([-50.0], [0.1], 0.1), False),
                (30, self._stats([-12.0], [0.1], 0.1), True)]
        out = composite_stats(peak, "2g4", 8.0, state=state,
                              now_mono=0.0, period_s=1.0)
        self.assertAlmostEqual(out["max_db"][0], -21.5)
        # The peak candidate leaves the set (snapshot refreshed to
        # background): 1 s later the display may fall by the 1 dB
        # hold-decay rate, not to the background value.
        gone = [(gain, self._stats([-68.0], [0.0], 0.0), gain == 10)
                for gain in (10, 20, 30)]
        out = composite_stats(gone, "2g4", 8.0, state=state,
                              now_mono=1.0, period_s=1.0)
        self.assertAlmostEqual(out["max_db"][0], -22.5)
        out = composite_stats(gone, "2g4", 8.0, state=state,
                              now_mono=11.0, period_s=1.0)
        self.assertAlmostEqual(out["max_db"][0], -32.5)

    def test_floor_and_occupancy_do_not_step_with_phase(self):
        from ismviz.server import composite_stats
        # Per-gain floor/occupancy medians alternate as snapshots
        # refresh; the smoothed display must move only a fraction
        # of the step per publish and stay bounded under a
        # period-2 alternation instead of following it.
        state = {}
        def entries(floor, occ, current):
            out = []
            for gain in (10, 20, 30):
                s = self._stats([-68.0], [occ], occ)
                s["floor_db"] = np.array([floor])
                out.append((gain, s, gain == current))
            return out
        out = composite_stats(entries(-68.0, 0.2, 10), "2g4", 8.0,
                              state=state, now_mono=0.0, period_s=1.0)
        self.assertAlmostEqual(out["floor_db"][0], -68.0)
        floors = []
        for step in range(1, 13):
            floor, occ = (-66.0, 0.8) if step % 2 else (-68.0, 0.2)
            out = composite_stats(
                entries(floor, occ, (10, 20, 30)[step % 3]),
                "2g4", 8.0, state=state, now_mono=float(step),
                period_s=1.0)
            floors.append(out["floor_db"][0])
            self.assertGreater(out["occupancy"][0], 0.2)
            self.assertLess(out["occupancy"][0], 0.8)
        # Alternating +-2 dB target, 1 s publishes: ripple stays
        # well under the target swing once settled.
        self.assertLess(max(floors[-4:]) - min(floors[-4:]), 0.5)
        self.assertAlmostEqual(out["threshold_db"][0],
                               out["floor_db"][0] + 8.0)

    def test_state_resets_on_band_or_gain_set_change(self):
        from ismviz.server import composite_stats
        state = {}
        entries = [(10, self._stats([-30.0], [0.5], 0.5), True),
                   (30, self._stats([-12.0], [0.5], 0.5), False)]
        composite_stats(entries, "2g4", 8.0, state=state,
                        now_mono=0.0, period_s=1.0,
                        gains_key=(10, 20, 30))
        # A different band must not inherit the held value: with
        # every gain saturated it seeds from the lowest gain.
        saturated = [(25, self._stats([-2.0], [1.0], 1.0), True),
                     (45, self._stats([-1.0], [1.0], 1.0), False)]
        out = composite_stats(saturated, "lte_b3", 8.0, state=state,
                              now_mono=1.0, period_s=1.0,
                              gains_key=(25, 35, 45))
        # lte_b3 preset 35, below-preset coefficient 0.42:
        # -2 - (25-35)*0.42 = 2.2.
        self.assertAlmostEqual(out["now_db"][0], 2.2)

    def test_single_gain_is_not_composited(self):
        from ismviz.server import composite_stats
        only = self._stats([-68.0], [0.1], 0.1)
        self.assertIsNone(composite_stats([(20, only, True)], "2g4", 8.0))

    def test_first_segment_background_matches_composite(self):
        from ismviz.server import composite_stats
        # Only the low gain has data yet (first segment of a
        # visit): background must already sit at the highest
        # interleave gain's normalized level, or the trace steps
        # when the first snapshot arrives.
        only = self._stats([-68.0], [0.0], 0.0)
        out = composite_stats([(10, only, True)], "2g4", 8.0,
                              gains_key=(10, 20, 30))
        self.assertAlmostEqual(out["now_db"][0], -77.5)
        self.assertAlmostEqual(out["max_db"][0], -77.5)

    def test_select_display_picks_composite_or_raw(self):
        from ismviz.server import select_display
        message = {"config": {"display_offset_db": 9.5},
                   "now_db": [-77.5], "occupancy": [0.2],
                   "raw": {"now_db": [-68.0], "occupancy": [0.9]}}
        shown = select_display(message)
        self.assertEqual(shown["now_db"], [-77.5])
        self.assertNotIn("raw", shown)
        shown = select_display(message, composite=False)
        self.assertEqual(shown["now_db"], [-77.5])  # -68 - 9.5
        self.assertEqual(shown["occupancy"], [0.9])
        shown = select_display(message, normalize=False)
        self.assertEqual(shown["now_db"], [-68.0])  # raw dBFS


class RecorderGainTest(unittest.TestCase):
    def _cleanup(self, path):
        import os
        for suffix in ("", "-wal", "-shm", ".pre-gain.bak"):
            if os.path.exists(path + suffix):
                os.unlink(path + suffix)

    def test_gain_change_splits_the_minute_and_filters_readout(self):
        import tempfile
        path = tempfile.mktemp(suffix=".db")
        base = 1766707200
        try:
            recorder = Recorder(path, [1, 6, 11])
            for s in range(30):
                recorder.add(base + s, [0.1, 0.2, 0.3], gain=10)
            for s in range(30, 60):  # same minute, another gain
                recorder.add(base + s, [0.4, 0.5, 0.6], gain=20)
            recorder.add(base + 60, [0.7, 0.8, 0.9])  # legacy gain -1
            only10 = recorder.series(base, base + 120, 60, gain=10)
            self.assertEqual(only10["gain"], 10)
            self.assertEqual([p["util"] for p in only10["points"]],
                             [[0.1, 0.2, 0.3]])
            preset_legacy = recorder.series(base, base + 120, 60,
                                            gain=[20, -1])
            self.assertEqual([p["util"] for p in preset_legacy["points"]],
                             [[0.4, 0.5, 0.6], [0.7, 0.8, 0.9]])
            every = recorder.series(base, base + 120, 60, gain="all")
            self.assertEqual(every["points"][0]["util"], [0.25, 0.35, 0.45])
            self.assertEqual(recorder.coverage(gain=10)["minutes"], 1)
            recorder.close()
        finally:
            self._cleanup(path)

    def test_band_schema_migrates_to_gain_schema(self):
        import os
        import sqlite3
        import tempfile
        path = tempfile.mktemp(suffix=".db")
        base = 1766707200
        try:
            conn = sqlite3.connect(path)
            conn.execute(
                "CREATE TABLE minute_channel (band TEXT NOT NULL,"
                " ts INTEGER NOT NULL, channel INTEGER NOT NULL,"
                " n INTEGER NOT NULL, util_sum REAL NOT NULL,"
                " util_max REAL NOT NULL,"
                " PRIMARY KEY (band, ts, channel)) WITHOUT ROWID")
            conn.execute("INSERT INTO minute_channel VALUES"
                         " ('dect', ?, 4, 60, 1.2, 0.08)", (base,))
            conn.commit(); conn.close()

            recorder = Recorder(path, [1, 6, 11])
            self.assertTrue(os.path.exists(path + ".pre-gain.bak"))
            points = recorder.series(base, base + 60, 60, band="dect",
                                     gain=[25, -1])["points"]
            self.assertEqual(points[0]["util"], [0.02])  # row kept, gain -1
            recorder.add(base + 60, [0.1, 0.2, 0.3], gain=20)
            recorder.close()
            # Reopening is idempotent and keeps both eras.
            recorder = Recorder(path, [1, 6, 11])
            rows = recorder._conn.execute(
                "SELECT band, gain, COUNT(*) FROM minute_channel"
                " GROUP BY band, gain ORDER BY band, gain").fetchall()
            self.assertEqual(rows, [("2g4", 20, 3), ("dect", -1, 1)])
            recorder.close()
        finally:
            self._cleanup(path)



class WaterfallLogTest(unittest.TestCase):
    def _log(self, tmp, start, lossless_days=15):
        from ismviz.waterfall_log import WaterfallLog
        clock = [start]
        log = WaterfallLog(tmp, lossless_days=lossless_days,
                           now_fn=lambda: clock[0])
        return log, clock

    def test_lossless_round_trip_exact(self):
        import math
        import tempfile
        from ismviz.waterfall_log import iter_rows, quantize
        start = 1766707200.0  # 2026-12-26 09:00 JST
        with tempfile.TemporaryDirectory() as tmp:
            log, clock = self._log(tmp, start)
            rows_in = [
                (start, "2g4", 20, [-68.6, -14.75, 0.0, float("nan")]),
                (start + 1, "2g4", 30, [-68.4, -5.25, 2.5, -60.0]),
                (start + 2, "dect", 25, [-68.75, -21.0]),      # band+cells change
                (start + 3, "dect", 35, [-200.0, 99.0]),        # clamps
                (start + 4, "lte_b3", -1, [-61.13, -65.87, -66.0]),
            ]
            for ts, band, gain, values in rows_in:
                clock[0] = ts
                log.add(ts, band, gain, values)
            log.close()
            rows = list(iter_rows(tmp))
            self.assertEqual(len(rows), len(rows_in))
            for (ts, band, gain, values), row in zip(rows_in, rows):
                self.assertEqual((row["ts"], row["band"], row["gain"],
                                  row["kind"], row["mode"]),
                                 (ts, band, gain, "now", "lossless"))
                expected_q, _ = quantize(values, "lossless")
                self.assertEqual(row["q"], expected_q)  # exact
            self.assertTrue(math.isnan(rows[0]["values_db"][3]))
            self.assertEqual(rows[3]["values_db"], [-100.0, 27.75])  # clamped

    def _record_minute(self, log, clock, base):
        for i in range(60):
            clock[0] = base + i
            # -60 dB for 30 s, -50 dB for 30 s in cell 0
            log.add(base + i, "2g4", 20,
                    [-60.0 if i < 30 else -50.0, -70.0])

    def test_rolling_conversion_after_15_days(self):
        import os
        import tempfile
        from ismviz.waterfall_log import iter_rows
        start = 1766707200.0  # 2026-12-26 09:00 JST
        with tempfile.TemporaryDirectory() as tmp:
            log, clock = self._log(tmp, start)
            self._record_minute(log, clock, start)
            log.close()
            lossless = os.path.join(tmp, "2025-12-26.lossless.wfl")
            lossy = os.path.join(tmp, "2025-12-26.lossy.wfl")
            self.assertTrue(os.path.exists(lossless))
            # 14 days later the file is still within the newest 15.
            log, clock = self._log(tmp, start + 14 * 86400)
            log.close()
            self.assertTrue(os.path.exists(lossless))
            self.assertFalse(os.path.exists(lossy))
            # 15 days later it rolls over: converted, original deleted.
            log, clock = self._log(tmp, start + 15 * 86400)
            log.close()
            self.assertFalse(os.path.exists(lossless))
            self.assertTrue(os.path.exists(lossy))
            rows = list(iter_rows(tmp))
            avg = [r for r in rows if r["kind"] == "avg10"]
            peak = [r for r in rows if r["kind"] == "maxmin"]
            self.assertEqual([r["ts"] for r in avg],
                             [start + 10 * i for i in range(6)])
            self.assertEqual([r["values_db"][0] for r in avg],
                             [-60.0] * 3 + [-50.0] * 3)
            self.assertEqual(len(peak), 1)
            self.assertEqual(peak[0]["values_db"], [-50.0, -70.0])
            self.assertTrue(all(r["mode"] == "lossy" for r in rows))

    def test_lossy_mean_is_linear_power(self):
        import math
        import tempfile
        from ismviz.waterfall_log import iter_rows
        start = 1766707200.0
        with tempfile.TemporaryDirectory() as tmp:
            log, clock = self._log(tmp, start)
            for i in range(10):
                clock[0] = start + i
                log.add(start + i, "dect", 25,
                        [-60.0 if i % 2 == 0 else -50.0])
            log.close()
            log, clock = self._log(tmp, start + 15 * 86400)
            log.close()
            avg = [r for r in iter_rows(tmp) if r["kind"] == "avg10"]
            expected = 10 * math.log10((10 ** -6 + 10 ** -5) / 2)
            self.assertAlmostEqual(avg[0]["values_db"][0],
                                   round(expected), delta=0.51)

    def test_conversion_crash_after_rename_reconverts(self):
        # Simulate a crash after the lossy rename but before the
        # lossless original was deleted: both files exist.  The next
        # startup must finish the job without duplicating rows.
        import os
        import tempfile
        from ismviz.waterfall_log import iter_rows
        start = 1766707200.0
        with tempfile.TemporaryDirectory() as tmp:
            log, clock = self._log(tmp, start)
            self._record_minute(log, clock, start)
            log.close()
            log, clock = self._log(tmp, start + 15 * 86400)
            log.close()
            rows_before = list(iter_rows(tmp))
            # Recreate the lossless original next to the lossy file.
            log, clock = self._log(tmp, start)
            self._record_minute(log, clock, start)
            log.close()
            self.assertTrue(os.path.exists(
                os.path.join(tmp, "2025-12-26.lossless.wfl")))
            log, clock = self._log(tmp, start + 16 * 86400)
            log.close()
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "2025-12-26.lossless.wfl")))
            rows_after = list(iter_rows(tmp))
            self.assertEqual(len(rows_after), len(rows_before))

    def test_lossy_retention_prunes_old_lossy(self):
        import os
        import tempfile
        start = 1766707200.0
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("2024-01-01.lossy.wfl", "2025-12-25.lossy.wfl"):
                open(os.path.join(tmp, name), "wb").close()
            log, clock = self._log(tmp, start)
            log.close()
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "2024-01-01.lossy.wfl")))
            self.assertTrue(os.path.exists(
                os.path.join(tmp, "2025-12-25.lossy.wfl")))


class StaticExportTest(unittest.TestCase):
    def test_daily_export_and_index(self):
        import gzip
        import json
        import os
        import tempfile
        from ismviz.static_export import HistoryExporter
        base = 1798239600  # 2026-12-26 00:00 JST
        with tempfile.TemporaryDirectory() as tmp:
            recorder = Recorder(os.path.join(tmp, "db.sqlite"), [1, 6])
            for minute in range(3):
                for second in range(2):
                    recorder.add(base + minute * 60 + second,
                                 [0.1 * (minute + 1), 0.5],
                                 band="2g4", channels=[1, 6], gain=20)
            exporter = HistoryExporter(
                recorder, os.path.join(tmp, "history"))
            exporter.export_missing(now=base + 3600)
            doc = json.loads(gzip.decompress(open(
                os.path.join(tmp, "history", "2026-12-26.json.gz"),
                "rb").read()))
            self.assertEqual(doc["v"], 1)
            series = {(s[0], s[1], s[2]): s for s in doc["series"]}
            ch1 = series[("2g4", 20, 1)]
            self.assertEqual(ch1[3], base)          # t0
            self.assertEqual(ch1[4], [0, 60, 60])   # dt
            self.assertEqual(ch1[5], [2, 2, 2])     # n
            self.assertEqual(ch1[6], [1000, 2000, 3000])  # mean e4
            index = json.load(open(os.path.join(
                tmp, "history", "index.json")))
            self.assertEqual(index["days"], ["2026-12-26"])
            self.assertEqual(index["first"], base)
            # Periodic export is rate-limited.
            self.assertFalse(exporter.maybe_export(now=base + 3600))
            self.assertTrue(exporter.maybe_export(now=base + 4200))
            recorder.close()


class StaticDataServingTest(unittest.TestCase):
    def _serve(self, tmp):
        import os
        import threading
        from ismviz.server import Engine, make_server
        from ismviz.static_export import HistoryExporter
        from ismviz.waterfall_log import WaterfallLog
        recorder = Recorder(os.path.join(tmp, "db.sqlite"), [1])
        recorder.add(1798239600, [0.5], band="2g4", channels=[1],
                     gain=20)
        exporter = HistoryExporter(recorder, os.path.join(tmp, "history"))
        exporter.export_missing(now=1798239600 + 3600)
        wf = WaterfallLog(os.path.join(tmp, "waterfall"))
        wf.add(1798239600.0, "2g4", 20, [-60.0, -70.0])
        wf.close()
        # A private file that must never be served.
        open(os.path.join(tmp, "patrol.json"), "w").write("{}")
        engine = Engine(lambda: None, recorder=recorder,
                        waterfall_log=wf, history_exporter=exporter)
        import socket
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
        probe.close()
        server = make_server(engine, free_port, "127.0.0.1")
        thread = threading.Thread(target=server.serve_forever,
                                  daemon=True)
        thread.start()
        return server, recorder

    def test_static_files_range_and_old_api_gone(self):
        import http.client
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            server, recorder = self._serve(tmp)
            port = server.server_address[1]

            def get(path, headers=None):
                conn = http.client.HTTPConnection("127.0.0.1", port,
                                                  timeout=5)
                conn.request("GET", path, headers=headers or {})
                response = conn.getresponse()
                body = response.read()
                conn.close()
                return response, body

            response, body = get(
                "/data/waterfall/2026-12-26.lossless.wfl")
            self.assertEqual(response.status, 200)
            self.assertGreater(len(body), 13)
            etag = response.getheader("ETag")
            response, _ = get("/data/waterfall/2026-12-26.lossless.wfl",
                              {"If-None-Match": etag})
            self.assertEqual(response.status, 304)
            response, tail = get(
                "/data/waterfall/2026-12-26.lossless.wfl",
                {"Range": "bytes=-10"})
            self.assertEqual(response.status, 206)
            self.assertEqual(tail, body[-10:])
            self.assertTrue(response.getheader("Content-Range")
                            .endswith("/" + str(len(body))))
            response, _ = get(
                "/data/waterfall/2026-12-26.lossless.wfl",
                {"Range": "bytes=999999-"})
            self.assertEqual(response.status, 416)
            response, body = get("/data/history/2026-12-26.json.gz")
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Content-Encoding"),
                             "gzip")
            response, _ = get("/data/history/index.json")
            self.assertEqual(response.status, 200)
            # Nothing else under data/ is public; old APIs are gone.
            for path in ("/data/patrol.json",
                         "/data/waterfall/../patrol.json",
                         "/data/history/../../db.sqlite",
                         "/api/history", "/api/history.csv",
                         "/api/hourly", "/api/waterfall",
                         "/export.csv"):
                response, _ = get(path)
                self.assertEqual(response.status, 404, path)
            server.shutdown()
            recorder.close()


if __name__ == "__main__":
    unittest.main()
