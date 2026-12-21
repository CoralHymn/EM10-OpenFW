#include "camera.h"

static void uart_putc(char value)
{
    REG8(EM10_UART_TXD) = (uint8_t)value;
}

static void uart_puts(const char *text)
{
    while (*text != '\0') {
        if (*text == '\n') {
            uart_putc('\r');
        }
        uart_putc(*text);
        ++text;
    }
}

static void osd_clear_visible(void)
{
    uint8_t *row = osd_start;

    for (uint32_t y = 0; y < EM10_OSD_HEIGHT; ++y) {
        uint32_t *words = (uint32_t *)row;
        for (uint32_t x = 0; x < EM10_OSD_WIDTH / 4u; ++x) {
            *words++ = 0u;
        }
        row += EM10_OSD_STRIDE;
    }
}

static void overlay_border(uint8_t color)
{
    uint8_t *row = osd_start;

    for (uint32_t y = 0; y < EM10_OSD_HEIGHT; ++y) {
        if (y == 0u || y + 1u == EM10_OSD_HEIGHT) {
            uint8_t *pixels = row;
            for (uint32_t x = 0; x < EM10_OSD_WIDTH; ++x) {
                *pixels++ = color;
            }
        } else {
            row[0] = color;
            row[EM10_OSD_WIDTH - 1u] = color;
        }
        row += EM10_OSD_STRIDE;
    }
}

static void draw_overlay(uint8_t color)
{
    uint8_t *row = osd_start;
    uint8_t *vertical = osd_start + 360u;

    osd_clear_visible();
    overlay_border(color);
    for (uint32_t y = 0; y < EM10_OSD_HEIGHT; ++y) {
        if (y == EM10_OSD_HEIGHT / 2u) {
            uint8_t *pixels = row + 300u;
            for (uint32_t x = 0; x < 120u; ++x) {
                *pixels++ = EM10_OSD_WHITE;
            }
        }
        row += EM10_OSD_STRIDE;
    }
    for (uint32_t y = 0; y < 120u; ++y) {
        *vertical = EM10_OSD_WHITE;
        vertical += EM10_OSD_STRIDE;
    }
}

static int wait_for_capture(void)
{
    uint32_t timeout = 2000000u;

    while ((REG32(EM10_CAMERA_BASE + EM10_CAMERA_CAPTURE_STATUS) & EM10_CAMERA_CAPTURE_DONE) == 0u) {
        if (--timeout == 0u) {
            return 1;
        }
    }
    return 0;
}

int camera_main(void)
{
    uint32_t exposure = 50u;

    uart_puts("EM10-OpenFW " EM10_VERSION " camera\n");
    uart_puts("camera init\n");
    if (REG32(EM10_CAMERA_BASE + EM10_CAMERA_VERSION) != 0x00020000u) {
        uart_puts("camera ABI FAIL\n");
        return 1;
    }
    if (REG32(EM10_CAMERA_BASE + EM10_CAMERA_WIDTH) != EM10_OSD_WIDTH ||
        REG32(EM10_CAMERA_BASE + EM10_CAMERA_HEIGHT) != EM10_OSD_HEIGHT) {
        uart_puts("camera geometry FAIL\n");
        return 1;
    }

    REG32(EM10_CAMERA_BASE + EM10_CAMERA_EXPOSURE) = exposure;
    REG32(EM10_CAMERA_BASE + EM10_CAMERA_FOCUS) = 50u;
    REG32(EM10_CAMERA_BASE + EM10_CAMERA_SCENE) = 1u;
    REG32(EM10_CAMERA_BASE + EM10_CAMERA_CONTROL) =
        EM10_CAMERA_CTRL_ENABLE | EM10_CAMERA_CTRL_PREVIEW;
    draw_overlay(EM10_OSD_GREEN);
    REG32(EM10_CAMERA_BASE + EM10_CAMERA_DEBUG) = 1u;
    uart_puts("preview ready\n");

    for (;;) {
        if ((REG32(EM10_CAMERA_BASE + EM10_CAMERA_KEY_STATUS) &
             (EM10_CAMERA_KEY_PENDING | EM10_CAMERA_KEY_PRESSED)) ==
            (EM10_CAMERA_KEY_PENDING | EM10_CAMERA_KEY_PRESSED)) {
            uint32_t key = REG32(EM10_CAMERA_BASE + EM10_CAMERA_KEY_CODE);

            if (key == EM10_KEY_SHUTTER) {
                uart_puts("shutter\n");
                REG32(EM10_CAMERA_BASE + EM10_CAMERA_CONTROL) =
                    EM10_CAMERA_CTRL_ENABLE | EM10_CAMERA_CTRL_CAPTURE;
                overlay_border(EM10_OSD_ORANGE);
                REG32(EM10_CAMERA_BASE + EM10_CAMERA_DEBUG) = 1u;
                if (wait_for_capture() != 0) {
                    uart_puts("capture FAIL\n");
                    return 2;
                }
                overlay_border(EM10_OSD_PURPLE);
                REG32(EM10_CAMERA_BASE + EM10_CAMERA_DEBUG) = 1u;
                uart_puts("capture OK\n");
            } else if (key == EM10_KEY_PLAYBACK) {
                uart_puts("playback\n");
                REG32(EM10_CAMERA_BASE + EM10_CAMERA_CONTROL) =
                    EM10_CAMERA_CTRL_ENABLE | EM10_CAMERA_CTRL_PREVIEW;
                overlay_border(EM10_OSD_GREEN);
                REG32(EM10_CAMERA_BASE + EM10_CAMERA_DEBUG) = 1u;
                uart_puts("preview ready\n");
            } else if (key == EM10_KEY_OK) {
                exposure += 10u;
                if (exposure > 100u) {
                    exposure = 10u;
                }
                REG32(EM10_CAMERA_BASE + EM10_CAMERA_EXPOSURE) = exposure;
                uart_puts("exposure OK\n");
            } else if (key == EM10_KEY_POWER) {
                uart_puts("power off\n");
                REG32(EM10_CAMERA_BASE + EM10_CAMERA_CONTROL) = EM10_CAMERA_CTRL_STOP;
                break;
            }
        }
    }
    return 0;
}
