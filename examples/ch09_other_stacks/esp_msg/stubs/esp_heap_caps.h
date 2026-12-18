/* Stand-in: the ESP-IDF heap with capabilities becomes the C library heap. */
#pragma once
#include <stdint.h>
#include <stdlib.h>
#define MALLOC_CAP_DEFAULT 0
#define MALLOC_CAP_SPIRAM 0
static inline void *heap_caps_calloc(size_t n, size_t s, uint32_t caps) { (void)caps; return calloc(n, s); }
static inline void *heap_caps_malloc(size_t s, uint32_t caps) { (void)caps; return malloc(s); }
