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

static void sendFrame() {
  while (!display.getReadyStatusDMA());  // out is still being sent
  display.endTransfer();
  render();
  display.goTo(0, 0);
  display.startData();
  display.writeBufferDMA(out, sizeof(out));
}

#define SEEK_FRAMES (5 * 1000000 / FRAME_US)  // 5 seconds
uint32_t decoded;  // frames applied to fb; fb shows frame decoded-1

static void rewindVideo() {
  bitPos = 0;
  decoded = 0;
  memset(fb, 0, sizeof(fb));
}

// Frames are deltas, so seeking back restarts from a snapshot of fb saved every 10 s during playback.
#define CK_EVERY 150
#define CK_COUNT (FRAME_COUNT / CK_EVERY + 1)
uint8_t ckFb[CK_COUNT][(sizeof(fb) + 7) / 8];  // 1 bit per pixel
uint32_t ckBit[CK_COUNT];                     // 0 = not saved yet

static void step() {
  decodeFrame();
  decoded++;
  uint32_t c = decoded / CK_EVERY;
  if (decoded % CK_EVERY == 0 && c < CK_COUNT && !ckBit[c]) {
    memset(ckFb[c], 0, sizeof(ckFb[c]));
    for (uint32_t i = 0; i < sizeof(fb); i++) ckFb[c][i >> 3] |= fb[i] << (i & 7);
    ckBit[c] = bitPos;
  }
}

static void seekTo(int32_t target) {
  target = constrain(target, 0, FRAME_COUNT - 1);
  if (target < (int32_t)decoded - 1) {
    uint32_t c = target / CK_EVERY;
    while (c && !ckBit[c]) c--;
    if (c) {
      for (uint32_t i = 0; i < sizeof(fb); i++) fb[i] = ckFb[c][i >> 3] >> (i & 7) & 1;
      bitPos = ckBit[c];
      decoded = c * CK_EVERY;
    } else {
      rewindVideo();
    }
  }
  while ((int32_t)decoded <= target) step();
}

void setup() {
  display.begin();
  display.setBitDepth(TSBitDepth8);
  display.setBrightness(15);
  display.initDMA();
  memset(out, 0, sizeof(out));
  rewindVideo();
}

// Lower right: play/pause. Upper right / upper left: skip 5 s forward / back. Lower left: restart.
void loop() {
  static bool paused;
  static uint8_t lastButtons;
  static uint32_t next = micros();
  static uint32_t lastPoll;
  uint8_t pressed = 0;
  if (millis() - lastPoll >= 20) {  // sampling every 20 ms debounces the switches
    lastPoll = millis();
    uint8_t buttons = display.getButtons();
    pressed = buttons & ~lastButtons;
    lastButtons = buttons;
  }

  int32_t shown = decoded - 1;
  if (pressed & TSButtonLowerRight) paused = !paused;
  if (pressed & (TSButtonUpperRight | TSButtonUpperLeft | TSButtonLowerLeft)) {
    if (pressed & TSButtonUpperRight) seekTo(shown + SEEK_FRAMES);
    if (pressed & TSButtonUpperLeft) seekTo(shown - SEEK_FRAMES);
    if (pressed & TSButtonLowerLeft) seekTo(0);
    sendFrame();
    next = micros() + FRAME_US;
  }
  if (paused) {
    next = micros() + FRAME_US;  // resume without rushing to catch up
    return;
  }
  if ((int32_t)(micros() - next) < 0) return;
  next += FRAME_US;
  if (decoded == FRAME_COUNT) rewindVideo();  // loop
  step();
  sendFrame();
}
