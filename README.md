# tinyscreenplus-badapple

Bad Apple!! on a TinyCircuits TinyScreen+ (SAMD21, 96x64 SSD1331 OLED). Step one: find the fastest frame rate the board can push.

## Max FPS benchmark (`fps_bench/`)

Full 96x64 frames in 8-bit color (6144 bytes each), sent by DMA, alternating black and white, timed over 3 s:

| SPI clock | FPS |
|-----------|-----|
| 12 MHz (TinyScreen library default, Arduino core maximum) | **241.8** |
| 24 MHz (SERCOM4 BAUD set directly, SAMD21 hardware maximum) | **433.3** |

The SPI bus is the limit: 6144 bytes at 24 MHz takes 2.05 ms, which caps it at 488 fps before command overhead.
The Arduino core caps SPI at 12 MHz (`SPI_MIN_CLOCK_DIVIDER`), so the sketch writes `SERCOM4->SPI.BAUD` itself.
The screen is on `SPI1` (SERCOM4), not `SPI`.

These are frames written into the SSD1331's memory. The panel scans out at its own refresh rate, which is lower than this, so not every frame you write gets displayed.

```bash
arduino-cli lib install TinyScreen
arduino-cli compile -b TinyCircuits:samd:tinyscreen -u -p <port> fps_bench
```

Results print on USB serial and on the screen.
