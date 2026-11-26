"""Built-in waveform and custom arbitrary waveform synthesis example."""

import math
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from picoscope2000 import PicoScope2000, WaveType


def main():
    with PicoScope2000() as scope:
        print("1. Built-in 1 kHz, 2.0 Vpp sine wave (3 s)...")
        scope.set_siggen_builtin(WaveType.SINE, frequency_hz=1000.0, pk_to_pk_volts=2.0, offset_volts=0.0)
        time.sleep(3)

        print("2. Custom arbitrary dual-tone waveform (sin(x) + 0.5*sin(3x)) at 2 kHz (3 s)...")
        n = 4096
        awg = [(math.sin(2 * math.pi * i / n) + 0.5 * math.sin(6 * math.pi * i / n)) / 1.5 for i in range(n)]
        scope.set_siggen_arbitrary(awg, frequency_hz=2000.0, pk_to_pk_volts=2.0, offset_volts=0.0)
        time.sleep(3)

        scope.siggen_off()
        print("Signal generator turned off.")


if __name__ == "__main__":
    main()
