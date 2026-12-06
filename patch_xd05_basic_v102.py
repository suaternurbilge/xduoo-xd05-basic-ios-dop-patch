#!/usr/bin/env python3
"""
Patcher for xDuoo XD-05 Basic (ES9018K2M, official firmware V1.02) to fix
USB-C iPhone DSD (DoP) playback.

What it does:
  1. Verifies the input file matches the official ES9018K2M V1.02 firmware
     (refuses AK4490 V6C6 or unknown images).
  2. Bit-reverses the XMOS xflash upgrade image (IMAGE_TAG_2 = 0x00FF51DE).
  3. Verifies all three XMOS hardware CRC32 checksums (pageCrc, imageCrc, tileCrc).
  4. Patches 1 byte at decoded offset 0x6943 (0x0a -> 0x02):
     Output Terminal 0x14 bSourceID changes from Feature Unit 0x0a to
     Input Terminal 0x02 (matching FiiO K5 Pro's UAC2 topology), bypassing
     the USB digital volume Feature Unit so iOS routes the DAC as fixed-volume
     USB Audio (0 dB, SoftwareVolumeEnabled = false) instead of Headphones (-18.98 dB).
  5. Recomputes and verifies all three XMOS CRC32 checksums and writes the
     bit-reversed output image.
"""

import argparse
import hashlib
import struct
import sys

EXPECTED_IN_SHA256 = "b49e2b4e081e69b9ee9f872320014fbca4bdb8981ee76491afee72b14dfb74b6"
EXPECTED_OUT_SHA256 = "72081877125a063ad87e8a761fc3413641d70b58d19ccb9fb3fe2a8aa01e7b14"
AK4490_V6C6_SHA256 = "9b9882869904d40a6bf737b5e016ff42188150acb98c77da103864d13292614f"

REV_TBL = bytes(int(f"{b:08b}"[::-1], 2) for b in range(256))


def xmos_hw_crc32(crc: int, data: int, poly: int = 0xEDB88320) -> int:
    for _ in range(32):
        xor = crc & 1
        crc = (crc >> 1) | ((data & 1) << 31)
        data >>= 1
        if xor:
            crc ^= poly
    return crc & 0xFFFFFFFF


def compute_crcs(dec: bytearray):
    img_len = struct.unpack_from("<I", dec, 0x10)[0]
    w44 = struct.unpack_from("<I", dec, 0x44)[0]

    # 1. Inner tile CRC32 at img_len - 4
    c = xmos_hw_crc32(0xFFFFFFFF, w44 - 1)
    for i in range(0x780, img_len - 4, 4):
        c = xmos_hw_crc32(c, struct.unpack_from("<I", dec, i)[0])
    tile_crc = xmos_hw_crc32(c, 0) ^ 0xFFFFFFFF

    # 2. First-page CRC32 at 0x04
    c = 0xFFFFFFFF
    for i in range(0x0C, 0x100, 4):
        c = xmos_hw_crc32(c, struct.unpack_from("<I", dec, i)[0])
    page_crc = xmos_hw_crc32(c, 0) ^ 0xFFFFFFFF

    # 3. Full-image CRC32 at 0x08 (includes updated tile_crc)
    tmp = bytearray(dec)
    struct.pack_into("<I", tmp, img_len - 4, tile_crc)
    c = 0xFFFFFFFF
    for i in range(0x0C, img_len, 4):
        c = xmos_hw_crc32(c, struct.unpack_from("<I", tmp, i)[0])
    img_crc = xmos_hw_crc32(c, 0) ^ 0xFFFFFFFF

    return page_crc, img_crc, tile_crc


def main():
    ap = argparse.ArgumentParser(
        description="Patch xDuoo XD-05 Basic (ES9018K2M V1.02) firmware for USB-C iPhone DoP."
    )
    ap.add_argument("input_bin", help="Path to official xDuoo_XD05_BASIC_v1.02.bin")
    ap.add_argument(
        "-o",
        "--output",
        default="xDuoo_XD05_BASIC_v1.02_noFU.bin",
        help="Output patched .bin path (default: xDuoo_XD05_BASIC_v1.02_noFU.bin)",
    )
    args = ap.parse_args()

    with open(args.input_bin, "rb") as f:
        raw = f.read()

    in_sha = hashlib.sha256(raw).hexdigest()
    if in_sha == AK4490_V6C6_SHA256:
        sys.exit(
            "ERROR: This is the AK4490 (V6C6) firmware! "
            "This patcher is strictly for the ES9018K2M (V1.02) hardware version."
        )
    if in_sha != EXPECTED_IN_SHA256:
        sys.exit(
            f"ERROR: Unexpected input SHA-256.\n"
            f"  Got:      {in_sha}\n"
            f"  Expected: {EXPECTED_IN_SHA256} (official ES9018K2M V1.02)"
        )

    dec = bytearray(raw.translate(REV_TBL))
    if struct.unpack_from("<I", dec, 0x00)[0] != 0x00FF51DE:
        sys.exit("ERROR: Missing XMOS IMAGE_TAG_2 (0x00FF51DE).")

    img_len = struct.unpack_from("<I", dec, 0x10)[0]
    p0, i0, t0 = compute_crcs(dec)
    assert p0 == struct.unpack_from("<I", dec, 0x04)[0], "Original pageCrc mismatch"
    assert i0 == struct.unpack_from("<I", dec, 0x08)[0], "Original imageCrc mismatch"
    assert t0 == struct.unpack_from("<I", dec, img_len - 4)[0], "Original tileCrc mismatch"

    # Verify Output Terminal 0x14 compressed sequence before patching
    if dec[0x693D:0x6945] != bytes.fromhex("0c240314a9230a28"):
        sys.exit("ERROR: Output Terminal 0x14 bytes did not match expected pattern.")

    # Bypass Feature Unit 0x0a: Output Terminal 0x14 bSourceID 0x0a -> 0x02 (Input Terminal)
    dec[0x6943] = 0x02

    p1, i1, t1 = compute_crcs(dec)
    struct.pack_into("<I", dec, 0x04, p1)
    struct.pack_into("<I", dec, 0x08, i1)
    struct.pack_into("<I", dec, img_len - 4, t1)

    # Re-verify all three CRCs
    assert compute_crcs(dec) == (p1, i1, t1)

    patched = bytes(dec).translate(REV_TBL)
    out_sha = hashlib.sha256(patched).hexdigest()
    assert out_sha == EXPECTED_OUT_SHA256, f"Unexpected output SHA-256: {out_sha}"

    with open(args.output, "wb") as f:
        f.write(patched)

    print(f"OK! Patched firmware written to: {args.output}")
    print(f"  Size:     {len(patched)} bytes")
    print(f"  SHA-256:  {out_sha}")
    print(f"  pageCrc:  0x{p1:08x}")
    print(f"  imageCrc: 0x{i1:08x}")
    print(f"  tileCrc:  0x{t0:08x} -> 0x{t1:08x}")


if __name__ == "__main__":
    main()
