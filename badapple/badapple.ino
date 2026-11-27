// Bad Apple!! player for TinyScreen+. Frame data comes from convert.py (see frames.h).
#include <SPI.h>
#include <TinyScreen.h>
#include "frames.h"

#define OUT_H 64
#define OUT_W (SRC_W * OUT_H / SRC_H)  // keep aspect ratio
#define X0 ((96 - OUT_W) / 2)

TinyScreen display = TinyScreen(TinyScreenPlus);
uint8_t fb[SRC_W * SRC_H];  // current frame, 0/1 per pixel
uint8_t out[96 * 64];       // 8-bit color frame sent by DMA
uint32_t bitPos;

static inline uint8_t readBit() {
  uint8_t v = frameData[bitPos >> 3] >> (7 - (bitPos & 7)) & 1;
  bitPos++;
  return v;
}

static uint32_t readExpGolomb(uint8_t k) {
  uint8_t z = 0;
  while (!readBit()) z++;
  uint32_t n = 1;
  for (uint8_t i = 0; i < z + k; i++) n = n << 1 | readBit();
  return n - (1u << k);
}

// Apply one frame's XOR runs to fb.
static void decodeFrame() {
  uint32_t pos = 0;
  uint8_t cur = 0;
  while (pos < sizeof(fb)) {
    uint32_t run = readExpGolomb(cur ? K1 : K0);
    if (cur) for (uint32_t i = pos; i < pos + run; i++) fb[i] ^= 1;
    pos += run;
    cur ^= 1;
  }
}

static void render() {
  for (int y = 0; y < 64; y++) {
    const uint8_t *row = &fb[(y * SRC_H / OUT_H) * SRC_W];
    uint8_t *o = &out[y * 96 + X0];
    for (int x = 0; x < OUT_W; x++) o[x] = row[x * SRC_W / OUT_W] ? 0xFF : 0x00;
  }
}

void setup() {
  display.begin();
  display.setBitDepth(TSBitDepth8);
  display.setBrightness(15);
  display.initDMA();
}

void loop() {
  bitPos = 0;
  memset(fb, 0, sizeof(fb));
  memset(out, 0, sizeof(out));
  uint32_t next = micros();
  for (uint32_t f = 0; f < FRAME_COUNT; f++) {
    decodeFrame();
    while (!display.getReadyStatusDMA());  // out is still being sent
    display.endTransfer();
    render();
    while ((int32_t)(micros() - next) < 0);
    next += FRAME_US;
    display.goTo(0, 0);
    display.startData();
    display.writeBufferDMA(out, sizeof(out));
  }
  while (!display.getReadyStatusDMA());
  display.endTransfer();
}
