"""High-level ergonomic Python API for PicoScope 2000 series."""

import ctypes
from dataclasses import dataclass
import math
import time
from typing import Dict, List, Optional, Sequence, Tuple, Union

try:
    import numpy as np  # type: ignore
except ImportError:
    np = None

from .driver import (
    AWG_DAC_FREQ_HZ,
    AWG_MAX_SAMPLES,
    AWG_PHASE_ACC,
    MAX_ADC_VALUE,
    RANGE_VOLTS,
    STREAMING_CB_TYPE,
    Channel,
    Coupling,
    Range,
    SweepType,
    TimeUnits,
    TriggerDirection,
    UnitInfo,
    WaveType,
    load_library,
)


@dataclass
class BlockCapture:
    """Result of a single block acquisition."""

    dt_seconds: float
    num_samples: int
    overflow: int
    ch_a: Optional[List[float]]
    ch_b: Optional[List[float]]

    @property
    def sample_rate_hz(self) -> float:
        return 1.0 / self.dt_seconds if self.dt_seconds > 0 else 0.0

    def time_axis(self):
        if np is not None:
            return np.arange(self.num_samples, dtype=np.float64) * self.dt_seconds
        return [i * self.dt_seconds for i in range(self.num_samples)]


@dataclass
class WaveformStats:
    vmin: float
    vmax: float
    vpp: float
    vmean: float
    vrms: float
    freq_hz: float
    duty_cycle: float


def measure_waveform(samples: Sequence[float], dt_seconds: float) -> WaveformStats:
    """Compute Vmin, Vmax, Vpp, Vmean, Vrms, fundamental frequency, and duty cycle."""
    n = len(samples)
    if n == 0:
        return WaveformStats(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    if np is not None and hasattr(samples, "dtype"):
        arr = samples
        vmin = float(arr.min())
        vmax = float(arr.max())
        vmean = float(arr.mean())
        vrms = float(math.sqrt(float((arr * arr).mean())))
    else:
        vmin = min(samples)
        vmax = max(samples)
        vmean = sum(samples) / n
        vrms = math.sqrt(sum(v * v for v in samples) / n)

    vpp = vmax - vmin
    mid = 0.5 * (vmin + vmax)
    hyst = 0.1 * vpp

    rising = []
    high_samples = 0
    armed = False
    for i in range(n):
        v = float(samples[i])
        if v >= mid:
            high_samples += 1
        if i == 0:
            continue
        prev = float(samples[i - 1])
        if prev < mid - hyst:
            armed = True
        if armed and prev <= mid < v:
            frac = (mid - prev) / (v - prev) if v != prev else 0.0
            rising.append(((i - 1) + frac) * dt_seconds)
            armed = False

    if len(rising) >= 2 and rising[-1] > rising[0]:
        freq_hz = (len(rising) - 1) / (rising[-1] - rising[0])
    else:
        freq_hz = 0.0

    duty_cycle = (high_samples / n) * 100.0 if vpp > 1e-4 else 0.0
    return WaveformStats(
        vmin=vmin,
        vmax=vmax,
        vpp=vpp,
        vmean=vmean,
        vrms=vrms,
        freq_hz=freq_hz,
        duty_cycle=duty_cycle,
    )


class PicoScope2000:
    """Context-managed interface to a PicoScope 2000 (2204A/2205A) USB oscilloscope."""

    def __init__(self, lib_path: Optional[str] = None, use_numpy: bool = True):
        self._lib = load_library(lib_path)
        self._use_numpy = bool(use_numpy and np is not None)
        self._handle: int = 0
        self._ch_enabled: Dict[Channel, bool] = {Channel.A: True, Channel.B: False}
        self._ch_coupling: Dict[Channel, Coupling] = {Channel.A: Coupling.DC, Channel.B: Coupling.DC}
        self._ch_range: Dict[Channel, Range] = {Channel.A: Range.V_2, Channel.B: Range.V_2}

    @property
    def handle(self) -> int:
        return self._handle

    @property
    def is_open(self) -> bool:
        return self._handle > 0

    def open(self) -> "PicoScope2000":
        if self._handle > 0:
            return self
        h = int(self._lib.ps2000_open_unit())
        if h <= 0:
            raise RuntimeError(
                "Could not open PicoScope 2000 unit (handle=%d). "
                "Make sure the device is connected and PicoScope 7 is closed." % h
            )
        self._handle = h
        self.set_channel(Channel.A, enabled=True, coupling=Coupling.DC, voltage_range=Range.V_2)
        self.set_channel(Channel.B, enabled=False, coupling=Coupling.DC, voltage_range=Range.V_2)
        return self

    def close(self) -> None:
        if self._handle > 0:
            try:
                self._lib.ps2000_stop(self._handle)
            finally:
                self._lib.ps2000_close_unit(self._handle)
                self._handle = 0

    def __enter__(self) -> "PicoScope2000":
        return self.open()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _require_open(self) -> None:
        if self._handle <= 0:
            raise RuntimeError("PicoScope2000 is not open. Call open() or use `with PicoScope2000() as scope:`.")

    def get_info(self) -> Dict[str, str]:
        self._require_open()
        buf = ctypes.create_string_buffer(256)
        fields = {
            "driver_version": UnitInfo.DRIVER_VERSION,
            "usb_version": UnitInfo.USB_VERSION,
            "hardware_version": UnitInfo.HARDWARE_VERSION,
            "variant": UnitInfo.VARIANT_INFO,
            "batch_and_serial": UnitInfo.BATCH_AND_SERIAL,
            "cal_date": UnitInfo.CAL_DATE,
        }
        out: Dict[str, str] = {}
        for key, line in fields.items():
            self._lib.ps2000_get_unit_info(self._handle, buf, 255, int(line))
            out[key] = buf.value.decode("utf-8", errors="replace")
        return out

    def flash_led(self) -> None:
        self._require_open()
        self._lib.ps2000_flash_led(self._handle)

    def set_channel(
        self,
        channel: Channel,
        enabled: bool = True,
        coupling: Coupling = Coupling.DC,
        voltage_range: Range = Range.V_2,
    ) -> None:
        self._require_open()
        if channel not in (Channel.A, Channel.B):
            raise ValueError("Only Channel.A and Channel.B are supported on PS2204A/2205A")
        ok = self._lib.ps2000_set_channel(
            self._handle,
            int(channel),
            1 if enabled else 0,
            1 if coupling == Coupling.DC else 0,
            int(voltage_range),
        )
        if not ok:
            raise RuntimeError(f"ps2000_set_channel failed for {channel.name}")
        self._ch_enabled[channel] = bool(enabled)
        self._ch_coupling[channel] = coupling
        self._ch_range[channel] = voltage_range

    def set_trigger(
        self,
        source: Channel = Channel.A,
        threshold_volts: float = 0.0,
        direction: TriggerDirection = TriggerDirection.RISING,
        delay_percent: float = -50.0,
        auto_trigger_ms: int = 500,
    ) -> None:
        self._require_open()
        if source == Channel.NONE:
            self.disable_trigger()
            return
        full_scale = RANGE_VOLTS[self._ch_range[source]]
        scaled = (threshold_volts / full_scale) * MAX_ADC_VALUE
        scaled = max(-MAX_ADC_VALUE, min(MAX_ADC_VALUE, scaled))
        thresh_adc = int(round(scaled))
        ok = self._lib.ps2000_set_trigger2(
            self._handle,
            int(source),
            thresh_adc,
            int(direction),
            float(delay_percent),
            int(auto_trigger_ms),
        )
        if not ok:
            raise RuntimeError("ps2000_set_trigger2 failed")

    def disable_trigger(self) -> None:
        self._require_open()
        ok = self._lib.ps2000_set_trigger(self._handle, int(Channel.NONE), 0, 0, 0, 0)
        if not ok:
            raise RuntimeError("ps2000_set_trigger(NONE) failed")

    def get_timebase(self, timebase: int, num_samples: int = 2000) -> Tuple[float, int]:
        """Return (dt_seconds, max_samples) for the given hardware timebase index."""
        self._require_open()
        interval_ns = ctypes.c_int32(0)
        units = ctypes.c_int16(0)
        max_samples = ctypes.c_int32(0)
        ok = self._lib.ps2000_get_timebase(
            self._handle,
            int(timebase),
            int(num_samples),
            ctypes.byref(interval_ns),
            ctypes.byref(units),
            1,
            ctypes.byref(max_samples),
        )
        if not ok:
            raise ValueError(f"Invalid timebase={timebase} for num_samples={num_samples}")
        return float(interval_ns.value) * 1e-9, int(max_samples.value)

    def list_timebases(self, num_samples: int = 2000) -> List[Dict[str, Union[int, float]]]:
        """Query all valid timebases for the current channel configuration."""
        result = []
        for tb in range(0, 24):
            try:
                dt_s, max_s = self.get_timebase(tb, num_samples)
                if dt_s > 0:
                    result.append(
                        {
                            "timebase": tb,
                            "dt_seconds": dt_s,
                            "sample_rate_hz": 1.0 / dt_s,
                            "max_samples": max_s,
                        }
                    )
            except ValueError:
                continue
        return result

    def capture_block(
        self,
        timebase: int = 10,
        num_samples: int = 2000,
        timeout_s: float = 3.0,
    ) -> BlockCapture:
        """Acquire a single block of samples from enabled channels."""
        self._require_open()
        dt_s, max_s = self.get_timebase(timebase, num_samples)
        n = min(int(num_samples), max_s)

        indisposed_ms = ctypes.c_int32(0)
        ok = self._lib.ps2000_run_block(self._handle, n, int(timebase), 1, ctypes.byref(indisposed_ms))
        if not ok:
            raise RuntimeError("ps2000_run_block failed")

        deadline = time.monotonic() + timeout_s
        while True:
            rdy = int(self._lib.ps2000_ready(self._handle))
            if rdy > 0:
                break
            if rdy < 0:
                self._lib.ps2000_stop(self._handle)
                raise RuntimeError("ps2000_ready returned error")
            if time.monotonic() > deadline:
                self._lib.ps2000_stop(self._handle)
                raise TimeoutError("Timed out waiting for PicoScope block capture")
            time.sleep(0.002)

        buf_a = (ctypes.c_int16 * n)() if self._ch_enabled[Channel.A] else None
        buf_b = (ctypes.c_int16 * n)() if self._ch_enabled[Channel.B] else None
        overflow = ctypes.c_int16(0)

        got = int(
            self._lib.ps2000_get_values(
                self._handle,
                buf_a,
                buf_b,
                None,
                None,
                ctypes.byref(overflow),
                n,
            )
        )
        self._lib.ps2000_stop(self._handle)
        if got <= 0:
            raise RuntimeError("ps2000_get_values returned 0 samples")

        ch_a = None
        ch_b = None
        if buf_a is not None:
            scale_a = RANGE_VOLTS[self._ch_range[Channel.A]] / MAX_ADC_VALUE
            if self._use_numpy:
                ch_a = np.ctypeslib.as_array(buf_a)[:got].astype(np.float64) * scale_a
            else:
                ch_a = [buf_a[i] * scale_a for i in range(got)]
        if buf_b is not None:
            scale_b = RANGE_VOLTS[self._ch_range[Channel.B]] / MAX_ADC_VALUE
            if self._use_numpy:
                ch_b = np.ctypeslib.as_array(buf_b)[:got].astype(np.float64) * scale_b
            else:
                ch_b = [buf_b[i] * scale_b for i in range(got)]

        return BlockCapture(
            dt_seconds=dt_s,
            num_samples=got,
            overflow=int(overflow.value),
            ch_a=ch_a,
            ch_b=ch_b,
        )

    def stream_samples(
        self,
        sample_interval_us: int = 100,
        total_samples: int = 5000,
        timeout_s: float = 5.0,
    ) -> BlockCapture:
        """Continuous streaming acquisition using ps2000_run_streaming_ns."""
        self._require_open()
        interval_us = max(1, int(sample_interval_us))
        overview_size = max(15000, int(total_samples))
        ok = self._lib.ps2000_run_streaming_ns(
            self._handle,
            interval_us,
            int(TimeUnits.US),
            int(total_samples),
            1,  # auto_stop
            1,  # aggregation = 1
            overview_size,
        )
        if not ok:
            raise RuntimeError("ps2000_run_streaming_ns failed")

        acc_a: List[float] = []
        acc_b: List[float] = []
        scale_a = RANGE_VOLTS[self._ch_range[Channel.A]] / MAX_ADC_VALUE
        scale_b = RANGE_VOLTS[self._ch_range[Channel.B]] / MAX_ADC_VALUE
        done = [False]
        overflow_acc = [0]

        @STREAMING_CB_TYPE
        def _cb(overview_buffers, overflow, triggered_at, triggered, auto_stop, n_values):
            overflow_acc[0] |= int(overflow)
            if n_values > 0:
                if self._ch_enabled[Channel.A] and overview_buffers[0]:
                    ptr_a = overview_buffers[0]
                    acc_a.extend(ptr_a[i] * scale_a for i in range(n_values))
                if self._ch_enabled[Channel.B] and overview_buffers[2]:
                    ptr_b = overview_buffers[2]
                    acc_b.extend(ptr_b[i] * scale_b for i in range(n_values))
            if auto_stop:
                done[0] = True

        deadline = time.monotonic() + timeout_s
        try:
            while not done[0] and time.monotonic() < deadline:
                self._lib.ps2000_get_streaming_last_values(self._handle, _cb)
                n_collected = len(acc_a) if self._ch_enabled[Channel.A] else len(acc_b)
                if n_collected >= total_samples:
                    break
                time.sleep(0.01)
        finally:
            self._lib.ps2000_stop(self._handle)

        ch_a = (
            (np.array(acc_a[:total_samples], dtype=np.float64) if self._use_numpy else acc_a[:total_samples])
            if self._ch_enabled[Channel.A]
            else None
        )
        ch_b = (
            (np.array(acc_b[:total_samples], dtype=np.float64) if self._use_numpy else acc_b[:total_samples])
            if self._ch_enabled[Channel.B]
            else None
        )
        got = len(ch_a) if ch_a is not None else (len(ch_b) if ch_b is not None else 0)
        return BlockCapture(
            dt_seconds=interval_us * 1e-6,
            num_samples=got,
            overflow=overflow_acc[0],
            ch_a=ch_a,
            ch_b=ch_b,
        )

    def set_siggen_builtin(
        self,
        wave_type: WaveType = WaveType.SINE,
        frequency_hz: float = 1000.0,
        pk_to_pk_volts: float = 2.0,
        offset_volts: float = 0.0,
        stop_frequency_hz: Optional[float] = None,
        increment_hz: float = 0.0,
        dwell_seconds: float = 0.0,
        sweep_type: SweepType = SweepType.UP,
        sweeps: int = 0,
    ) -> None:
        self._require_open()
        stop_f = frequency_hz if stop_frequency_hz is None else stop_frequency_hz
        ok = self._lib.ps2000_set_sig_gen_built_in(
            self._handle,
            int(round(offset_volts * 1e6)),
            int(round(max(0.0, pk_to_pk_volts) * 1e6)),
            int(wave_type),
            float(frequency_hz),
            float(stop_f),
            float(increment_hz),
            float(dwell_seconds),
            int(sweep_type),
            int(sweeps),
        )
        if not ok:
            raise RuntimeError("ps2000_set_sig_gen_built_in failed")

    def set_siggen_arbitrary(
        self,
        normalized_samples: Sequence[float],
        frequency_hz: float = 1000.0,
        pk_to_pk_volts: float = 2.0,
        offset_volts: float = 0.0,
    ) -> None:
        """Synthesize an arbitrary waveform from samples in [-1.0, +1.0] (max 4096 samples)."""
        self._require_open()
        n = len(normalized_samples)
        if n <= 0 or n > AWG_MAX_SAMPLES:
            raise ValueError(f"Arbitrary waveform length must be 1..{AWG_MAX_SAMPLES}, got {n}")

        buf = (ctypes.c_uint8 * n)()
        for i, v in enumerate(normalized_samples):
            vc = max(-1.0, min(1.0, float(v)))
            buf[i] = max(0, min(255, int(round((vc + 1.0) * 127.5))))

        delta = int(
            round(
                (float(frequency_hz) * n / AWG_MAX_SAMPLES)
                * (AWG_PHASE_ACC / AWG_DAC_FREQ_HZ)
            )
        )
        delta = max(1, delta)

        ok = self._lib.ps2000_set_sig_gen_arbitrary(
            self._handle,
            int(round(offset_volts * 1e6)),
            int(round(max(0.0, pk_to_pk_volts) * 1e6)),
            delta,
            delta,
            0,
            0,
            buf,
            n,
            int(SweepType.UP),
            0,
        )
        if not ok:
            raise RuntimeError("ps2000_set_sig_gen_arbitrary failed")

    def siggen_off(self) -> None:
        self.set_siggen_builtin(WaveType.DC, frequency_hz=0.0, pk_to_pk_volts=0.0, offset_volts=0.0)
