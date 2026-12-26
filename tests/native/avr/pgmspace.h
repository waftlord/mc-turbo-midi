#pragma once
// Only for native test builds. The lookup table lives in ordinary host memory.
#ifdef __AVR__
#error Do not add tests/native to AVR firmware include paths
#endif
#define PROGMEM
#define pgm_read_byte(pointer) (*(pointer))
