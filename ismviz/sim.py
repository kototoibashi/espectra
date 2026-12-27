"""A fake serial port that speaks the ESP-SDR protocol over a synthetic ISM band.

Used to run and test the whole chain without a flashed board.
"""
import json
import struct
import time
import zlib
from dataclasses import dataclass

import numpy as np

from .espsdr import RATE_CODES

RATES = {code: rate for rate, code in RATE_CODES.items()}
NOISE_LSB = 2.5  # RMS per I/Q component


@dataclass(frozen=True)
class Emitter:
    name: str
    mhz: float
    width_mhz: float
    duty: float      # true fraction of time on the air
    burst_s: float   # mean packet length
    snr_db: float    # power spectral density above the noise floor


EMITTERS = (
    Emitter("Wi-Fi ch1", 2412, 17, 0.35, 1.0e-3, 22),
    Emitter("Wi-Fi ch6", 2437, 17, 0.10, 0.5e-3, 18),
    Emitter("Wi-Fi ch11", 2462, 17, 0.60, 2.0e-3, 25),
    Emitter("BLE adv 37", 2402, 1.5, 0.08, 0.4e-3, 22),
    Emitter("BLE adv 39", 2480, 1.5, 0.08, 0.4e-3, 22),
    Emitter("constant carrier", 2476, 1.0, 1.00, 1.0, 20),
    Emitter("Wi-Fi 5G ch36", 5180, 17, 0.25, 1.0e-3, 22),
    Emitter("Wi-Fi 5G ch149", 5745, 17, 0.50, 1.5e-3, 22),
)


class SimPort:
    def __init__(self, emitters=EMITTERS, seed=1, paced=False):
        self.emitters = emitters
        self.rng = np.random.default_rng(seed)
        self.paced = paced
        self.baudrate = 2_000_000
        self.freq = 2442
        self._out = bytearray()

    # -- pyserial surface -------------------------------------------------
    def write(self, data):
        for line in data.decode("ascii").split("\n"):
            if line:
                self._handle(line.split())
        return len(data)

    def readline(self):
        end = self._out.find(b"\n")
        return self.read(end + 1 if end >= 0 else len(self._out))

    def read(self, count):
        data = bytes(self._out[:count])
        del self._out[:count]
        return data

    @property
    def in_waiting(self):
        return len(self._out)

    def reset_input_buffer(self):
        self._out.clear()

    def flush(self):
        pass

    def close(self):
        pass

    # -- device behaviour -------------------------------------------------
    def _reply(self, text):
        self._out.extend((text + "\n").encode("ascii"))

    def _handle(self, words):
        name = words[0]
        if name == "SYNC":
            self._reply(" ".join(words))
        elif name == "INFO":
            self._reply("SIMSDR 6 burst 16380")
        elif name == "CAPS":
            self._reply("CAPS GAIN HWAGC RXLIMITS LPF SPEC LOOK LOOKMAX")
        elif name == "LIMITS?":
            limits = {"gain": [0, 76, 1], "bandwidth": [12, 67, 1, 0],
                      "rates": [80_000_000, 40_000_000, 16_000_000], "bits": [8, 10]}
            self._reply("LIMITS " + json.dumps(limits))
        elif name == "FREQ":
            self.freq = int(words[1])
            self._reply("OK")
        elif name in ("GAIN", "BANDWIDTH", "BAUD", "RELEASE"):
            self._reply("OK")
        elif name == "DC":
            self._reply("OK")
        elif name == "LOOK":
            dwell = int(words[5]) if len(words) > 5 else 1
            self._looks(int(words[1]), RATES[int(words[2])], int(words[3]), int(words[4]), dwell)
        elif name == "SPEC":
            self._spectra(int(words[1]), RATES[int(words[5])], int(words[6]))
        elif name == "CAP16":
            self._capture(int(words[1]), RATES[int(words[2])])
        else:
            self._reply("ERR command")

    def _spectra(self, milliseconds, rate, bins):
        """About 160 frames a second of three averaged FFTs, like the classic ESP32."""
        self._reply(f"SPEC {bins} {rate} 0 {self.freq}")
        window = np.hanning(bins)
        for sequence in range(max(1, int(milliseconds * 0.16))):
            x = np.conj(self.synthesize(3 * bins, rate, self.freq)).reshape(3, bins) / 128  # raw Q
            power = (np.abs(np.fft.fft(x * window, axis=1)) ** 2).mean(axis=0) / window.sum() ** 2
            codes = np.clip(np.round(2 * (10 * np.log10(power + 1e-20) + 84.3)), 0, 255)
            frame = struct.pack("<4sIQIHBBHBB", b"SPC1", sequence, 0, 3 * bins, 3, 0, 0, 0,
                                bins.bit_length() - 1, 2) + codes.astype(np.uint8).tobytes()
            self._out.extend(frame + struct.pack("<I", zlib.crc32(frame)))
        if self.paced:
            time.sleep(milliseconds / 1000)
        self._reply("SPECEND 0 0 0 0 0 0 0 0 0 0 0 0")

    def _looks(self, milliseconds, rate, bins, half, dwell):
        """About 400 looks a second, packed like the patched firmware."""
        self._reply(f"LOOK {bins} {rate} {half} {self.freq}")
        window = np.hanning(bins)
        total, records = max(1, int(milliseconds * 0.4)), []
        for _ in range(total):
            x = np.conj(self.synthesize(dwell * bins, rate, self.freq)).reshape(dwell, bins) / 128  # raw Q
            power = (np.abs(np.fft.fft(x * window, axis=1)) ** 2).max(axis=0)
            power = np.fft.fftshift(power) / window.sum() ** 2
            power = power[bins // 2 - half:bins // 2 + half + 1]
            codes = np.clip(np.round(2 * (10 * np.log10(power + 1e-20) + 84.3)), 0, 255).astype(int)
            lowest = int(np.delete(codes, [half - 1, half, half + 1]).min())
            steps = np.clip((codes - lowest + 1) // 2, 0, 63)
            bits = ((steps[:, None] >> np.arange(6)) & 1).astype(np.uint8).ravel()
            records.append(bytes([lowest]) + np.packbits(bits, bitorder="little").tobytes())
        for first in range(0, total, 8):
            chunk = records[first:first + 8]
            block = struct.pack("<4sIIBBH", b"LKB1", first // 8, first + len(chunk), len(chunk), half, 0)
            block += b"".join(chunk)
            self._out.extend(block + struct.pack("<I", zlib.crc32(block)))
        if self.paced:
            time.sleep(milliseconds / 1000)
        self._reply(f"LOOKEND 0 {total} {total} {milliseconds * 1000} 0")

    def _capture(self, n, rate):
        iq = self.synthesize(n, rate, self.freq)
        raw = np.empty(2 * n, dtype=np.int8)
        raw[0::2] = np.clip(np.round(iq.real), -128, 127)
        raw[1::2] = np.clip(np.round(-iq.imag), -128, 127)  # Q is sent negated
        payload = raw.tobytes()
        if self.paced:  # about 10 bits per byte on the wire
            time.sleep(len(payload) * 10 / self.baudrate)
        self._reply(f"DATA {n} {zlib.crc32(payload):08x} {int(n / rate * 1e6)}")
        self._out.extend(payload)

    def synthesize(self, n, rate, tuned_mhz):
        """Complex baseband in ADC LSB units."""
        rng = self.rng
        iq = NOISE_LSB * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
        offsets = np.fft.fftfreq(n, 1 / rate) / 1e6
        for emitter in self.emitters:
            offset = emitter.mhz - tuned_mhz
            band = np.abs(offsets - offset) <= emitter.width_mhz / 2
            if not band.any():
                continue
            on = self._on_mask(n, rate, emitter)
            if not on.any():
                continue
            spectrum = np.fft.fft(rng.standard_normal(n) + 1j * rng.standard_normal(n))
            spectrum[~band] = 0
            amplitude = NOISE_LSB * 10 ** (emitter.snr_db / 20)
            iq += amplitude * np.fft.ifft(spectrum) * on
        return iq

    def _on_mask(self, n, rate, emitter):
        """Two-state Markov traffic whose long-run on-time equals emitter.duty."""
        if emitter.duty >= 1:
            return np.ones(n, dtype=bool)
        mask = np.zeros(n, dtype=bool)
        state = self.rng.random() < emitter.duty
        mean_off = emitter.burst_s * (1 - emitter.duty) / emitter.duty
        pos = 0
        while pos < n:
            mean = emitter.burst_s if state else mean_off
            length = max(1, int(self.rng.exponential(mean) * rate))
            mask[pos:pos + length] = state
            pos += length
            state = not state
        return mask
