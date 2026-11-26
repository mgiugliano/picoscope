"""Cross-platform ctypes loader and raw C bindings for libps2000."""

import ctypes
from enum import IntEnum
import os
import platform
import sys
from typing import Optional


class Channel(IntEnum):
    A = 0
    B = 1
    C = 2
    D = 3
    EXTERNAL = 4
    NONE = 5


class Coupling(IntEnum):
    AC = 0
    DC = 1


class Range(IntEnum):
    MV_10 = 0
    MV_20 = 1
    MV_50 = 2
    MV_100 = 3
    MV_200 = 4
    MV_500 = 5
    V_1 = 6
    V_2 = 7
    V_5 = 8
    V_10 = 9
    V_20 = 10


RANGE_VOLTS = {
    Range.MV_10: 0.01,
    Range.MV_20: 0.02,
    Range.MV_50: 0.05,
    Range.MV_100: 0.1,
    Range.MV_200: 0.2,
    Range.MV_500: 0.5,
    Range.V_1: 1.0,
    Range.V_2: 2.0,
    Range.V_5: 5.0,
    Range.V_10: 10.0,
    Range.V_20: 20.0,
}

RANGE_BY_NAME = {
    "50mV": Range.MV_50,
    "100mV": Range.MV_100,
    "200mV": Range.MV_200,
    "500mV": Range.MV_500,
    "1V": Range.V_1,
    "2V": Range.V_2,
    "5V": Range.V_5,
    "10V": Range.V_10,
    "20V": Range.V_20,
}


class TimeUnits(IntEnum):
    FS = 0
    PS = 1
    NS = 2
    US = 3
    MS = 4
    S = 5


class TriggerDirection(IntEnum):
    RISING = 0
    FALLING = 1


class UnitInfo(IntEnum):
    DRIVER_VERSION = 0
    USB_VERSION = 1
    HARDWARE_VERSION = 2
    VARIANT_INFO = 3
    BATCH_AND_SERIAL = 4
    CAL_DATE = 5
    ERROR_CODE = 6
    KERNEL_DRIVER_VERSION = 7


class WaveType(IntEnum):
    SINE = 0
    SQUARE = 1
    TRIANGLE = 2
    RAMPUP = 3
    RAMPDOWN = 4
    DC = 5


class SweepType(IntEnum):
    UP = 0
    DOWN = 1
    UPDOWN = 2
    DOWNUP = 3


MAX_ADC_VALUE = 32767
AWG_MAX_SAMPLES = 4096
AWG_DAC_FREQ_HZ = 48_000_000.0
AWG_PHASE_ACC = 4294967296.0  # 2^32


def _candidate_paths():
    env_path = os.environ.get("PICOSCOPE_LIB")
    if env_path:
        yield env_path

    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    system = platform.system()
    if system == "Darwin":
        candidates = [
            "/Applications/PicoScope 7 T&M.app/Contents/Resources/libps2000.dylib",
            "/Applications/PicoScope 7 T&M.app/Contents/MonoBundle/libps2000.dylib",
            "/Applications/PicoScope 6.app/Contents/Resources/lib/libps2000.dylib",
            "/Library/Frameworks/PicoSDK.framework/Libraries/libps2000/libps2000.dylib",
            os.path.join(repo_root, "drivers", "macos", "libps2000.dylib"),
            "/usr/local/lib/libps2000.dylib",
            "/opt/homebrew/lib/libps2000.dylib",
        ]
    elif system == "Windows":
        prog = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        candidates = [
            os.path.join(prog, "Pico Technology", "SDK", "lib", "ps2000.dll"),
            os.path.join(prog, "Pico Technology", "PicoScope 7 T&M Stable", "ps2000.dll"),
            os.path.join(prog, "Pico Technology", "PicoScope 7 T&M Early Access", "ps2000.dll"),
            os.path.join(prog86, "Pico Technology", "SDK", "lib", "ps2000.dll"),
            os.path.join(repo_root, "drivers", "windows", "ps2000.dll"),
            "ps2000.dll",
        ]
    else:
        candidates = [
            "/opt/picoscope/lib/libps2000.so",
            os.path.join(repo_root, "drivers", "linux", "libps2000.so"),
            "/usr/local/lib/libps2000.so",
            "/usr/lib/libps2000.so",
            "libps2000.so",
        ]
    for p in candidates:
        yield p


def find_library() -> str:
    """Return the first existing path to the official ps2000 shared library."""
    for path in _candidate_paths():
        if os.path.isabs(path) and os.path.exists(path):
            return path
    # Fall back to system loader name
    system = platform.system()
    if system == "Windows":
        return "ps2000.dll"
    if system == "Darwin":
        return "libps2000.dylib"
    return "libps2000.so"


def _make_streaming_cb_type():
    proto = ctypes.WINFUNCTYPE if platform.system() == "Windows" else ctypes.CFUNCTYPE
    return proto(
        None,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_int16)),  # overviewBuffers
        ctypes.c_int16,   # overflow
        ctypes.c_uint32,  # triggeredAt
        ctypes.c_int16,   # triggered
        ctypes.c_int16,   # auto_stop
        ctypes.c_uint32,  # nValues
    )


STREAMING_CB_TYPE = _make_streaming_cb_type()


def load_library(lib_path: Optional[str] = None):
    """Load libps2000 and configure ctypes argtypes/restype."""
    path = lib_path or find_library()
    try:
        if platform.system() == "Windows":
            lib = ctypes.WinDLL(path)
        else:
            lib = ctypes.CDLL(path)
    except OSError as exc:
        hint = ""
        if platform.system() == "Darwin" and platform.machine() == "arm64":
            hint = (
                "\nHint (Apple Silicon): PicoScope 7's libps2000.dylib is x86_64. "
                "Run with Rosetta: `arch -x86_64 /usr/bin/python3 ...` or `./run_web.sh`."
            )
        raise OSError(f"Failed to load ps2000 library from '{path}': {exc}{hint}") from exc

    c_i16 = ctypes.c_int16
    c_i32 = ctypes.c_int32
    c_u32 = ctypes.c_uint32
    c_f32 = ctypes.c_float
    p_i16 = ctypes.POINTER(c_i16)
    p_i32 = ctypes.POINTER(c_i32)
    p_u8 = ctypes.POINTER(ctypes.c_uint8)

    lib.ps2000_open_unit.argtypes = []
    lib.ps2000_open_unit.restype = c_i16

    lib.ps2000_close_unit.argtypes = [c_i16]
    lib.ps2000_close_unit.restype = c_i16

    lib.ps2000_get_unit_info.argtypes = [c_i16, ctypes.c_char_p, c_i16, c_i16]
    lib.ps2000_get_unit_info.restype = c_i16

    lib.ps2000_flash_led.argtypes = [c_i16]
    lib.ps2000_flash_led.restype = c_i16

    lib.ps2000_set_channel.argtypes = [c_i16, c_i16, c_i16, c_i16, c_i16]
    lib.ps2000_set_channel.restype = c_i16

    lib.ps2000_get_timebase.argtypes = [c_i16, c_i16, c_i32, p_i32, p_i16, c_i16, p_i32]
    lib.ps2000_get_timebase.restype = c_i16

    lib.ps2000_set_trigger.argtypes = [c_i16, c_i16, c_i16, c_i16, c_i16, c_i16]
    lib.ps2000_set_trigger.restype = c_i16

    lib.ps2000_set_trigger2.argtypes = [c_i16, c_i16, c_i16, c_i16, c_f32, c_i16]
    lib.ps2000_set_trigger2.restype = c_i16

    lib.ps2000_run_block.argtypes = [c_i16, c_i32, c_i16, c_i16, p_i32]
    lib.ps2000_run_block.restype = c_i16

    lib.ps2000_ready.argtypes = [c_i16]
    lib.ps2000_ready.restype = c_i16

    lib.ps2000_get_values.argtypes = [c_i16, p_i16, p_i16, p_i16, p_i16, p_i16, c_i32]
    lib.ps2000_get_values.restype = c_i32

    lib.ps2000_stop.argtypes = [c_i16]
    lib.ps2000_stop.restype = c_i16

    lib.ps2000_run_streaming_ns.argtypes = [c_i16, c_u32, c_i32, c_u32, c_i16, c_u32, c_u32]
    lib.ps2000_run_streaming_ns.restype = c_i16

    lib.ps2000_get_streaming_last_values.argtypes = [c_i16, STREAMING_CB_TYPE]
    lib.ps2000_get_streaming_last_values.restype = c_i16

    lib.ps2000_set_sig_gen_built_in.argtypes = [
        c_i16, c_i32, c_u32, c_i32, c_f32, c_f32, c_f32, c_f32, c_i32, c_u32
    ]
    lib.ps2000_set_sig_gen_built_in.restype = c_i16

    lib.ps2000_set_sig_gen_arbitrary.argtypes = [
        c_i16, c_i32, c_u32, c_u32, c_u32, c_u32, c_u32, p_u8, c_i32, c_i32, c_u32
    ]
    lib.ps2000_set_sig_gen_arbitrary.restype = c_i16

    return lib
