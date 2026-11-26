"""Automated hardware-in-the-loop BNC loopback verification (AWG Out -> Ch A In)."""

import math
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python"))

from picoscope2000 import (
    Channel,
    Coupling,
    PicoScope2000,
    Range,
    TriggerDirection,
    WaveType,
    measure_waveform,
)


def dft_magnitude_at(samples, dt_s, target_freq_hz):
    """Compute single-bin Goertzel/DFT amplitude (in V peak) at target_freq_hz."""
    n = len(samples)
    re = 0.0
    im = 0.0
    w = 2.0 * math.pi * target_freq_hz * dt_s
    for i, x in enumerate(samples):
        ang = w * i
        re += x * math.cos(ang)
        im -= x * math.sin(ang)
    return 2.0 * math.hypot(re, im) / n


def check(label, actual, expected, rel_tol=0.12, abs_tol=0.05):
    err = abs(actual - expected)
    ok = err <= (abs(expected) * rel_tol + abs_tol)
    tag = "PASS" if ok else "FAIL"
    print(f"  [{tag}] {label}: actual={actual:.4f}, expected={expected:.4f}")
    return ok


def capture_settled(scope, timebase, num_samples=4000):
    time.sleep(0.08)
    # Throwaway capture after signal change so DAC/analog front-end settles
    scope.capture_block(timebase=timebase, num_samples=num_samples)
    return scope.capture_block(timebase=timebase, num_samples=num_samples)


def main():
    all_ok = True
    with PicoScope2000(use_numpy=False) as scope:
        info = scope.get_info()
        print(f"Opened PicoScope {info['variant']} (Serial: {info['batch_and_serial']})")
        scope.set_channel(Channel.A, enabled=True, coupling=Coupling.DC, voltage_range=Range.V_2)
        scope.set_channel(Channel.B, enabled=False)
        scope.set_trigger(Channel.A, threshold_volts=0.0, direction=TriggerDirection.RISING, delay_percent=-50.0, auto_trigger_ms=1000)

        # 1. Built-in Sine 1 kHz, 2.0 Vpp
        print("\n[1] Built-in Sine: 1000 Hz, 2.0 Vpp")
        scope.set_siggen_builtin(WaveType.SINE, frequency_hz=1000.0, pk_to_pk_volts=2.0, offset_volts=0.0)
        blk = capture_settled(scope, timebase=11, num_samples=4000)
        st = measure_waveform(blk.ch_a, blk.dt_seconds)
        all_ok &= check("Vpp (V)", st.vpp, 2.0)
        all_ok &= check("Vrms (V)", st.vrms, 2.0 / (2.0 * math.sqrt(2.0)))
        all_ok &= check("Freq (Hz)", st.freq_hz, 1000.0, rel_tol=0.03, abs_tol=10.0)

        # 2. Built-in Sine 10 kHz, 1.0 Vpp
        print("\n[2] Built-in Sine: 10000 Hz, 1.0 Vpp")
        scope.set_siggen_builtin(WaveType.SINE, frequency_hz=10000.0, pk_to_pk_volts=1.0, offset_volts=0.0)
        blk = capture_settled(scope, timebase=8, num_samples=4000)
        st = measure_waveform(blk.ch_a, blk.dt_seconds)
        all_ok &= check("Vpp (V)", st.vpp, 1.0)
        all_ok &= check("Freq (Hz)", st.freq_hz, 10000.0, rel_tol=0.03, abs_tol=50.0)

        # 3. Built-in Square 2 kHz, 1.5 Vpp
        print("\n[3] Built-in Square: 2000 Hz, 1.5 Vpp")
        scope.set_siggen_builtin(WaveType.SQUARE, frequency_hz=2000.0, pk_to_pk_volts=1.5, offset_volts=0.0)
        blk = capture_settled(scope, timebase=10, num_samples=4000)
        st = measure_waveform(blk.ch_a, blk.dt_seconds)
        all_ok &= check("Vpp (V)", st.vpp, 1.5, rel_tol=0.15)
        all_ok &= check("Freq (Hz)", st.freq_hz, 2000.0, rel_tol=0.03, abs_tol=20.0)
        all_ok &= check("Duty (%)", st.duty_cycle, 50.0, rel_tol=0.10, abs_tol=3.0)

        # 4. Built-in Triangle 1 kHz, 2.0 Vpp
        print("\n[4] Built-in Triangle: 1000 Hz, 2.0 Vpp")
        scope.set_siggen_builtin(WaveType.TRIANGLE, frequency_hz=1000.0, pk_to_pk_volts=2.0, offset_volts=0.0)
        blk = capture_settled(scope, timebase=11, num_samples=4000)
        st = measure_waveform(blk.ch_a, blk.dt_seconds)
        all_ok &= check("Vpp (V)", st.vpp, 2.0)
        all_ok &= check("Vrms (V)", st.vrms, 2.0 / (2.0 * math.sqrt(3.0)))
        all_ok &= check("Freq (Hz)", st.freq_hz, 1000.0, rel_tol=0.03, abs_tol=10.0)

        # 5. Custom Arbitrary Waveform: Dual-tone sin(x) + 0.5*sin(3x) at 1000 Hz
        print("\n[5] Custom AWG Dual-Tone (1 kHz + 3 kHz), 2.0 Vpp")
        n_awg = 4096
        awg = [
            (math.sin(2.0 * math.pi * i / n_awg) + 0.5 * math.sin(6.0 * math.pi * i / n_awg)) / 1.5
            for i in range(n_awg)
        ]
        # Normalize exact peak-to-peak to [-1, +1]
        max_a = max(abs(x) for x in awg)
        awg = [x / max_a for x in awg]
        scope.set_siggen_arbitrary(awg, frequency_hz=1000.0, pk_to_pk_volts=2.0, offset_volts=0.0)
        blk = capture_settled(scope, timebase=11, num_samples=4000)
        mag_1k = dft_magnitude_at(blk.ch_a, blk.dt_seconds, 1000.0)
        mag_3k = dft_magnitude_at(blk.ch_a, blk.dt_seconds, 3000.0)
        mag_2k = dft_magnitude_at(blk.ch_a, blk.dt_seconds, 2000.0)
        ratio = mag_3k / mag_1k if mag_1k > 1e-6 else 0.0
        print(f"  DFT peaks: 1kHz={mag_1k:.4f} V, 2kHz={mag_2k:.4f} V, 3kHz={mag_3k:.4f} V (3k/1k ratio={ratio:.3f})")
        all_ok &= check("1 kHz fundamental (V)", mag_1k, (1.0 / 1.5) / max_a, rel_tol=0.12, abs_tol=0.05)
        all_ok &= check("3kHz / 1kHz harmonic ratio", ratio, 0.5, rel_tol=0.10, abs_tol=0.03)
        all_ok &= check("2 kHz noise floor < 0.1 V", mag_2k, 0.0, rel_tol=0.0, abs_tol=0.05)

        # 6. Continuous streaming acquisition at 500 Hz
        print("\n[6] Continuous Streaming: 500 Hz Sine, 2.0 Vpp")
        scope.disable_trigger()
        scope.set_siggen_builtin(WaveType.SINE, frequency_hz=500.0, pk_to_pk_volts=2.0, offset_volts=0.0)
        time.sleep(0.08)
        sblk = scope.stream_samples(sample_interval_us=50, total_samples=4000)
        st = measure_waveform(sblk.ch_a, sblk.dt_seconds)
        all_ok &= check("Streamed samples", float(sblk.num_samples), 4000.0, rel_tol=0.01, abs_tol=1.0)
        all_ok &= check("Stream Vpp (V)", st.vpp, 2.0)
        all_ok &= check("Stream Freq (Hz)", st.freq_hz, 500.0, rel_tol=0.05, abs_tol=10.0)

        scope.siggen_off()

    print("\n====================================")
    print("PYTHON LOOPBACK SUITE:", "ALL PASSED" if all_ok else "SOME FAILED")
    print("====================================")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
