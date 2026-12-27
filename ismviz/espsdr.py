"""Host client for the ESP-SDR serial protocol (burst I/Q capture).

Protocol: https://github.com/ESPARGOS/esp-sdr/blob/main/docs/protocol.md
"""
import json
import re
import time
import zlib

import numpy as np

RATE_CODES = {80_000_000: 0, 40_000_000: 1, 20_000_000: 2, 10_000_000: 3, 8_000_000: 4,
              4_000_000: 5, 16_000_000: 6, 32_000_000: 7, 10_666_667: 8, 6_400_000: 9}
BAUDS = (2_000_000, 460_800, 1_000_000, 921_600)  # below 2M: see tools/patch_baud.py


class SdrError(Exception):
    pass


class EspSdr:
    def __init__(self, port):
        """port: an open pyserial-like object."""
        self.port = port
        self.chip = "?"
        self.max_samples = 4096
        self.caps = set()
        self.limits = {}
        self.last_look = {}

    @classmethod
    def connect(cls, name, baud=None):
        """Open a serial port. baud=None tries each of BAUDS in turn."""
        import serial

        port = serial.Serial(port=None, baudrate=BAUDS[0], timeout=1)
        # Keep the auto-reset lines idle so that opening does not reboot the board.
        port.dtr = False
        port.rts = False
        port.port = name
        port.open()
        if hasattr(port, "set_buffer_size"):
            port.set_buffer_size(rx_size=1 << 16)
        sdr = cls(port)
        try:
            sdr._find_baud(baud)
            sdr.identify()
        except Exception:
            port.close()
            raise
        return sdr

    def _find_baud(self, wanted):
        error = None
        for rate in BAUDS:
            try:
                self.port.baudrate = rate
                self.sync()
                break
            except (SdrError, OSError, ValueError) as exc:
                error = exc
        else:
            raise SdrError(f"no ESP-SDR firmware answering at {BAUDS} baud ({error})")
        if wanted and wanted != self.port.baudrate:
            # BAUD is what the official web viewer sends; the acknowledgement may be lost.
            self.port.write(f"BAUD {wanted}\n".encode("ascii"))
            self.port.flush()
            time.sleep(0.2)
            self.port.baudrate = wanted
            self.sync()

    def sync(self, attempts=3, deadline=1.5):
        """Discard boot output and stale replies up to an echoed nonce."""
        for _ in range(attempts):
            self.port.reset_input_buffer()
            marker = f"SYNC {time.monotonic_ns()}"
            self.port.write(f"\n{marker}\n".encode("ascii"))
            end = time.monotonic() + deadline
            while time.monotonic() < end:
                if self.port.readline().decode("ascii", "replace").strip().endswith(marker):
                    return
        raise SdrError("SYNC not echoed")

    def command(self, text):
        self.port.write((text + "\n").encode("ascii"))
        raw = self.port.readline()
        if not raw.endswith(b"\n"):
            raise SdrError(f"timeout waiting for reply to {text!r}")
        line = raw.decode("ascii", "replace").strip()
        if line.startswith("ERR"):
            raise SdrError(f"{text!r}: {line}")
        return line

    def identify(self):
        info = self.command("INFO")
        match = re.match(r"^(\S+) \d+ burst (\d+)$", info)
        if not match:
            raise SdrError(f"unexpected INFO reply: {info!r}")
        self.chip = match.group(1)
        self.max_samples = int(match.group(2))
        try:
            self.caps = set(self.command("CAPS").split()[1:])
        except SdrError:
            self.caps = set()
        try:
            reply = self.command("LIMITS?")
            self.limits = json.loads(reply.removeprefix("LIMITS "))
        except (SdrError, ValueError):
            self.limits = {}

    def tune(self, mhz):
        self.command(f"FREQ {int(mhz)}")

    def set_gain(self, index):
        """index=None selects the hardware AGC."""
        self.command("GAIN HARDWARE" if index is None else f"GAIN MANUAL {int(index)}")

    def set_bandwidth(self, mhz):
        self.command(f"BANDWIDTH {int(mhz)}")

    def spectra(self, milliseconds, bins, rate_hz):
        """Run the on-chip FFT for a while: (linear power [frames, bins], FFTs computed).

        Much less to transfer than I/Q. Each frame averages the few FFTs that
        finished while the previous one was being sent.
        """
        head = self.command(f"SPEC {int(milliseconds)} 1 1 0 {RATE_CODES[rate_hz]} {bins}")
        if not head.startswith(f"SPEC {bins} "):
            raise SdrError(f"unexpected spectrum header: {head!r}")
        data = bytearray()
        deadline = time.monotonic() + milliseconds / 1000 + 2
        while True:
            chunk = self.port.read(getattr(self.port, "in_waiting", 0) or 1)
            data.extend(chunk)
            end = data.find(b"SPECEND ")
            if end >= 0 and data.find(b"\n", end) >= 0:
                break
            if time.monotonic() > deadline:
                raise SdrError("spectrum stream did not end")
        status = bytes(data[end:]).split()[1]
        if status != b"0":
            raise SdrError(f"spectrum run failed with status {status.decode(errors='replace')}")
        size, pos, ffts, codes = 32 + bins, 0, 0, []
        while 0 <= (pos := data.find(b"SPC1", pos)) < end:
            frame = bytes(data[pos:pos + size])
            if len(frame) == size and zlib.crc32(frame[:-4]) == int.from_bytes(frame[-4:], "little"):
                codes.append(np.frombuffer(frame, np.uint8, bins, 28))
                ffts += int.from_bytes(frame[20:22], "little")
                pos += size
            else:
                pos += 4  # damaged or partial frame: resynchronize on the next magic
        if not codes:
            raise SdrError("spectrum run returned no frames")
        # Codes are 20*log10(power); the offset to dBFS is the one the official viewer uses.
        power = 10 ** ((np.array(codes, dtype=np.float32) / 2 - 84.3) / 10)
        power = np.fft.fftshift(power, axes=1)
        if self.chip in ("ESP32SDR", "SIMSDR"):  # raw samples again (the simulator copies the ESP32)
            power = np.roll(power[:, ::-1], 1, axis=1)
        return power, ffts

    def looks(self, milliseconds, bins, rate_hz, half, dwell=1):
        """Listen for a while, one packed spectrum per snapshot: linear power [looks, bins].

        Needs the firmware with the LOOK command. Only bins within `half` of the
        centre are sent; the others are zero. With dwell > 1 (LOOKMAX firmware)
        a snapshot spans dwell FFTs and each bin is the strongest of them.
        """
        if dwell > 1 and "LOOKMAX" not in self.caps:
            raise SdrError("this firmware cannot keep the maximum over several FFTs (no LOOKMAX)")
        longer = f" {int(dwell)}" if dwell > 1 else ""
        head = self.command(f"LOOK {int(milliseconds)} {RATE_CODES[rate_hz]} {bins} {half}{longer}")
        if not head.startswith(f"LOOK {bins} "):
            raise SdrError(f"unexpected look header: {head!r}")
        data = bytearray()
        deadline = time.monotonic() + milliseconds / 1000 + 2
        while True:
            data.extend(self.port.read(getattr(self.port, "in_waiting", 0) or 1))
            end = data.rfind(b"LOOKEND ")
            if end >= 0 and data.find(b"\n", end) >= 0:
                break
            if time.monotonic() > deadline:
                raise SdrError("look stream did not end")
        fields = bytes(data[end:]).split()
        status = fields[1]
        if status != b"0":
            raise SdrError(f"look run failed with status {status.decode(errors='replace')}")
        # What the chip did: snapshots taken and sent, run time and time spent acquiring (us).
        self.last_look = dict(zip(("snapshots", "looks", "us", "acquire_us"), map(int, fields[2:6])))
        width = 2 * half + 1
        record = 1 + (width * 6 + 7) // 8
        pos, records = 0, []
        while 0 <= (pos := data.find(b"LKB1", pos)) < end:
            size = 16 + data[pos + 12] * record if pos + 16 <= len(data) else 0
            block = bytes(data[pos:pos + size + 4])
            if size and len(block) == size + 4 and zlib.crc32(block[:-4]) == int.from_bytes(block[-4:], "little"):
                records.append(np.frombuffer(block, np.uint8, size - 16, 16).reshape(-1, record))
                pos += size + 4
            else:
                pos += 4  # damaged or partial block: resynchronize on the next magic
        if not records:
            raise SdrError("look run returned no records")
        records = np.concatenate(records)
        bits = np.unpackbits(records[:, 1:], axis=1, bitorder="little")[:, :width * 6]
        steps = bits.reshape(len(records), width, 6) @ (1 << np.arange(6))
        # 1 dB steps above the smallest code. The chip transforms the raw samples, whose
        # Q is inverted relative to RF (capture() conjugates), so its bins run backwards.
        codes = (records[:, :1] + 2.0 * steps)[:, ::-1]
        power = np.zeros((len(records), bins), np.float32)
        power[:, bins // 2 - half:bins // 2 + half + 1] = 10 ** ((codes / 2 - 84.3) / 10)
        return power

    def capture(self, samples, rate_hz):
        """One gap-free burst as complex64 in [-1, 1)."""
        head = self.command(f"CAP16 {samples} {RATE_CODES[rate_hz]}")
        match = re.match(r"^DATA (\d+) ([0-9a-fA-F]{1,8}) (\d+)$", head)
        if not match or int(match.group(1)) != samples:
            raise SdrError(f"unexpected capture header: {head!r}")
        data = self._exact(samples * 2)
        if zlib.crc32(data) != int(match.group(2), 16):
            raise SdrError("capture CRC mismatch")
        raw = np.frombuffer(data, dtype=np.int8).astype(np.float32) / 128.0
        # The firmware transmits (I, -Q).
        return (raw[0::2] - 1j * raw[1::2]).astype(np.complex64)

    def _exact(self, count):
        data = bytearray()
        while len(data) < count:
            chunk = self.port.read(count - len(data))
            if not chunk:
                raise SdrError(f"short capture: {len(data)}/{count} bytes")
            data.extend(chunk)
        return bytes(data)

    def close(self):
        try:
            self.command("RELEASE")
        except (SdrError, OSError):
            pass
        self.port.close()
