#!/usr/bin/env python3
"""
Zero-dependency XMOS DFU flasher for macOS and Linux using libusb-1.0 via ctypes.
Targets xDuoo XD-05 Basic (VID 0x152A, PID 0x8807).
"""

import argparse
import ctypes
import os
import sys
import time

VID = 0x152A
PID = 0x8807

BM_OUT_CLASS_INTF = 0x21
BM_IN_CLASS_INTF = 0xA1

DFU_DNLOAD = 0x01
DFU_GETSTATUS = 0x03

XMOS_DFU_REVERTFACTORY = 0xF1
XMOS_DFU_RESETINTODFU = 0xF2
XMOS_DFU_RESETFROMDFU = 0xF3

TIMEOUT_MS = 120000
BLOCK_SIZE = 64


class LibUSB:
    def __init__(self):
        for path in (
            "/opt/homebrew/lib/libusb-1.0.dylib",
            "/usr/local/lib/libusb-1.0.dylib",
            "libusb-1.0.so.0",
            "libusb-1.0.so",
        ):
            if os.path.exists(path) or not path.startswith("/"):
                try:
                    self.lib = ctypes.CDLL(path)
                    break
                except OSError:
                    continue
        else:
            raise RuntimeError("libusb-1.0 not found (macOS: brew install libusb; Linux: apt install libusb-1.0-0)")

        L = self.lib
        L.libusb_init.argtypes = [ctypes.c_void_p]
        L.libusb_exit.argtypes = [ctypes.c_void_p]
        L.libusb_open_device_with_vid_pid.restype = ctypes.c_void_p
        L.libusb_open_device_with_vid_pid.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16]
        L.libusb_claim_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.libusb_release_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.libusb_close.argtypes = [ctypes.c_void_p]
        L.libusb_control_transfer.argtypes = [
            ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8,
            ctypes.c_uint16, ctypes.c_uint16, ctypes.c_char_p,
            ctypes.c_uint16, ctypes.c_uint,
        ]
        self.ctx = ctypes.c_void_p()
        if L.libusb_init(ctypes.byref(self.ctx)) != 0:
            raise RuntimeError("libusb_init failed")

    def open_dev(self):
        return self.lib.libusb_open_device_with_vid_pid(self.ctx, VID, PID)

    def get_desc(self, h, dtype, index, size=512):
        buf = ctypes.create_string_buffer(size)
        n = self.lib.libusb_control_transfer(h, 0x80, 0x06, (dtype << 8) | index, 0, buf, size, 2000)
        return buf.raw[:n] if n > 0 else b""

    def inspect_dfu(self, h):
        dev = self.get_desc(h, 1, 0, 18)
        cfg = self.get_desc(h, 2, 0, 512)
        bcd = dev[12] | (dev[13] << 8) if len(dev) >= 14 else 0
        num_intf = cfg[4] if len(cfg) >= 5 else 0
        dfu_intf = None
        dfu_proto = None
        i = 0
        while i < len(cfg):
            blen = cfg[i]
            if blen == 0:
                break
            d = cfg[i : i + blen]
            if d[1] == 4 and len(d) >= 8 and d[5] == 0xFE and d[6] == 0x01:
                dfu_intf = d[2]
                dfu_proto = d[7]
                break
            i += blen
        return bcd, num_intf, dfu_intf, dfu_proto

    def out_req(self, h, intf, req, val=0, data=b"", timeout=TIMEOUT_MS):
        buf = ctypes.create_string_buffer(data, len(data)) if data else None
        return self.lib.libusb_control_transfer(
            h, BM_OUT_CLASS_INTF, req, val, intf, buf, len(data), timeout
        )

    def get_status(self, h, intf):
        buf = ctypes.create_string_buffer(6)
        n = self.lib.libusb_control_transfer(h, BM_IN_CLASS_INTF, DFU_GETSTATUS, 0, intf, buf, 6, TIMEOUT_MS)
        if n != 6:
            raise RuntimeError(f"DFU_GETSTATUS failed: rc={n}")
        b = buf.raw
        status = b[0]
        poll_ms = b[1] | (b[2] << 8) | (b[3] << 16)
        state = b[4]
        return status, poll_ms, state

    def close(self, h):
        self.lib.libusb_close(h)

    def exit(self):
        self.lib.libusb_exit(self.ctx)


def wait_for_mode(usb, want_dfu: bool, timeout_s=15):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        time.sleep(0.5)
        h = usb.open_dev()
        if not h:
            continue
        bcd, num_intf, dfu_intf, dfu_proto = usb.inspect_dfu(h)
        if want_dfu and num_intf == 1 and dfu_intf is not None:
            return h, bcd, dfu_intf, dfu_proto
        if not want_dfu and num_intf > 1:
            return h, bcd, dfu_intf, dfu_proto
        usb.close(h)
    raise RuntimeError("Timed out waiting for device re-enumeration")


def main():
    ap = argparse.ArgumentParser(description="XMOS DFU flasher for xDuoo XD-05 Basic (macOS/Linux).")
    ap.add_argument("--check", action="store_true", help="Read-only device & descriptor check")
    ap.add_argument("--flash", metavar="BIN", help="Flash a firmware .bin file")
    ap.add_argument("--revert", action="store_true", help="Revert to factory flash image")
    args = ap.parse_args()

    usb = LibUSB()
    try:
        h = usb.open_dev()
        if not h:
            sys.exit("ERROR: xDuoo XD-05 Basic (152a:8807) not found.")

        bcd, num_intf, dfu_intf, dfu_proto = usb.inspect_dfu(h)
        mode = "DFU" if num_intf == 1 else "Runtime"
        print(f"Found XD-05 BASIC: bcdDevice=0x{bcd:04x}, mode={mode}, numIntf={num_intf}, dfuIntf={dfu_intf}, proto={dfu_proto}", flush=True)

        if args.check:
            cfg = usb.get_desc(h, 2, 0, 512)
            i = 0
            while i < len(cfg):
                blen = cfg[i]
                if blen == 0:
                    break
                d = cfg[i : i + blen]
                if d[1] == 0x24 and d[2] == 0x03:
                    src_id = d[7] if len(d) > 7 else -1
                    status = "PATCHED (bSourceID=0x02, Feature Unit bypassed)" if src_id == 0x02 else f"STOCK (bSourceID=0x{src_id:02x})"
                    print(f"Output Terminal 0x{d[3]:02x}: {d.hex()} -> {status}", flush=True)
                i += blen
            usb.close(h)
            return

        if not args.flash and not args.revert:
            print("Specify --check, --flash <bin>, or --revert", flush=True)
            usb.close(h)
            return

        rc = usb.lib.libusb_claim_interface(h, dfu_intf)
        if rc != 0:
            raise RuntimeError(f"claim_interface({dfu_intf}) failed: {rc}")

        # Enter DFU mode directly (do not send DFU_GETSTATUS in Runtime mode)
        if num_intf > 1:
            print("Sending XMOS_DFU_RESETINTODFU (0xF2)...", flush=True)
            rc = usb.out_req(h, dfu_intf, XMOS_DFU_RESETINTODFU, timeout=5000)
            print(f"  RESETINTODFU rc={rc}", flush=True)
            usb.lib.libusb_release_interface(h, dfu_intf)
            usb.close(h)
            print("Waiting for DFU mode re-enumeration...", flush=True)
            h, bcd, dfu_intf, dfu_proto = wait_for_mode(usb, want_dfu=True, timeout_s=15)
            print(f"Re-enumerated in DFU mode: bcd=0x{bcd:04x}, dfuIntf={dfu_intf}, proto={dfu_proto}", flush=True)
            rc = usb.lib.libusb_claim_interface(h, dfu_intf)
            if rc != 0:
                raise RuntimeError(f"claim_interface({dfu_intf}) in DFU mode failed: {rc}")

        if args.revert:
            print("Sending XMOS_DFU_REVERTFACTORY (0xF1)...", flush=True)
            rc = usb.out_req(h, dfu_intf, XMOS_DFU_REVERTFACTORY)
            print(f"  REVERTFACTORY rc={rc}", flush=True)
        elif args.flash:
            with open(args.flash, "rb") as f:
                fw = f.read()
            print(f"Flashing {args.flash} ({len(fw)} bytes) in {BLOCK_SIZE}-byte blocks...", flush=True)
            block_num = 0
            for off in range(0, len(fw), BLOCK_SIZE):
                chunk = fw[off : off + BLOCK_SIZE]
                rc = usb.out_req(h, dfu_intf, DFU_DNLOAD, val=block_num, data=chunk)
                if rc < 0:
                    raise RuntimeError(f"DFU_DNLOAD block {block_num} failed: {rc}")
                st, _, state = usb.get_status(h, dfu_intf)
                if st != 0:
                    raise RuntimeError(f"DFU error status={st} state={state} at block {block_num}")
                block_num += 1
                if block_num % 64 == 0:
                    print(f"  {min(off + BLOCK_SIZE, len(fw))}/{len(fw)} bytes...", flush=True)
            rc = usb.out_req(h, dfu_intf, DFU_DNLOAD, val=block_num, data=b"")
            if rc < 0:
                raise RuntimeError(f"Final 0-length DFU_DNLOAD failed: {rc}")
            st, _, state = usb.get_status(h, dfu_intf)
            print(f"Download complete! Final status={st}, state={state}", flush=True)
            if st != 0:
                raise RuntimeError(f"Final DFU status error: {st}")

        print("Sending XMOS_DFU_RESETFROMDFU (0xF3) to reboot into audio mode...", flush=True)
        rc = usb.out_req(h, dfu_intf, XMOS_DFU_RESETFROMDFU, timeout=5000)
        print(f"  RESETFROMDFU rc={rc}", flush=True)
        usb.lib.libusb_release_interface(h, dfu_intf)
        usb.close(h)

        print("Waiting for Runtime mode re-enumeration...", flush=True)
        h, bcd, dfu_intf, dfu_proto = wait_for_mode(usb, want_dfu=False, timeout_s=15)
        print(f"SUCCESS! Device rebooted in Runtime mode: bcdDevice=0x{bcd:04x}", flush=True)
        usb.close(h)
    finally:
        usb.exit()


if __name__ == "__main__":
    main()
