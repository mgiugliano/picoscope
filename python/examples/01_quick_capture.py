"""Quick triggered dual-channel capture example."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from picoscope2000 import Channel, Coupling, PicoScope2000, Range, TriggerDirection, measure_waveform


def main():
    with PicoScope2000() as scope:
        info = scope.get_info()
        print("Connected:", info["variant"], info["batch_and_serial"])

        scope.set_channel(Channel.A, enabled=True, coupling=Coupling.DC, voltage_range=Range.V_2)
        scope.set_channel(Channel.B, enabled=True, coupling=Coupling.DC, voltage_range=Range.V_2)
        scope.set_trigger(Channel.A, threshold_volts=0.0, direction=TriggerDirection.RISING, delay_percent=-50.0, auto_trigger_ms=500)

        blk = scope.capture_block(timebase=10, num_samples=2000)
        stats_a = measure_waveform(blk.ch_a, blk.dt_seconds)
        stats_b = measure_waveform(blk.ch_b, blk.dt_seconds)
        print(f"Sample rate: {blk.sample_rate_hz/1e3:.2f} kS/s ({blk.num_samples} samples)")
        print(f"Ch A: Vpp={stats_a.vpp:.4f} V, Vrms={stats_a.vrms:.4f} V, Freq={stats_a.freq_hz:.2f} Hz")
        print(f"Ch B: Vpp={stats_b.vpp:.4f} V, Vrms={stats_b.vrms:.4f} V, Freq={stats_b.freq_hz:.2f} Hz")


if __name__ == "__main__":
    main()
