# xDuoo XD-05 Basic (ES9018K2M) Firmware Patch for USB-C iPhone DoP

A 1-byte USB Audio Class 2.0 descriptor patch + macOS/Linux XMOS DFU flasher that enables **bit-perfect DSD (DoP) playback over USB-C on iPhone 15 / 16 / 17+** for the **xDuoo XD-05 Basic (ES9018K2M hardware revision, firmware V1.02)**.

> **WARNING — HARDWARE REVISION CHECK**
> The xDuoo XD-05 Basic shipped in **two hardware revisions** under the same USB name:
> - **ES9018K2M** (official firmware `V1.02`) — **SUPPORTED**
> - **AK4490** (official firmware `V6C6`) — **NOT SUPPORTED** (do not flash V1.02 onto an AK4490 unit!)
>
> `patch_xd05_basic_v102.py` enforces strict SHA-256 verification and refuses any file other than the official ES9018K2M `V1.02` image. Use at your own risk.

---

## Why Stock V1.02 Fails DSD (DoP) on USB-C iPhones

Official firmware `V1.02` added a writable USB Audio Class 2.0 **Feature Unit (`0x0a`)** for iOS digital volume control (`-127 dB .. 0 dB`).

Because of this Feature Unit, iOS classifies the XD-05 Basic as a **`Headphones`** route (`IsHeadphones = true`) and applies **−18.98487 dB** attenuation in the audio pipeline — even at 100% volume. PCM still plays (just quieter), but **DoP (`0x05 / 0xFA` marker bytes) is corrupted**, preventing DSD lock or producing noise.

Comparing live USB descriptors against a **FiiO K5 Pro** (same XMOS UAC2 architecture, works bit-perfect at 0 dB DoP on iPhone USB-C) revealed the single Audio Control topology difference:

| Descriptor | FiiO K5 Pro (iOS DoP 0 dB ✓) | Stock XD-05 Basic V1.02 (iOS −18.98 dB ✗) | Patched XD-05 Basic (iOS DoP 0 dB ✓) |
|---|---|---|---|
| `Output Terminal 0x14` `bSourceID` | `0x02` (direct from Input Terminal) | `0x0a` (via Feature Unit) | **`0x02`** (direct from Input Terminal) |
| iOS `PortType` | `USB` | `Headphone` | **`USB`** |
| iOS `SoftwareVolumeEnabled` | `false` | `true` | **`false`** |

---

## What the Patch Changes

You can either download the pre-patched & stock binaries from [**Releases**](https://github.com/suaternurbilge/xduoo-xd05-basic-ios-dop-patch/releases), or build and verify the exact 1-byte patch yourself using `patch_xd05_basic_v102.py`:

1. Verifies input SHA-256 (`b49e2b4e081e69b9ee9f872320014fbca4bdb8981ee76491afee72b14dfb74b6`).
2. Bit-reverses the XMOS `xflash` upgrade image (`IMAGE_TAG_2 = 0x00FF51DE`).
3. Patches **1 byte** at decoded offset `0x6943`: `0x0a → 0x02` (`Output Terminal 0x14 bSourceID`), leaving all XMOS code and the DFU interface untouched.
4. Recomputes and verifies all three XMOS hardware CRC32 checksums (`pageCrc`, `imageCrc`, `tileCrc`, `poly = 0xEDB88320`).
5. Verifies output SHA-256 (`72081877125a063ad87e8a761fc3413641d70b58d19ccb9fb3fe2a8aa01e7b14`).

### A/B/A Hardware Verification (iPhone 15 USB-C)
Tested on the exact same iPhone 15, USB-C cable, and iOS "Other Device" route classification:
- **Patched `V1.02` + Other Device:** Clean bit-perfect DSD64/128 DoP (no iOS volume slider) ✓
- **Stock `V1.02` + Other Device:** Silent / DoP fails to lock ✗
- **Re-flashed Patched `V1.02` + Other Device:** Clean bit-perfect DSD64/128 DoP restored ✓

Both the 1-byte firmware patch **and** selecting "Other Device" on iOS are required.

---

## Step-by-Step Usage

### 1. Get the Firmware
- **Quickest:** Download `xDuoo_XD05_BASIC_v1.02_noFU_patched.bin` (and `xDuoo_XD05_BASIC_v1.02_stock.bin` for rollback) directly from [**GitHub Releases (`v1.0.0`)**](https://github.com/suaternurbilge/xduoo-xd05-basic-ios-dop-patch/releases/tag/v1.0.0), then skip straight to **Step 3**.
- **Verify / Patch Yourself:** Download `xDuoo_XD05_BASIC_v1.02_stock.bin` from Releases (xDuoo's official Google Drive link on [xduoo.net/downloads](https://xduoo.net/downloads) currently requires Google Drive access permission) and run **Step 2** to independently reproduce the exact 1-byte patch.

### 2. Patch Locally (Optional — if patching stock V1.02 yourself)
```bash
python3 patch_xd05_basic_v102.py xDuoo_XD05_BASIC_v1.02_stock.bin -o xDuoo_XD05_BASIC_v1.02_noFU.bin
```

### 3. Flash to XD-05 Basic
**macOS / Linux (no Windows required):**
```bash
# macOS: brew install libusb
# Linux: sudo apt install libusb-1.0-0
python3 xmos_dfu.py --check
python3 xmos_dfu.py --flash xDuoo_XD05_BASIC_v1.02_noFU.bin
python3 xmos_dfu.py --check
```
*(You can also flash `xDuoo_XD05_BASIC_v1.02_noFU.bin` on Windows using xDuoo's official `XduooUsbAudioDfu.exe`.)*

### 4. Re-classify on iPhone (Required Once!)
iOS caches previous USB audio device classifications as "Headphones":
1. On iPhone: **Settings → Sounds & Haptics → Headphone Safety → USB Audio Accessories → Forget All USB Audio Accessories**.
2. Unplug and replug the XD-05 Basic.
3. When iOS asks *"Is this connected to headphones?"*, choose **Other Device** (not Headphones).

The iOS volume slider will disappear (volume is now controlled strictly by the XD-05 Basic analog knob, just like a FiiO K5 Pro), and bit-perfect **DoP DSD64 / DSD128** will lock cleanly.

---

## Rollback to Stock V1.02

Because the XMOS DFU interface is untouched, you can revert at any time:
```bash
python3 xmos_dfu.py --flash /path/to/xDuoo_XD05_BASIC_v1.02.bin
```

---

## License

MIT License — see [LICENSE](LICENSE).
