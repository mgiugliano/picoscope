#include "ps2000_easy.h"
#include <stdio.h>

int main(void) {
    ps2k_device_t dev;
    if (ps2k_open(&dev) != 0) {
        fprintf(stderr, "Failed to open PicoScope 2000 device.\n");
        return 1;
    }

    ps2k_unit_info_t info;
    if (ps2k_get_info(&dev, &info) == 0) {
        printf("PicoScope 2000 Connected!\n");
        printf("  Variant:          %s\n", info.variant_info);
        printf("  Batch & Serial:   %s\n", info.batch_and_serial);
        printf("  Hardware Version: %s\n", info.hardware_version);
        printf("  USB Version:      %s\n", info.usb_version);
        printf("  Calibration Date: %s\n", info.cal_date);
        printf("  Driver Version:   %s\n", info.driver_version);
    }

    ps2k_flash_led(&dev);
    ps2k_close(&dev);
    return 0;
}
