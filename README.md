# PicoScope 2000 Toolkit

A cross-platform **browser oscilloscope & arbitrary waveform generator** plus clean **Python** and **C11** programmatic primitives for the **PicoScope 2000 series** (`ps2000` driver — tested on **PicoScope 2204A**).

![PicoScope 2000 Browser Oscilloscope](docs/screenshot.png)

## Highlights

- **Browser Oscilloscope & AWG (`web/`):** Real-time dual-channel plotting, one-click **Auto** setup, hardware triggering with toggleable overlay, intuitive timebase & amplitude sliders, built-in & formula/CSV arbitrary waveform generator, live FFT spectrum analyzer, interactive Δt/ΔV cursors, dark/light theme, and CSV / NumPy `.npy` / PNG export.
- **Python Primitives (`python/picoscope2000/`):** Zero-dependency `ctypes` wrapper (auto-uses NumPy when installed) supporting block capture, streaming, triggering, sweeps, and 4096-point AWG.
- **C11 Library (`c/`):** Standalone static library (`ps2000_easy.h`) with `Makefile`, `CMakeLists.txt`, and ready-to-run examples.

## Driver Requirements (Do I Need to Download Anything from Pico Technology?)

**Yes — this repository does not bundle Pico Technology's proprietary closed-source driver library.** You only need Pico's official `ps2000` driver installed once from [picotech.com/downloads](https://www.picotech.com/downloads):

- **macOS:** If you already installed **PicoScope 7 T&M**, you do **not** need to download anything else—the toolkit automatically loads `/Applications/PicoScope 7 T&M.app/Contents/Resources/libps2000.dylib`.
- **Windows:** Install **PicoScope 7 T&M** or **PicoSDK** from Pico Technology (provides `ps2000.dll`, auto-detected).
- **Linux:** Install `libps2000` from Pico Technology's Linux package repository (`/opt/picoscope/lib/libps2000.so`, auto-detected).

## Quick Start

Close PicoScope 7, plug in your PicoScope 2000, and launch the browser UI:

```bash
# macOS / Linux
./run_web.sh

# Windows
run_web.bat

# Custom port (e.g., if 8765 is in use) or simulator mode without hardware:
./run_web.sh --port 8766
./run_web.sh --demo

# Run Python scripts directly (auto-handles Rosetta x86_64 on Apple Silicon):
./run_python.sh python/examples/01_quick_capture.py
# (Windows: run_python.bat python\examples\01_quick_capture.py)
```

## Documentation

- **[Architecture & Design Decisions](docs/ARCHITECTURE.md)** — system overview, WebSerial/WebUSB vs. local bridge trade-offs, binary WebSocket protocol, Apple Silicon Rosetta strategy, and hardware AWG calibration.
- **[Usage Guide & API Reference](docs/USAGE.md)** — full browser UI guide, Python & C11 API documentation, cross-platform setup, and BNC loopback verification.

---

*Author: Michele Giugliano — vibe coded with Gemini Neon.*
