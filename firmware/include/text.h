#ifndef EM10_TEXT_H
#define EM10_TEXT_H

#include <stddef.h>
#include <stdint.h>

#include "camera.h"

#define TEXT_GLYPH_WIDTH 5u
#define TEXT_GLYPH_HEIGHT 7u
#define TEXT_ADVANCE 6u
#define TEXT_LINE_ADVANCE 9u

/* The renderer writes one byte per pixel and never changes the palette. */
typedef struct {
    uint8_t *pixels;
    uint32_t width;
    uint32_t height;
    uint32_t stride;
    uint8_t foreground;
    uint8_t background;
} text_surface;

uint32_t text_width(const char *text, uint32_t scale);
uint32_t text_height(const char *text, uint32_t scale);
int text_draw_glyph(text_surface *surface, uint32_t x, uint32_t y,
                    uint8_t character, uint32_t scale);
uint32_t text_draw_string(text_surface *surface, uint32_t x, uint32_t y,
                          const char *text, uint32_t scale);

#endif
