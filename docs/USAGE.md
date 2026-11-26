# Usage Guide & API Reference

Complete instructions for running the **Browser Oscilloscope**, using the **Python API**, compiling the **C11 library**, and running **hardware loopback verification** across macOS, Windows, and Linux.

---

## 1. Prerequisites

Install the official PicoScope software or PicoSDK so the `ps2000` shared library is available on your machine:

- **macOS:** Install [PicoScope 7 T&M](https://www.picotech.com/downloads) (`/Applications/PicoScope 7 T&M.app` includes `libps2000.dylib`). On Apple Silicon, Rosetta 2 is used automatically by `./run_web.sh` and the C build.
- **Windows:** Install **PicoScope 7 T&M** or **PicoSDK** (provides `ps2000.dll`). Ensure Python 3.9+ is on `PATH`.
- **Linux:** Install `libps2000` from Pico Technology's Linux repository (`/opt/picoscope/lib/libps2000.so`) and configure `udev` rules for USB ID `0ce9:1007`.

> **Important:** Only one process can hold the USB PicoScope at a time. Close PicoScope 7 before running this toolkit.

---

## 2. Browser Oscilloscope & Signal Generator

### Launching

```bash
# macOS / Linux
./run_web.sh

# Windows
run_web.bat
```

Options:
- `--port 8765` — custom port (default `8765`)
- `--host 127.0.0.1` — bind address
- `--demo` — run in simulator mode without hardware connected
- `--no-browser` — do not auto-open the default browser

You can also bookmark pre-configured views using URL query parameters:
- `http://127.0.0.1:8765/?fft=1&cursors=1&tab=awg`

### UI Features
- **Acquisition:** `Run`, `Stop`, `Single`, hardware `Timebase` selector (auto-populated from the connected unit), and `Samples` (`512`–`8000`).
- **Channels A & B:** Independent enable, voltage range (`50 mV` to `20 V`), `AC`/`DC` coupling, and vertical display offset slider.
- **Trigger:** `Auto`, `Normal`, `Single`, or `None`; source (`Ch A`/`Ch B`), rising/falling edge, threshold (V), and pre-trigger delay (`-95%` to `0%`).
- **Signal Generator & AWG:**
  - *Built-in:* Sine, Square, Triangle, Ramp Up, Ramp Down, DC; frequency (`0.1 Hz`–`100 kHz`), amplitude (`0`–`4 Vpp`), offset (`±2 V`), plus optional frequency sweep.
  - *Arbitrary (AWG):* Built-in presets, live JavaScript math formula evaluator (`x` in $0 \dots 2\pi$), waveform preview, and CSV upload (up to 4096 samples).
- **Analysis & Export:**
  - Toggle **FFT** for a live spectrum analyzer (Hann / Hamming / Rectangular window, `dBV` or Linear V scale, automatic peak frequency readout).
  - Toggle **Cursors** and drag the purple vertical/horizontal dashed lines directly on the oscilloscope canvas to measure `Δt`, `1/Δt`, and `ΔV`.
  - Click **CSV**, **.NPY** (loads directly via `numpy.load()`), or **PNG** to export the current frame, or **Rec** to record multiple frames to CSV.

---

## 3. Python API Reference

### Running Scripts
Use the cross-platform `run_python.sh` / `run_python.bat` helper (it sets `PYTHONPATH` and automatically invokes Rosetta `arch -x86_64 /usr/bin/python3` on Apple Silicon macOS so `libps2000.dylib` loads cleanly):

```bash
# macOS / Linux
./run_python.sh python/examples/01_quick_capture.py
./run_python.sh python/examples/02_signal_generator.py
./run_python.sh python/examples/03_streaming.py

# Windows
run_python.bat python\examples\01_quick_capture.py
```

*(Note: Python scripts communicate directly with the PicoScope over USB—no web server or port is involved, and PicoScope 7 / `run_web.sh` must be closed first.)*

*(Optional)* Install in editable mode into a Python environment:
```bash
pip install -e python
```

### Quick Example
```python
import math
from picoscope2000 import (
    PicoScope2000, Channel, Coupling, Range,
    TriggerDirection, WaveType, measure_waveform,
)

with PicoScope2000() as scope:
    print(scope.get_info())

    # Configure Ch A (±2 V, DC) and rising-edge trigger at 0 V
    scope.set_channel(Channel.A, enabled=True, coupling=Coupling.DC, voltage_range=Range.V_2)
    scope.set_trigger(Channel.A, threshold_volts=0.0, direction=TriggerDirection.RISING, delay_percent=-50.0)

    # Synthesize a 1 kHz, 2.0 Vpp sine wave on AWG Out
    scope.set_siggen_builtin(WaveType.SINE, frequency_hz=1000.0, pk_to_pk_volts=2.0, offset_volts=0.0)

    # Capture a block and measure
    blk = scope.capture_block(timebase=10, num_samples=2000)
    stats = measure_waveform(blk.ch_a, blk.dt_seconds)
    print(f"Vpp={stats.vpp:.3f} V, Vrms={stats.vrms:.3f} V, Freq={stats.freq_hz:.2f} Hz")

    # Upload a custom 4096-sample arbitrary waveform
    awg = [math.sin(2 * math.pi * i / 4096) for i in range(4096)]
    scope.set_siggen_arbitrary(awg, frequency_hz=2000.0, pk_to_pk_volts=2.0)

    # Continuous streaming (50 us interval, 4000 samples)
    scope.disable_trigger()
    sblk = scope.stream_samples(sample_interval_us=50, total_samples=4000)
    scope.siggen_off()
```

### Core Methods (`PicoScope2000`)
| Method | Description |
| :--- | :--- |
| `open()` / `close()` | Open/close USB handle (supports `with PicoScope2000() as scope:`). |
| `get_info()` | Returns dict with `variant`, `batch_and_serial`, `hardware_version`, `cal_date`, `driver_version`. |
| `flash_led()` | Flashes the front-panel LED. |
| `set_channel(channel, enabled, coupling, voltage_range)` | Configures Ch A or Ch B (`Range.MV_50` .. `Range.V_20`, `Coupling.AC`/`DC`). |
| `set_trigger(source, threshold_volts, direction, delay_percent, auto_trigger_ms)` | Sets hardware edge trigger (`delay_percent=-50` centers trigger). |
| `disable_trigger()` | Disables triggering (free-run). |
| `list_timebases(num_samples)` | Returns all valid hardware timebases and sample rates. |
| `capture_block(timebase, num_samples, timeout_s)` | Triggered high-speed block capture; returns `BlockCapture`. |
| `stream_samples(sample_interval_us, total_samples, timeout_s)` | Continuous USB streaming capture; returns `BlockCapture`. |
| `set_siggen_builtin(wave_type, frequency_hz, pk_to_pk_volts, offset_volts, ...)` | Built-in waveform or frequency sweep. |
| `set_siggen_arbitrary(normalized_samples, frequency_hz, pk_to_pk_volts, offset_volts)` | Custom AWG synthesis (`samples` in `[-1.0, +1.0]`, up to 4096 points). |
| `siggen_off()` | Sets AWG output to 0 V DC. |

---

## 4. C11 Library Reference

### Building

**Make (macOS / Linux):**
```bash
make -C c
./c/build/01_device_info
./c/build/02_block_capture
./c/build/03_siggen_awg
./c/build/04_loopback_test
```

**CMake (macOS / Linux / Windows):**
```bash
cmake -S c -B c/cmake-build
cmake --build c/cmake-build
```

### Minimal C Example
```c
#include "ps2000_easy.h"
#include <stdio.h>

int main(void) {
    ps2k_device_t dev;
    if (ps2k_open(&dev) != 0) return 1;

    ps2k_set_channel(&dev, PS2000_CHANNEL_A, true, true, PS2000_2V);
    ps2k_set_trigger_volts(&dev, PS2000_CHANNEL_A, 0.0, PS2000_RISING, -50.0f, 500);
    ps2k_siggen_builtin(&dev, PS2000_SINE, 1000.0, 2.0, 0.0);

    ps2k_block_t blk;
    if (ps2k_capture_block(&dev, 10, 2000, 3000, &blk) == 0) {
        ps2k_stats_t s;
        ps2k_measure(blk.ch_a_volts, blk.num_samples, blk.dt_seconds, &s);
        printf("Vpp=%.3f V, Freq=%.1f Hz\n", s.vpp, s.freq_hz);
        ps2k_free_block(&blk);
    }

    ps2k_siggen_off(&dev);
    ps2k_close(&dev);
    return 0;
}
```

---

## 5. Hardware Loopback Verification

Connect a BNC cable from **AWG Out** to **Channel A In**, then run both test suites:

```bash
# C verification (built-in sine, square, custom AWG sine)
./c/build/04_loopback_test

# Python verification (sine, square, triangle, dual-tone AWG DFT, streaming)
PYTHONPATH=python arch -x86_64 /usr/bin/python3 tests/test_loopback.py
```

---

## 6. Troubleshooting

- **`Failed to open PicoScope 2000`:** Ensure PicoScope 7 is completely quit and the USB cable is firmly connected.
- **macOS `mach-o file, but is an incompatible architecture (have 'x86_64', need 'arm64')`:** Run Python via `arch -x86_64 /usr/bin/python3` or use `./run_web.sh`.
- **Custom library location:** Set `PICOSCOPE_LIB=/path/to/libps2000.dylib` (or `.dll`/`.so`) in your environment.
