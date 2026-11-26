"""Zero-dependency cross-platform HTTP + WebSocket bridge for PicoScope 2000.

Run with:
    python3 -m picoscope2000.web_server --port 8765
    (or via ./run_web.sh on macOS / run_web.bat on Windows)
"""

import argparse
import asyncio
import base64
import hashlib
import json
import math
import mimetypes
import os
import struct
import sys
import threading
import time
import webbrowser
from typing import Any, Dict, List, Optional, Set

from .driver import RANGE_BY_NAME, RANGE_VOLTS, Channel, Coupling, Range, SweepType, TriggerDirection, WaveType
from .scope import PicoScope2000, measure_waveform

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
FRAME_MAGIC = 0x5053324B  # "PS2K"


def _pack_waveform_frame(
    dt_seconds: float,
    num_samples: int,
    ch_a: Optional[List[float]],
    ch_b: Optional[List[float]],
    range_a_v: float,
    range_b_v: float,
    overflow: int,
) -> bytes:
    flags = 0
    if ch_a is not None:
        flags |= 1
    if ch_b is not None:
        flags |= 2
    if overflow:
        flags |= 4
    header = struct.pack(
        "<IIdIff",
        FRAME_MAGIC,
        flags,
        float(dt_seconds),
        int(num_samples),
        float(range_a_v),
        float(range_b_v),
    )
    parts = [header]
    if ch_a is not None:
        parts.append(struct.pack(f"<{num_samples}f", *ch_a))
    if ch_b is not None:
        parts.append(struct.pack(f"<{num_samples}f", *ch_b))
    return b"".join(parts)


def _ws_encode_frame(payload: bytes, opcode: int) -> bytes:
    n = len(payload)
    first = 0x80 | (opcode & 0x0F)
    if n < 126:
        header = struct.pack("!BB", first, n)
    elif n < 65536:
        header = struct.pack("!BBH", first, 126, n)
    else:
        header = struct.pack("!BBQ", first, 127, n)
    return header + payload


async def _ws_read_frame(reader: asyncio.StreamReader):
    """Read a single RFC 6455 WebSocket frame. Returns (opcode, payload) or (None, None) on EOF."""
    try:
        hdr = await reader.readexactly(2)
    except (asyncio.IncompleteReadError, ConnectionError):
        return None, None
    b1, b2 = hdr[0], hdr[1]
    opcode = b1 & 0x0F
    masked = (b2 & 0x80) != 0
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack("!H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", await reader.readexactly(8))[0]
    mask_key = await reader.readexactly(4) if masked else b""
    data = await reader.readexactly(length) if length > 0 else b""
    if masked and length > 0:
        data = bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))
    return opcode, data


class ScopeController:
    """Thread-safe controller owning the PicoScope 2000 (or demo simulator)."""

    def __init__(self, demo: bool = False):
        self.demo = demo
        self.lock = threading.Lock()
        self.scope: Optional[PicoScope2000] = None
        self.info: Dict[str, str] = {}
        self.timebases: List[Dict[str, Any]] = []

        self.running = True
        self.single_armed = False
        self.timebase = 10
        self.num_samples = 2000

        self.channels = {
            "A": {"enabled": True, "coupling": "DC", "range": "2V"},
            "B": {"enabled": False, "coupling": "DC", "range": "2V"},
        }
        self.trigger = {
            "mode": "auto",  # auto | normal | single | none
            "source": "A",
            "threshold": 0.0,
            "direction": "rising",
            "delay": -50.0,
        }
        self.siggen = {
            "enabled": False,
            "mode": "builtin",
            "wave": "sine",
            "freq": 1000.0,
            "vpp": 2.0,
            "offset": 0.0,
            "sweep": False,
            "stop_freq": 5000.0,
            "increment": 100.0,
            "dwell": 0.05,
        }
        self._demo_phase = 0.0

    def open(self) -> None:
        if self.demo:
            self.info = {
                "variant": "2204A (DEMO)",
                "batch_and_serial": "SIM-0001",
                "driver_version": "Simulator",
                "usb_version": "2.0",
                "hardware_version": "17",
                "cal_date": "Demo",
                "adc_bits": "8",
            }
            self.timebases = [
                {"timebase": tb, "dt_seconds": (2 ** tb) * 10e-9, "sample_rate_hz": 1.0 / ((2 ** tb) * 10e-9), "max_samples": 8000}
                for tb in range(1, 20)
            ]
            return

        self.scope = PicoScope2000(use_numpy=False)
        self.scope.open()
        self.info = self.scope.get_info()
        # PS2000 family (2204A/2205A/2202/2203/2204/2205) uses an 8-bit ADC
        self.info["adc_bits"] = "8"
        self._apply_channels_locked()
        self._apply_trigger_locked()
        self.timebases = self.scope.list_timebases(self.num_samples)

    def close(self) -> None:
        with self.lock:
            if self.scope is not None:
                try:
                    self.scope.siggen_off()
                except Exception:
                    pass
                self.scope.close()
                self.scope = None

    def get_state_dict(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "type": "state",
                "demo": self.demo,
                "info": self.info,
                "timebases": self.timebases,
                "running": self.running,
                "timebase": self.timebase,
                "num_samples": self.num_samples,
                "channels": self.channels,
                "trigger": self.trigger,
                "siggen": self.siggen,
            }

    def _apply_channels_locked(self) -> None:
        if self.demo or self.scope is None:
            return
        for name, ch_enum in (("A", Channel.A), ("B", Channel.B)):
            cfg = self.channels[name]
            self.scope.set_channel(
                ch_enum,
                enabled=bool(cfg["enabled"]),
                coupling=Coupling.DC if cfg["coupling"] == "DC" else Coupling.AC,
                voltage_range=RANGE_BY_NAME.get(cfg["range"], Range.V_2),
            )
        # Ensure at least one channel stays enabled in hardware
        if not self.channels["A"]["enabled"] and not self.channels["B"]["enabled"]:
            self.channels["A"]["enabled"] = True
            self.scope.set_channel(Channel.A, enabled=True, coupling=Coupling.DC, voltage_range=Range.V_2)
        self.timebases = self.scope.list_timebases(self.num_samples)

    def _apply_trigger_locked(self) -> None:
        if self.demo or self.scope is None:
            return
        t = self.trigger
        if t["mode"] == "none":
            self.scope.disable_trigger()
            return
        src = Channel.A if t["source"] == "A" else Channel.B
        direction = TriggerDirection.RISING if t["direction"] == "rising" else TriggerDirection.FALLING
        auto_ms = 250 if t["mode"] == "auto" else 0
        self.scope.set_trigger(
            source=src,
            threshold_volts=float(t["threshold"]),
            direction=direction,
            delay_percent=float(t["delay"]),
            auto_trigger_ms=auto_ms,
        )

    def handle_command(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        cmd = msg.get("cmd")
        with self.lock:
            if cmd == "set_channel":
                ch = msg.get("channel", "A")
                if ch in self.channels:
                    if "enabled" in msg:
                        self.channels[ch]["enabled"] = bool(msg["enabled"])
                    if "coupling" in msg:
                        self.channels[ch]["coupling"] = "AC" if msg["coupling"] == "AC" else "DC"
                    if "range" in msg and msg["range"] in RANGE_BY_NAME:
                        self.channels[ch]["range"] = msg["range"]
                    self._apply_channels_locked()
                    self._apply_trigger_locked()

            elif cmd == "set_timebase":
                if "timebase" in msg:
                    self.timebase = int(msg["timebase"])
                if "num_samples" in msg:
                    self.num_samples = max(256, min(8000, int(msg["num_samples"])))

            elif cmd == "set_trigger":
                for k in ("mode", "source", "threshold", "direction", "delay"):
                    if k in msg:
                        self.trigger[k] = msg[k]
                self._apply_trigger_locked()

            elif cmd == "set_run":
                self.running = bool(msg.get("running", True))
                self.single_armed = False

            elif cmd == "single":
                self.running = False
                self.single_armed = True

            elif cmd == "flash_led":
                if not self.demo and self.scope is not None:
                    self.scope.flash_led()

            elif cmd == "auto_setup":
                self._auto_setup_locked()

            elif cmd == "set_siggen":
                enabled = bool(msg.get("enabled", self.siggen["enabled"]))
                mode = msg.get("mode", self.siggen["mode"])
                self.siggen["enabled"] = enabled
                self.siggen["mode"] = mode
                for k in ("wave", "freq", "vpp", "offset", "sweep", "stop_freq", "increment", "dwell"):
                    if k in msg:
                        self.siggen[k] = msg[k]

                if not self.demo and self.scope is not None:
                    if not enabled:
                        self.scope.siggen_off()
                    elif mode == "arbitrary" and "samples" in msg:
                        samples = [float(x) for x in msg["samples"]]
                        self.scope.set_siggen_arbitrary(
                            samples,
                            frequency_hz=float(self.siggen["freq"]),
                            pk_to_pk_volts=float(self.siggen["vpp"]),
                            offset_volts=float(self.siggen["offset"]),
                        )
                    else:
                        wave_map = {
                            "sine": WaveType.SINE,
                            "square": WaveType.SQUARE,
                            "triangle": WaveType.TRIANGLE,
                            "rampup": WaveType.RAMPUP,
                            "rampdown": WaveType.RAMPDOWN,
                            "dc": WaveType.DC,
                        }
                        wt = wave_map.get(str(self.siggen["wave"]).lower(), WaveType.SINE)
                        if self.siggen["sweep"]:
                            self.scope.set_siggen_builtin(
                                wave_type=wt,
                                frequency_hz=float(self.siggen["freq"]),
                                stop_frequency_hz=float(self.siggen["stop_freq"]),
                                increment_hz=float(self.siggen["increment"]),
                                dwell_seconds=float(self.siggen["dwell"]),
                                sweep_type=SweepType.UPDOWN,
                                sweeps=1000000,
                                pk_to_pk_volts=float(self.siggen["vpp"]),
                                offset_volts=float(self.siggen["offset"]),
                            )
                        else:
                            self.scope.set_siggen_builtin(
                                wave_type=wt,
                                frequency_hz=float(self.siggen["freq"]),
                                pk_to_pk_volts=float(self.siggen["vpp"]),
                                offset_volts=float(self.siggen["offset"]),
                            )

        return self.get_state_dict()

    def _auto_setup_locked(self) -> None:
        """Automatically optimize vertical ranges, trigger threshold, and timebase."""
        ordered_ranges = [
            ("50mV", 0.05), ("100mV", 0.1), ("200mV", 0.2), ("500mV", 0.5),
            ("1V", 1.0), ("2V", 2.0), ("5V", 5.0), ("10V", 10.0), ("20V", 20.0),
        ]
        if self.demo or self.scope is None:
            amp = 0.5 * float(self.siggen["vpp"]) if self.siggen["enabled"] else 1.0
            peak = abs(float(self.siggen["offset"])) + amp
            chosen = "20V"
            for name, volts in ordered_ranges:
                if volts >= peak * 1.25:
                    chosen = name
                    break
            self.channels["A"]["range"] = chosen
            self.trigger["mode"] = "auto"
            self.trigger["source"] = "A"
            self.trigger["threshold"] = round(float(self.siggen["offset"]) if self.siggen["enabled"] else 0.0, 3)
            self.timebase = 9
            return

        # 1. Start at wide range (+/- 10V) and untriggered to measure true peak voltages safely
        active = [ch for ch in ("A", "B") if self.channels[ch]["enabled"]]
        if not active:
            self.channels["A"]["enabled"] = True
            active = ["A"]

        for ch in active:
            self.channels[ch]["range"] = "10V"
        self._apply_channels_locked()
        self.scope.disable_trigger()

        # Probe at medium timebase (~10 us/sample -> ~20 ms window)
        probe_tb = min(10, self.timebases[-1]["timebase"]) if self.timebases else 10
        blk = self.scope.capture_block(timebase=probe_tb, num_samples=2000, timeout_s=1.0)

        # Pick tightest non-clipping range for each enabled channel
        for ch in active:
            samples = blk.ch_a if ch == "A" else blk.ch_b
            if not samples:
                continue
            peak = max(abs(min(samples)), abs(max(samples)))
            chosen = "20V"
            for name, volts in ordered_ranges:
                if volts >= max(peak * 1.25, 0.03):
                    chosen = name
                    break
            self.channels[ch]["range"] = chosen

        self._apply_channels_locked()

        # 2. Re-capture at refined range to get accurate midpoint & frequency
        blk2 = self.scope.capture_block(timebase=probe_tb, num_samples=2000, timeout_s=1.0)
        primary = active[0]
        prim_samples = blk2.ch_a if primary == "A" else blk2.ch_b
        if prim_samples:
            st = measure_waveform(prim_samples, blk2.dt_seconds)
            # If signal is too fast for probe_tb (freq == 0 or near Nyquist), try faster timebase
            if st.freq_hz <= 0.0 or st.freq_hz > 0.15 / blk2.dt_seconds:
                fast_tb = max(2, probe_tb - 5)
                try:
                    blk_fast = self.scope.capture_block(timebase=fast_tb, num_samples=2000, timeout_s=1.0)
                    s_fast = blk_fast.ch_a if primary == "A" else blk_fast.ch_b
                    if s_fast:
                        st_fast = measure_waveform(s_fast, blk_fast.dt_seconds)
                        if st_fast.freq_hz > 0:
                            st = st_fast
                except Exception:
                    pass
            # If signal is very slow (< 100 Hz), try slower timebase
            elif st.freq_hz < 100.0 and probe_tb + 3 < len(self.timebases):
                try:
                    blk_slow = self.scope.capture_block(timebase=probe_tb + 3, num_samples=2000, timeout_s=1.5)
                    s_slow = blk_slow.ch_a if primary == "A" else blk_slow.ch_b
                    if s_slow:
                        st_slow = measure_waveform(s_slow, blk_slow.dt_seconds)
                        if st_slow.freq_hz > 0:
                            st = st_slow
                except Exception:
                    pass

            # Set trigger to waveform midpoint
            mid = 0.5 * (st.vmin + st.vmax)
            self.trigger["mode"] = "auto"
            self.trigger["source"] = primary
            self.trigger["direction"] = "rising"
            self.trigger["threshold"] = round(mid, 3)
            self.trigger["delay"] = -50.0

            # Pick timebase showing ~5 cycles across num_samples
            if st.freq_hz > 0.5 and self.timebases:
                target_span = 5.0 / st.freq_hz
                best_tb = self.timebase
                best_err = float("inf")
                for tb_info in self.timebases:
                    span = tb_info["dt_seconds"] * self.num_samples
                    if span <= 0:
                        continue
                    err = abs(math.log(span / target_span))
                    if err < best_err:
                        best_err = err
                        best_tb = tb_info["timebase"]
                self.timebase = best_tb

        self._apply_trigger_locked()

    def capture_frame_bytes(self) -> Optional[bytes]:
        with self.lock:
            if not self.running and not self.single_armed:
                return None
            was_single = self.single_armed
            tb = self.timebase
            n = self.num_samples
            range_a = RANGE_VOLTS[RANGE_BY_NAME[self.channels["A"]["range"]]]
            range_b = RANGE_VOLTS[RANGE_BY_NAME[self.channels["B"]["range"]]]

            if self.demo:
                dt_s = (2 ** tb) * 10e-9
                freq = float(self.siggen["freq"]) if self.siggen["enabled"] else 1000.0
                amp = 0.5 * float(self.siggen["vpp"]) if self.siggen["enabled"] else 1.0
                off = float(self.siggen["offset"]) if self.siggen["enabled"] else 0.0
                self._demo_phase += 0.15
                ch_a = (
                    [off + amp * math.sin(2 * math.pi * freq * i * dt_s) for i in range(n)]
                    if self.channels["A"]["enabled"]
                    else None
                )
                ch_b = (
                    [0.5 * math.cos(2 * math.pi * (freq * 0.5) * i * dt_s + self._demo_phase) for i in range(n)]
                    if self.channels["B"]["enabled"]
                    else None
                )
                if was_single:
                    self.single_armed = False
                return _pack_waveform_frame(dt_s, n, ch_a, ch_b, range_a, range_b, 0)

            if self.scope is None:
                return None
            try:
                timeout = 0.35 if self.trigger["mode"] in ("normal", "single") else 1.5
                blk = self.scope.capture_block(timebase=tb, num_samples=n, timeout_s=timeout)
                if was_single:
                    self.single_armed = False
                return _pack_waveform_frame(
                    blk.dt_seconds,
                    blk.num_samples,
                    blk.ch_a,
                    blk.ch_b,
                    range_a,
                    range_b,
                    blk.overflow,
                )
            except TimeoutError:
                return None
            except Exception as exc:
                print(f"[capture error] {exc}", file=sys.stderr)
                return None


class WebBridgeServer:
    def __init__(self, controller: ScopeController, web_dir: str, host: str = "127.0.0.1", port: int = 8765):
        self.controller = controller
        self.web_dir = os.path.abspath(web_dir)
        self.host = host
        self.port = port
        self.ws_clients: Set[asyncio.StreamWriter] = set()

    async def broadcast_text(self, text: str) -> None:
        frame = _ws_encode_frame(text.encode("utf-8"), 0x1)
        await self._broadcast_raw(frame)

    async def broadcast_binary(self, data: bytes) -> None:
        frame = _ws_encode_frame(data, 0x2)
        await self._broadcast_raw(frame)

    async def _broadcast_raw(self, frame: bytes) -> None:
        dead = []
        for w in list(self.ws_clients):
            try:
                w.write(frame)
                await w.drain()
            except Exception:
                dead.append(w)
        for w in dead:
            self.ws_clients.discard(w)
            try:
                w.close()
            except Exception:
                pass

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
        except Exception:
            writer.close()
            return

        lines = raw_head.decode("latin1", errors="replace").split("\r\n")
        if not lines:
            writer.close()
            return
        req_parts = lines[0].split(" ")
        if len(req_parts) < 2:
            writer.close()
            return
        path = req_parts[1].split("?")[0]
        headers: Dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        if headers.get("upgrade", "").lower() == "websocket" and path == "/ws":
            await self._handle_websocket(reader, writer, headers)
            return

        await self._handle_http(writer, path)

    async def _handle_http(self, writer: asyncio.StreamWriter, path: str) -> None:
        if path == "/api/status":
            body = json.dumps(self.controller.get_state_dict()).encode("utf-8")
            resp = (
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Cache-Control: no-store\r\n"
                + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
                + body
            )
            writer.write(resp)
            await writer.drain()
            writer.close()
            return

        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full_path = os.path.abspath(os.path.join(self.web_dir, rel))
        if not full_path.startswith(self.web_dir) or not os.path.isfile(full_path):
            body = b"404 Not Found"
            writer.write(
                b"HTTP/1.1 404 Not Found\r\nContent-Type: text/plain\r\n"
                + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
                + body
            )
            await writer.drain()
            writer.close()
            return

        ctype, _ = mimetypes.guess_type(full_path)
        ctype = ctype or "application/octet-stream"
        with open(full_path, "rb") as f:
            body = f.read()
        resp = (
            b"HTTP/1.1 200 OK\r\n"
            + f"Content-Type: {ctype}\r\n".encode("ascii")
            + b"Cache-Control: no-cache\r\n"
            + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
            + body
        )
        writer.write(resp)
        await writer.drain()
        writer.close()

    async def _handle_websocket(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, headers: Dict[str, str]
    ) -> None:
        key = headers.get("sec-websocket-key", "")
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode("ascii")).digest()).decode("ascii")
        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        ).encode("ascii")
        writer.write(handshake)
        await writer.drain()

        self.ws_clients.add(writer)
        try:
            # Send initial full state
            init_state = json.dumps(self.controller.get_state_dict())
            writer.write(_ws_encode_frame(init_state.encode("utf-8"), 0x1))
            await writer.drain()

            while True:
                opcode, payload = await _ws_read_frame(reader)
                if opcode is None or opcode == 0x8:  # close
                    break
                if opcode == 0x9:  # ping -> pong
                    writer.write(_ws_encode_frame(payload, 0xA))
                    await writer.drain()
                elif opcode == 0x1:  # text JSON command
                    try:
                        msg = json.loads(payload.decode("utf-8"))
                        new_state = await asyncio.to_thread(self.controller.handle_command, msg)
                        await self.broadcast_text(json.dumps(new_state))
                    except Exception as exc:
                        err = json.dumps({"type": "error", "message": str(exc)})
                        writer.write(_ws_encode_frame(err.encode("utf-8"), 0x1))
                        await writer.drain()
        finally:
            self.ws_clients.discard(writer)
            try:
                writer.close()
            except Exception:
                pass

    async def acquisition_loop(self) -> None:
        while True:
            if self.ws_clients and (self.controller.running or self.controller.single_armed):
                was_single = self.controller.single_armed
                frame = await asyncio.to_thread(self.controller.capture_frame_bytes)
                if frame is not None:
                    await self.broadcast_binary(frame)
                    if was_single and not self.controller.single_armed:
                        await self.broadcast_text(json.dumps(self.controller.get_state_dict()))
                await asyncio.sleep(0.02)  # ~30-50 FPS cap
            else:
                await asyncio.sleep(0.05)

    async def serve(self, open_browser: bool = True) -> None:
        server = await asyncio.start_server(self.handle_client, self.host, self.port)
        url = f"http://{self.host}:{self.port}"
        print(f"PicoScope 2000 Web Oscilloscope running at {url}")
        print(f"  Device: {self.controller.info.get('variant')} ({self.controller.info.get('batch_and_serial')})")
        print("  Press Ctrl+C to stop.")
        if open_browser:
            threading.Timer(0.6, lambda: webbrowser.open(url)).start()

        acq_task = asyncio.create_task(self.acquisition_loop())
        try:
            async with server:
                await server.serve_forever()
        finally:
            acq_task.cancel()


def main() -> None:
    parser = argparse.ArgumentParser(description="PicoScope 2000 Local Web Oscilloscope Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--demo", action="store_true", help="Run with simulated waveforms (no hardware required)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser")
    parser.add_argument(
        "--web-dir",
        default=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "web")),
        help="Path to web UI directory",
    )
    args = parser.parse_args()

    controller = ScopeController(demo=args.demo)
    try:
        controller.open()
    except Exception as exc:
        print(f"Error opening PicoScope: {exc}", file=sys.stderr)
        print("Tip: Pass --demo to launch the UI in simulator mode without hardware.", file=sys.stderr)
        sys.exit(1)

    bridge = WebBridgeServer(controller, web_dir=args.web_dir, host=args.host, port=args.port)
    try:
        asyncio.run(bridge.serve(open_browser=not args.no_browser))
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        controller.close()


if __name__ == "__main__":
    main()
