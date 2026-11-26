# PicoScope 2000 Toolkit

A cross-platform **browser oscilloscope & arbitrary waveform generator** plus clean **Python** and **C11** programmatic primitives for the **PicoScope 2000 series** (`ps2000` driver — tested on **PicoScope 2204A**).

![PicoScope 2000 Browser Oscilloscope](docs/screenshot.png)

## Highlights

- **Browser Oscilloscope & AWG (`web/`):** Real-time dual-channel plotting, hardware triggering, built-in & formula/CSV arbitrary waveform generator, live FFT spectrum analyzer, interactive Δt/ΔV cursors, measurements, and CSV / NumPy `.npy` / PNG export.
- **Python Primitives (`python/picoscope2000/`):** Zero-dependency `ctypes` wrapper (auto-uses NumPy when installed) supporting block capture, streaming, triggering, sweeps, and 4096-point AWG.
- **C11 Library (`c/`):** Standalone static library (`ps2000_easy.h`) with `Makefile`, `CMakeLists.txt`, and ready-to-run examples.
- **Cross-Platform:** Runs on **macOS** (Apple Silicon via Rosetta + Intel), **Windows**, and **Linux** using the official PicoScope driver.

## Quick Start

Close PicoScope 7, plug in your PicoScope 2000, and launch the browser UI:

```bash
# macOS / Linux
./run_web.sh

# Windows
run_web.bat

# No hardware connected? Try simulator mode:
./run_web.sh --demo
```

Open **`http://127.0.0.1:8765`** in any modern browser.

## Documentation

- **[Architecture & Design Decisions](docs/ARCHITECTURE.md)** — system overview, WebSerial/WebUSB vs. local bridge trade-offs, binary WebSocket protocol, Apple Silicon Rosetta strategy, and hardware AWG calibration.
- **[Usage Guide & API Reference](docs/USAGE.md)** — full browser UI guide, Python & C11 API documentation, cross-platform setup, and BNC loopback verification.
