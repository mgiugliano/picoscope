# Architecture & Design Decisions

This document explains the system architecture, engineering trade-offs, hardware-level details, and wire protocols behind the **PicoScope 2000 Toolkit**.

---

## 1. System Overview

The toolkit is structured as three decoupled layers sharing a common hardware model (the Pico Technology `ps2000` driver family, e.g., **PicoScope 2204A / 2205A**):

```mermaid
flowchart LR
    HW["PicoScope 2204A / 2205A\n(USB 0x0ce9:0x1007\nCypress FX2 + Spartan-3E FPGA)"]
    DRV["Official libps2000\nmacOS: libps2000.dylib\nWin: ps2000.dll\nLinux: libps2000.so"]

    CLIB["C11 Library\nc/src/ps2000_easy.c"]
    PYLIB["Python Wrapper (ctypes)\npython/picoscope2000/scope.py"]
    WS["Local HTTP + WebSocket Bridge\npython/picoscope2000/web_server.py"]
    WEB["Browser Oscilloscope & AWG\nweb/index.html + app.js"]

    HW <-->|"Proprietary USB Bulk/Control\n(Firmware + Calibration)"| DRV
    DRV <-->|"C ABI (cdecl / stdcall)"| CLIB
    DRV <-->|"ctypes (CDLL / WinDLL)"| PYLIB
    PYLIB <--> WS
    WS <-->|"HTTP static + RFC 6455 WS\n(JSON ctrl + Binary frames)"| WEB
```

---

## 2. Key Architectural Choices & Trade-offs

### 2.1 Why a Local WebSocket Bridge Instead of WebSerial or WebUSB?

A common question is whether a modern browser (such as Chrome) can control a PicoScope 2000 directly via **WebSerial** or **WebUSB**, similar to browser-based serial flashers (e.g., for Quansheng handheld radios or ESP32/Arduino boards).

| Approach | Feasibility on PicoScope 2204A | Trade-offs |
| :--- | :--- | :--- |
| **WebSerial** | Not possible | The PicoScope 2204A is not a USB-CDC serial device; it uses vendor-specific USB bulk endpoints (`0x0ce9:0x1007`). |
| **WebUSB** | Fragile / breaks Windows driver | Inside the 2204A is a **Cypress FX2LP (`CY7C68013A`)** + **Xilinx Spartan-3E FPGA**. On every open, Pico's closed-source `libps2000` uploads proprietary FX2 firmware and FPGA bitstreams and reads factory calibration EEPROM tables. Moreover, on Windows, WebUSB requires replacing Pico's driver with WinUSB (via Zadig), which breaks PicoScope 7. |
| **Local Bridge + Web App (Chosen)** | Full hardware fidelity, cross-platform | A tiny local Python server talks to the official `libps2000` on macOS, Windows, and Linux and streams binary waveform frames over `localhost` WebSockets. Works in **all** browsers (Chrome, Safari, Firefox, Edge), preserves factory calibration, and leaves PicoScope 7 intact. |

### 2.2 Zero-Dependency Python Core (with Optional NumPy)

`python/picoscope2000/` uses **only the Python 3.9+ standard library** (`ctypes`, `asyncio`, `struct`, `hashlib`, `base64`, `json`, `math`):

- **Why:** Users on macOS, Windows, and Linux can launch the browser oscilloscope or run scripts immediately without `pip install`, virtualenvs, or C-extension compilation issues.
- **NumPy integration:** `scope.py` checks for `numpy` at import time. When present, `capture_block()` and `stream_samples()` return `np.ndarray` (`float64`) arrays and `time_axis()` returns a NumPy vector; when absent, they transparently return standard Python `list[float]`.
- **Browser `.npy` export without NumPy:** `web/app.js` writes valid NumPy `.npy` v1.0 binary files directly in JavaScript (`magic + 64-byte-aligned header + Float32Array payload`), so exported captures load natively with `np.load()`.

### 2.3 Cross-Platform Driver Discovery & ABI Compatibility

#### Driver Lookup (`driver.py`)
The library loader checks `PICOSCOPE_LIB` first, then standard platform paths:
- **macOS:** `/Applications/PicoScope 7 T&M.app/Contents/Resources/libps2000.dylib`, `PicoScope 6.app`, `PicoSDK.framework`, `/usr/local/lib`, `/opt/homebrew/lib`
- **Windows:** `C:\Program Files\Pico Technology\SDK\lib\ps2000.dll`, `PicoScope 7 T&M Stable\ps2000.dll`, `Program Files (x86)\...`
- **Linux:** `/opt/picoscope/lib/libps2000.so`, `/usr/local/lib`, `/usr/lib`

#### Calling Conventions & Fixed-Width Types
- **Windows vs. Unix:** `driver.py` uses `ctypes.WinDLL` (`__stdcall`) on Windows and `ctypes.CDLL` (`cdecl`) on macOS/Linux. Likewise, `ps2000_api.h` defines `PS2000_CALL` as `__stdcall` on `_WIN32`.
- **64-bit `long` pitfall:** Legacy PicoScope examples used C `long` (32-bit on Windows, 64-bit on LP64 macOS/Linux). Both `ps2000_api.h` and `driver.py` strictly use fixed-width `int16_t`, `int32_t`, `uint32_t` (`c_int16`, `c_int32`, `c_uint32`) to prevent stack/struct corruption on 64-bit Unix.

#### Apple Silicon (`arm64`) + Rosetta 2 (`x86_64`) Strategy
On macOS, `PicoScope 7 T&M.app` currently ships `libps2000.dylib` as an **`x86_64`** Mach-O binary.
- **Python:** `run_web.sh` detects `Darwin` + `arm64` and invokes macOS's built-in universal `/usr/bin/python3` under `arch -x86_64`, requiring zero extra Homebrew or Python installations.
- **C:** `c/Makefile` and `c/CMakeLists.txt` build with `-arch x86_64` on macOS. Because `libps2000.dylib` inside `PicoScope 7 T&M.app` has a bare `LC_ID_DYLIB` install name (`libps2000.2.dylib` rather than `@rpath/...`), the build runs `install_name_tool -change` post-link so C binaries execute directly without setting `DYLD_LIBRARY_PATH`.

---

## 3. Hardware-Verified Signal Generator & Acquisition Details

### 3.1 Arbitrary Waveform Generator (AWG) DDS Clock
On the **PicoScope 2204A**, the AWG uses a 32-bit phase accumulator indexing an up-to-4096-sample `uint8_t` buffer (`0..255`). Hardware-in-the-loop loopback verification confirmed that the internal DDS clock is **`48,000,000 Hz`** (48 MHz):

$$\Delta\text{phase} = \operatorname{round}\!\left(\frac{f_{\text{out}} \cdot N_{\text{buf}}}{4096} \cdot \frac{2^{32}}{48\,000\,000}\right)$$

With this formula, a 2000 Hz arbitrary sine wave measures **2000.13 Hz** and a 1 kHz + 3 kHz dual-tone waveform measures **0.4993** harmonic amplitude ratio (expected `0.5000`).

### 3.2 Streaming vs. Block Acquisition
- **Block mode (`ps2000_run_block`):** Captures into the 2204A's internal 8 kS FIFO at up to 100 MS/s (1 ch) / 50 MS/s (2 ch) with hardware edge triggering (`ps2000_set_trigger2`, supporting negative pre-trigger delay in `%`). Used by the live web oscilloscope for high-speed triggered views.
- **Streaming mode (`ps2000_run_streaming_ns`):** Streams continuous samples over USB via callback (`GetOverviewBuffersMaxMin`). Passing `sample_interval` in `TimeUnits.US` (for intervals $\ge 1\,\mu\text{s}$) with an overview buffer $\ge 15000$ samples ensures reliable gap-free acquisition.

---

## 4. WebSocket Wire Protocol (`web_server.py` ↔ `web/app.js`)

The local bridge serves both static assets and the `/ws` WebSocket endpoint on a single TCP port (default `127.0.0.1:8765`), implementing RFC 6455 framing directly in `asyncio`.

### 4.1 Control Plane (JSON Text Frames)
- **Server → Client (`"type": "state"`):** Full synchronized instrument state (`info`, `timebases`, `running`, `timebase`, `num_samples`, `channels`, `trigger`, `siggen`).
- **Client → Server (`"cmd": ...`):**
  - `set_channel`: `{ channel, enabled, coupling, range }`
  - `set_timebase`: `{ timebase, num_samples }`
  - `set_trigger`: `{ mode, source, threshold, direction, delay }`
  - `set_run`: `{ running }` / `single`
  - `set_siggen`: `{ enabled, mode, wave, freq, vpp, offset, sweep, stop_freq, increment, dwell, samples }`
  - `flash_led`

### 4.2 Data Plane (Compact Binary Frames)
To sustain 25–60 FPS without JSON serialization overhead, each captured block is broadcast as a single little-endian binary WebSocket frame:

| Offset | Size | Type | Field |
| :--- | :--- | :--- | :--- |
| `0` | 4 B | `uint32` | Magic `0x5053324B` (`"PS2K"`) |
| `4` | 4 B | `uint32` | Flags: bit 0 = Ch A present, bit 1 = Ch B present, bit 2 = ADC overflow |
| `8` | 8 B | `float64` | Sample interval `dt_seconds` |
| `16` | 4 B | `uint32` | `num_samples` ($N$) |
| `20` | 4 B | `float32` | Ch A full-scale range (V) |
| `24` | 4 B | `float32` | Ch B full-scale range (V) |
| `28` | $4N$ B | `float32[N]` | Ch A voltages (if bit 0 set) |
| `28 + 4N` | $4N$ B | `float32[N]` | Ch B voltages (if bit 1 set) |

The browser decodes frames zero-copy via `DataView` + `Float32Array` directly onto a high-DPI HTML5 Canvas, and computes an in-browser radix-2 Cooley-Tukey FFT (Hann / Hamming / Rectangular window) and time-domain measurements (`Vpp`, `Vrms`, `Vmin`, `Vmax`, `Vmean`, `Freq`, `Duty %`).
