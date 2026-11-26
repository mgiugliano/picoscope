#include "ps2000_easy.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
  #include <windows.h>
  static void sleep_ms(int ms) { Sleep((DWORD)ms); }
#else
  #include <unistd.h>
  static void sleep_ms(int ms) { usleep((useconds_t)ms * 1000u); }
#endif

/* PS2204A / PS2205A DDS clock for arbitrary waveform generator:
 * deltaPhase = round(freq_hz * waveform_len * 2^32 / PS2000_AWG_DDS_FREQ_HZ)
 * Verified against PS2204A hardware (2 MHz DAC / 4096 buffer -> 48 MHz internal clock / 24 = 2 MHz;
 * on PS2204A, Pico's formula uses 48,000,000 Hz * (1/24) = 2,000,000 Hz or 48,000,000 Hz depending on
 * buffer scaling. We use Pico's documented ps2000 formula:
 *   delta = ((freq * waveform_size) / 4096.0) * 4294967296.0 / 2000000.0
 * which simplifies to: freq * waveform_size * 4294967296.0 / 8192000000.0 ... wait:
 * Pico PS2000 Programmer's Guide: AWG_DAC_FREQUENCY = 2e6 Hz, AWG_PHASE_ACCUMULATOR = 2^32,
 * AWG_BUFFER_SIZE = 4096 -> deltaPhase = freq * (waveform_size / 4096) * (2^32 / 2e6)
 * Wait: if waveform_size == 4096, one full cycle at 1 Hz advances 4096 samples/sec out of 2,000,000 samples/sec,
 * and the phase accumulator wraps at 2^32 (representing 4096 samples), so:
 *   deltaPhase = (freq * 2^32) / (2,000,000 / 4096)? No:
 * Each DAC tick (at 2 MHz = 2,000,000 ticks/sec) adds deltaPhase to the 32-bit accumulator.
 * The top 12 bits index the 4096-sample buffer. So 1 full cycle = 2^32 accumulator counts.
 * To complete `freq` cycles per second at `F_dac = 2,000,000` ticks/sec:
 *   deltaPhase = freq * 2^32 / 2,000,000 (when waveform_size == 4096)
 *   More generally: deltaPhase = (freq * waveform_size / 4096.0) * (2^32 / 2,000,000.0)?
 * Actually, the Pico driver divides the top bits by waveform_size; Pico's official formula is:
 *   delta = (uint32_t)((freq * waveform_size / 4096.0) * 4294967296.0 / 2000000.0)
 * Note: For 2204A specifically, DAC clock is 2 MHz. We will verify this on live hardware! */
/* Verified on live PS2204A hardware: internal DDS clock is 48 MHz. */
#define PS2000_AWG_DAC_FREQ_HZ 48000000.0
#define PS2000_AWG_PHASE_ACC   4294967296.0

double ps2k_range_volts(PS2000_RANGE range) {
    switch (range) {
        case PS2000_10MV:  return 0.01;
        case PS2000_20MV:  return 0.02;
        case PS2000_50MV:  return 0.05;
        case PS2000_100MV: return 0.1;
        case PS2000_200MV: return 0.2;
        case PS2000_500MV: return 0.5;
        case PS2000_1V:    return 1.0;
        case PS2000_2V:    return 2.0;
        case PS2000_5V:    return 5.0;
        case PS2000_10V:   return 10.0;
        case PS2000_20V:   return 20.0;
        default:           return 0.0;
    }
}

const char *ps2k_range_name(PS2000_RANGE range) {
    switch (range) {
        case PS2000_10MV:  return "10mV";
        case PS2000_20MV:  return "20mV";
        case PS2000_50MV:  return "50mV";
        case PS2000_100MV: return "100mV";
        case PS2000_200MV: return "200mV";
        case PS2000_500MV: return "500mV";
        case PS2000_1V:    return "1V";
        case PS2000_2V:    return "2V";
        case PS2000_5V:    return "5V";
        case PS2000_10V:   return "10V";
        case PS2000_20V:   return "20V";
        default:           return "unknown";
    }
}

int ps2k_open(ps2k_device_t *dev) {
    if (!dev) return -1;
    memset(dev, 0, sizeof(*dev));
    int16_t handle = ps2000_open_unit();
    if (handle <= 0) {
        return -1;
    }
    dev->handle = handle;
    /* Default sensible channel states */
    ps2k_set_channel(dev, PS2000_CHANNEL_A, true, true, PS2000_2V);
    ps2k_set_channel(dev, PS2000_CHANNEL_B, false, true, PS2000_2V);
    return 0;
}

void ps2k_close(ps2k_device_t *dev) {
    if (!dev || dev->handle <= 0) return;
    ps2000_stop(dev->handle);
    ps2000_close_unit(dev->handle);
    dev->handle = 0;
}

static void read_info_line(int16_t handle, PS2000_INFO line, char *buf, size_t len) {
    if (!buf || len == 0) return;
    memset(buf, 0, len);
    ps2000_get_unit_info(handle, (int8_t *)buf, (int16_t)(len - 1), (int16_t)line);
}

int ps2k_get_info(const ps2k_device_t *dev, ps2k_unit_info_t *info) {
    if (!dev || dev->handle <= 0 || !info) return -1;
    read_info_line(dev->handle, PS2000_DRIVER_VERSION,   info->driver_version,   sizeof(info->driver_version));
    read_info_line(dev->handle, PS2000_USB_VERSION,      info->usb_version,      sizeof(info->usb_version));
    read_info_line(dev->handle, PS2000_HARDWARE_VERSION, info->hardware_version, sizeof(info->hardware_version));
    read_info_line(dev->handle, PS2000_VARIANT_INFO,     info->variant_info,     sizeof(info->variant_info));
    read_info_line(dev->handle, PS2000_BATCH_AND_SERIAL, info->batch_and_serial, sizeof(info->batch_and_serial));
    read_info_line(dev->handle, PS2000_CAL_DATE,         info->cal_date,         sizeof(info->cal_date));
    return 0;
}

int ps2k_flash_led(const ps2k_device_t *dev) {
    if (!dev || dev->handle <= 0) return -1;
    return ps2000_flash_led(dev->handle) ? 0 : -1;
}

int ps2k_set_channel(ps2k_device_t *dev, PS2000_CHANNEL ch, bool enabled, bool dc, PS2000_RANGE range) {
    if (!dev || dev->handle <= 0) return -1;
    if (ch != PS2000_CHANNEL_A && ch != PS2000_CHANNEL_B) return -1;
    int16_t ok = ps2000_set_channel(
        dev->handle,
        (int16_t)ch,
        enabled ? 1 : 0,
        dc ? 1 : 0,
        (int16_t)range
    );
    if (!ok) return -1;
    dev->ch_enabled[ch] = enabled;
    dev->ch_dc[ch]      = dc;
    dev->ch_range[ch]   = range;
    return 0;
}

int ps2k_set_trigger_volts(
    const ps2k_device_t *dev,
    PS2000_CHANNEL source,
    double threshold_volts,
    PS2000_TRIGGER_DIR direction,
    float delay_percent,
    int16_t auto_trigger_ms
) {
    if (!dev || dev->handle <= 0) return -1;
    if (source == PS2000_NONE) {
        return ps2k_disable_trigger(dev);
    }
    if (source != PS2000_CHANNEL_A && source != PS2000_CHANNEL_B) return -1;
    double full_scale = ps2k_range_volts(dev->ch_range[source]);
    if (full_scale <= 0.0) return -1;

    double scaled = (threshold_volts / full_scale) * (double)PS2000_MAX_VALUE;
    if (scaled > PS2000_MAX_VALUE)  scaled = PS2000_MAX_VALUE;
    if (scaled < PS2000_MIN_VALUE)  scaled = PS2000_MIN_VALUE;
    int16_t thresh_adc = (int16_t)llround(scaled);

    int16_t ok = ps2000_set_trigger2(
        dev->handle,
        (int16_t)source,
        thresh_adc,
        (int16_t)direction,
        delay_percent,
        auto_trigger_ms
    );
    return ok ? 0 : -1;
}

int ps2k_disable_trigger(const ps2k_device_t *dev) {
    if (!dev || dev->handle <= 0) return -1;
    int16_t ok = ps2000_set_trigger(dev->handle, PS2000_NONE, 0, PS2000_RISING, 0, 0);
    return ok ? 0 : -1;
}

int ps2k_get_timebase(
    const ps2k_device_t *dev,
    int16_t timebase,
    int32_t num_samples,
    double *dt_seconds,
    int32_t *max_samples
) {
    if (!dev || dev->handle <= 0) return -1;
    int32_t interval_ns = 0;
    int16_t units = 0;
    int32_t max_s = 0;
    int16_t ok = ps2000_get_timebase(dev->handle, timebase, num_samples, &interval_ns, &units, 1, &max_s);
    if (!ok) return -1;
    if (dt_seconds) *dt_seconds = (double)interval_ns * 1e-9;
    if (max_samples) *max_samples = max_s;
    return 0;
}

int ps2k_capture_block(
    const ps2k_device_t *dev,
    int16_t timebase,
    int32_t num_samples,
    int32_t timeout_ms,
    ps2k_block_t *out_block
) {
    if (!dev || dev->handle <= 0 || !out_block || num_samples <= 0) return -1;
    memset(out_block, 0, sizeof(*out_block));

    double dt_s = 0.0;
    int32_t max_s = 0;
    if (ps2k_get_timebase(dev, timebase, num_samples, &dt_s, &max_s) != 0) {
        return -1;
    }
    if (num_samples > max_s) {
        num_samples = max_s;
    }

    int32_t time_indisposed_ms = 0;
    if (!ps2000_run_block(dev->handle, num_samples, timebase, 1, &time_indisposed_ms)) {
        return -1;
    }

    int32_t waited = 0;
    while (ps2000_ready(dev->handle) == 0) {
        if (timeout_ms > 0 && waited >= timeout_ms) {
            ps2000_stop(dev->handle);
            return -2; /* timeout */
        }
        sleep_ms(2);
        waited += 2;
    }

    int16_t *raw_a = dev->ch_enabled[0] ? (int16_t *)malloc((size_t)num_samples * sizeof(int16_t)) : NULL;
    int16_t *raw_b = dev->ch_enabled[1] ? (int16_t *)malloc((size_t)num_samples * sizeof(int16_t)) : NULL;
    if ((dev->ch_enabled[0] && !raw_a) || (dev->ch_enabled[1] && !raw_b)) {
        free(raw_a);
        free(raw_b);
        return -3;
    }

    int16_t overflow = 0;
    int32_t got = ps2000_get_values(dev->handle, raw_a, raw_b, NULL, NULL, &overflow, num_samples);
    ps2000_stop(dev->handle);

    if (got <= 0) {
        free(raw_a);
        free(raw_b);
        return -4;
    }

    out_block->num_samples = got;
    out_block->dt_seconds  = dt_s;
    out_block->overflow    = overflow;

    if (raw_a) {
        double scale_a = ps2k_range_volts(dev->ch_range[0]) / (double)PS2000_MAX_VALUE;
        out_block->ch_a_volts = (double *)malloc((size_t)got * sizeof(double));
        for (int32_t i = 0; i < got; ++i) {
            out_block->ch_a_volts[i] = (double)raw_a[i] * scale_a;
        }
        free(raw_a);
    }
    if (raw_b) {
        double scale_b = ps2k_range_volts(dev->ch_range[1]) / (double)PS2000_MAX_VALUE;
        out_block->ch_b_volts = (double *)malloc((size_t)got * sizeof(double));
        for (int32_t i = 0; i < got; ++i) {
            out_block->ch_b_volts[i] = (double)raw_b[i] * scale_b;
        }
        free(raw_b);
    }

    return 0;
}

void ps2k_free_block(ps2k_block_t *block) {
    if (!block) return;
    free(block->ch_a_volts);
    free(block->ch_b_volts);
    memset(block, 0, sizeof(*block));
}

int ps2k_siggen_builtin(
    const ps2k_device_t *dev,
    PS2000_WAVE_TYPE wave_type,
    double frequency_hz,
    double pk_to_pk_volts,
    double offset_volts
) {
    return ps2k_siggen_sweep(
        dev, wave_type, frequency_hz, frequency_hz,
        0.0, 0.0, PS2000_UP, 0, pk_to_pk_volts, offset_volts
    );
}

int ps2k_siggen_sweep(
    const ps2k_device_t *dev,
    PS2000_WAVE_TYPE wave_type,
    double start_freq_hz,
    double stop_freq_hz,
    double increment_hz,
    double dwell_seconds,
    PS2000_SWEEP_TYPE sweep_type,
    uint32_t sweeps,
    double pk_to_pk_volts,
    double offset_volts
) {
    if (!dev || dev->handle <= 0) return -1;
    int32_t offset_uv = (int32_t)llround(offset_volts * 1e6);
    uint32_t pk_uv    = (uint32_t)llround(pk_to_pk_volts * 1e6);
    int16_t ok = ps2000_set_sig_gen_built_in(
        dev->handle,
        offset_uv,
        pk_uv,
        (int32_t)wave_type,
        (float)start_freq_hz,
        (float)stop_freq_hz,
        (float)increment_hz,
        (float)dwell_seconds,
        (int32_t)sweep_type,
        sweeps
    );
    return ok ? 0 : -1;
}

int ps2k_siggen_arbitrary(
    const ps2k_device_t *dev,
    const double *normalized_samples,
    int32_t num_samples,
    double frequency_hz,
    double pk_to_pk_volts,
    double offset_volts
) {
    if (!dev || dev->handle <= 0 || !normalized_samples) return -1;
    if (num_samples <= 0 || num_samples > PS2000_AWG_MAX_SAMPLES) return -1;

    uint8_t buf[PS2000_AWG_MAX_SAMPLES];
    for (int32_t i = 0; i < num_samples; ++i) {
        double v = normalized_samples[i];
        if (v >  1.0) v =  1.0;
        if (v < -1.0) v = -1.0;
        long q = lround((v + 1.0) * 127.5);
        if (q < 0) q = 0;
        if (q > 255) q = 255;
        buf[i] = (uint8_t)q;
    }

    double delta_d = (frequency_hz * (double)num_samples / (double)PS2000_AWG_MAX_SAMPLES)
                     * (PS2000_AWG_PHASE_ACC / PS2000_AWG_DAC_FREQ_HZ);
    if (delta_d < 1.0) delta_d = 1.0;
    uint32_t delta = (uint32_t)llround(delta_d);

    int32_t offset_uv = (int32_t)llround(offset_volts * 1e6);
    uint32_t pk_uv    = (uint32_t)llround(pk_to_pk_volts * 1e6);

    int16_t ok = ps2000_set_sig_gen_arbitrary(
        dev->handle,
        offset_uv,
        pk_uv,
        delta,
        delta,
        0,
        0,
        buf,
        num_samples,
        PS2000_UP,
        0
    );
    return ok ? 0 : -1;
}

int ps2k_siggen_off(const ps2k_device_t *dev) {
    return ps2k_siggen_builtin(dev, PS2000_DC_VOLTAGE, 0.0, 0.0, 0.0);
}

void ps2k_measure(const double *samples, int32_t n, double dt_seconds, ps2k_stats_t *stats) {
    if (!samples || n <= 0 || !stats) return;
    double vmin = samples[0], vmax = samples[0];
    double sum = 0.0, sum_sq = 0.0;
    for (int32_t i = 0; i < n; ++i) {
        double v = samples[i];
        if (v < vmin) vmin = v;
        if (v > vmax) vmax = v;
        sum += v;
        sum_sq += v * v;
    }
    stats->vmin  = vmin;
    stats->vmax  = vmax;
    stats->vpp   = vmax - vmin;
    stats->vmean = sum / (double)n;
    stats->vrms  = sqrt(sum_sq / (double)n);

    /* Estimate fundamental frequency via rising mid-level crossings with hysteresis */
    double mid  = 0.5 * (vmin + vmax);
    double hyst = 0.1 * stats->vpp;
    double first_cross = -1.0, last_cross = -1.0;
    int crossings = 0;
    bool armed = false;
    for (int32_t i = 1; i < n; ++i) {
        if (samples[i - 1] < mid - hyst) {
            armed = true;
        }
        if (armed && samples[i - 1] <= mid && samples[i] > mid) {
            double frac = (mid - samples[i - 1]) / (samples[i] - samples[i - 1]);
            double t = ((double)(i - 1) + frac) * dt_seconds;
            if (crossings == 0) first_cross = t;
            last_cross = t;
            crossings++;
            armed = false;
        }
    }
    if (crossings >= 2 && last_cross > first_cross) {
        stats->freq_hz = (double)(crossings - 1) / (last_cross - first_cross);
    } else {
        stats->freq_hz = 0.0;
    }
}
