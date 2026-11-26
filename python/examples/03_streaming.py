"""Continuous streaming acquisition example."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from picoscope2000 import Channel, Coupling, PicoScope2000, Range, WaveType, measure_waveform


def main():
    with PicoScope2000() as scope:
        scope.set_channel(Channel.A, enabled=True, coupling=Coupling.DC, voltage_range=Range.V_2)
        scope.set_channel(Channel.B, enabled=False)
        scope.set_siggen_builtin(WaveType.SINE, frequency_hz=250.0, pk_to_pk_volts=2.0, offset_volts=0.0)

        blk = scope.stream_samples(sample_interval_us=50, total_samples=4000)
        stats = measure_waveform(blk.ch_a, blk.dt_seconds)
        print(f"Streamed {blk.num_samples} samples at {blk.sample_rate_hz/1e3:.2f} kS/s")
        print(f"Ch A: Vpp={stats.vpp:.4f} V, Vrms={stats.vrms:.4f} V, Freq={stats.freq_hz:.2f} Hz")
        scope.siggen_off()


if __name__ == "__main__":
    main()
