"""Change the boot-time UART baud rate of the prebuilt classic-ESP32 ESP-SDR app.

The official image starts at 2 Mbaud, which an original CP2102 cannot reach.
The offsets below are valid for exactly one build (checked by SHA-256).
"""
import argparse
import hashlib
import struct
from pathlib import Path

SOURCE_SHA256 = "19a818aefcece230868af96990146cb89cc14440de2d043faf25b582231ebf0c"
UART_BAUD_DATA = 0x016074               # initial value of `static unsigned uart_baud`
LITERAL_2M = (0x400D0CDC, 0x020CDC)     # (address, file offset), shared with other code
LITERAL_1M = 0x400D0528
INIT_LOADS = ((0x400DD712, 10), (0x400DD725, 9))  # l32r aN in burst_serial_init()
IROM = (0x400D0020, 0x020020)           # segment (address, file offset)


def l32r(register, pc, literal):
    offset = (literal - ((pc + 3) & ~3)) // 4
    if not -0x10000 <= offset < 0:
        raise ValueError("literal out of L32R range")
    return bytes([register << 4 | 1]) + struct.pack("<H", offset & 0xFFFF)


def checksum_and_hash(image):
    """Recompute the trailing checksum byte and SHA-256 of an ESP image."""
    pos, checksum = 24, 0xEF
    for _ in range(image[1]):
        size = struct.unpack_from("<I", image, pos + 4)[0]
        for byte in image[pos + 8:pos + 8 + size]:
            checksum ^= byte
        pos += 8 + size
    end = (pos + 16) // 16 * 16
    body = bytes(image[:end - 1]) + bytes([checksum])
    return body + hashlib.sha256(body).digest()


def patch(source, baud):
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError("unknown firmware build; offsets would be wrong")
    if checksum_and_hash(source) != source:
        raise ValueError("image checksum scheme not as expected")
    image = bytearray(source)
    struct.pack_into("<I", image, UART_BAUD_DATA, baud)
    loads = []
    for pc, register in INIT_LOADS:
        at = IROM[1] + pc - IROM[0]
        if image[at:at + 3] != l32r(register, pc, LITERAL_2M[0]):
            raise ValueError(f"unexpected instruction at {pc:#x}")
        loads.append((at, register, pc))
    if baud == 1_000_000:
        # A 1 000 000 literal already exists: repoint the two loads at it.
        for at, register, pc in loads:
            image[at:at + 3] = l32r(register, pc, LITERAL_1M)
    else:
        # No literal for this value: overwrite the 2 000 000 one in place.
        struct.pack_into("<I", image, LITERAL_2M[1], baud)
    return checksum_and_hash(image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baud", type=int, default=921_600)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(patch(args.source.read_bytes(), args.baud))
    print(f"wrote {args.output} (boot baud {args.baud})")


if __name__ == "__main__":
    main()
