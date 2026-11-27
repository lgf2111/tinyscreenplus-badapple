// Bad Apple!! player for TinyScreen+. Frame data comes from convert.py (see frames.h).
// Two builds: standalone (default) plays frames.h from flash. With BLE_STREAM defined it takes the
// same frames over Bluetooth from stream.py instead (needs the ST BLE TinyShield; see ble.ino).
// #define BLE_STREAM
#include <SPI.h>
#include <Wire.h>
#include <TinyScreen.h>
#include "frames.h"
#ifdef BLE_STREAM
#include <STBLE.h>  // here, not in ble.ino, so it comes before Arduino's generated prototypes
#endif

// Accelerometer TinyShield: BMA253 at 0x18, 1024 counts per g. Measured on this board:
// +x points to the top of the screen, +y to the right, +z into the screen.
#define ACC_ADDR 0x18
#define G 1024

TinyScreen display = TinyScreen(TinyScreenPlus);
uint8_t fb[SRC_W * SRC_H];  // current frame, 0/1 per pixel
uint8_t out[96 * 64];       // 8-bit color frame sent by DMA
#ifdef BLE_STREAM
const uint8_t *bits;  // points at each received frame
extern uint8_t seekState;  // in ble.ino
#else
const uint8_t *bits = frameData;
#include "melody.h"  // from melody.py
#define SPEAKER A0   // passive piezo buzzer between A0 and GND
#endif
uint32_t bitPos, bitEnd = 0xFFFFFFFF;

static inline uint8_t readBit() {
  if (bitPos >= bitEnd) return 1;  // damaged streamed frame: end runs instead of reading past it
  uint8_t v = bits[bitPos >> 3] >> (7 - (bitPos & 7)) & 1;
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
    if (cur) for (uint32_t i = pos; i < pos + run && i < sizeof(fb); i++) fb[i] ^= 1;
    pos += run;
    cur ^= 1;
  }
}

static void accWrite(uint8_t reg, uint8_t v) {
  Wire.beginTransmission(ACC_ADDR);
  Wire.write(reg);
  Wire.write(v);
  Wire.endTransmission();
}

static void accRead(uint8_t reg, uint8_t *buf, uint8_t n) {
  Wire.beginTransmission(ACC_ADDR);
  Wire.write(reg);
  Wire.endTransmission();
  Wire.requestFrom(ACC_ADDR, n);
  for (uint8_t i = 0; i < n; i++) buf[i] = Wire.read();
}

int32_t gx = G, gy, gz;  // low-passed gravity; starts as "upright"

static void readGravity() {
  uint8_t b[6];
  accRead(0x02, b, 6);
  int32_t ax = (int16_t)(b[1] << 8 | b[0]) >> 4;
  int32_t ay = (int16_t)(b[3] << 8 | b[2]) >> 4;
  int32_t az = (int16_t)(b[5] << 8 | b[4]) >> 4;
  gx += (ax - gx) / 4;  // ~0.25 s smoothing at 15 fps
  gy += (ay - gy) / 4;
  gz += (az - gz) / 4;
}

// Draw fb rotated so its top always points away from the ground, zoomed just enough at each angle
// that it covers the whole screen (upright: full width, 4 rows cut top and bottom).
static void render() {
  static int32_t cs = (SRC_W << 16) / 96, ss;  // cos/sin of the tilt times source px per screen px, 16.16
  int32_t m2 = gx * gx + gy * gy;
  if (m2 > (G / 2) * (G / 2)) {  // nearly flat: keep the last angle
    float m = sqrtf(m2), c = fabsf(gx) / m, s = fabsf(gy) / m;
    // The screen's half-size, turned into the picture, must fit inside the picture's half-size.
    float p = fminf(SRC_W / 2.0f / (48 * c + 32 * s), SRC_H / 2.0f / (48 * s + 32 * c));
    cs = gx / m * p * 65536;
    ss = gy / m * p * 65536;
  }
  for (int oy = 0; oy < 64; oy++) {
    int32_t u = (-95 * cs + (2 * oy - 63) * ss) / 2 + (SRC_W << 15);  // pixel centres
    int32_t v = ((2 * oy - 63) * cs + 95 * ss) / 2 + (SRC_H << 15);
    uint8_t *o = &out[oy * 96];
    for (int ox = 0; ox < 96; ox++, u += cs, v -= ss) {
      uint32_t sx = u >> 16, sy = v >> 16;  // negative wraps to huge: out of range
      o[ox] = (sx < SRC_W && sy < SRC_H && fb[sy * SRC_W + sx]) ? 0xFF : 0x00;
    }
  }
}

static void fillRect(int x, int y, int w, int h, uint8_t c) {
  for (int j = y; j < y + h; j++) memset(&out[j * 96 + x], c, w);
}

// Paused: pause bars and battery level in the top corners (battery: 3.3 V empty, 4.2 V full).
uint8_t batteryFill;  // last battery bar drawn, 0..14 (reported to stream.py)
static void drawPauseOverlay() {
  const uint8_t gray = 0x92, green = 0x1C, red = 0xE0;
  fillRect(2, 2, 3, 10, gray);
  fillRect(7, 2, 3, 10, gray);
  int mv = analogRead(A4) * 3300L * 2 / 4095;  // A4 reads the battery through a 1/2 divider
  int fill = constrain((mv - 3300) * 14 / 900, 0, 14);
  batteryFill = fill;
  fillRect(76, 3, 16, 8, gray);
  fillRect(92, 5, 2, 4, gray);
  fillRect(77, 4, 14, 6, 0x00);
  fillRect(77, 4, fill, 6, fill > 3 ? green : red);
}

static void sendFrame(bool overlay) {
  while (!display.getReadyStatusDMA());  // out is still being sent
  display.endTransfer();
  render();
  if (overlay) drawPauseOverlay();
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
  Wire.begin();
  accWrite(0x21, 0x07);  // latch interrupt status until we clear it
  accWrite(0x16, 0x10);  // enable double-tap detection
  analogReadResolution(12);
  rewindVideo();
#ifdef BLE_STREAM
  bleSetup();
#endif
}

bool paused, asleep;  // outside loop() so bleReport can send them
#ifndef BLE_STREAM
// Beep melody note i (two per frame, so quick notes fit); silent while paused or asleep.
static void sound(uint32_t i) {
  static uint8_t playing;
  uint8_t n = paused || asleep ? 0 : melody[i % (2 * FRAME_COUNT)];
  if (n == playing) return;
  playing = n;
  // MIDI note to Hz: octave 8 (C8..B8) halved per octave down; powf would not fit in flash
  static const uint16_t top[12] = {4186, 4435, 4699, 4978, 5274, 5588, 5920, 6272, 6645, 7040, 7459, 7902};
  if (n) tone(SPEAKER, top[n % 12] >> (8 - (n / 12 - 1)));
  else noTone(SPEAKER);
}
#endif

// Lower right: play/pause. Upper right / upper left: skip 5 s forward / back. Lower left: restart.
// Double-tap the case: play/pause. Face down: screen off and paused until turned back up.
void loop() {
#ifdef BLE_STREAM
  bleLoop();
#endif
  static uint8_t lastButtons, faceDownTicks;
  static uint32_t next = micros(), lastPoll, lastPressMs = -10000, tapMs;
  uint8_t pressed = 0;
  if (millis() - lastPoll >= 20) {  // sampling every 20 ms debounces the switches
    lastPoll = millis();
    uint8_t buttons = display.getButtons();
    pressed = buttons & ~lastButtons;
    lastButtons = buttons;
    if (buttons) lastPressMs = millis();
    uint8_t st;
    accRead(0x09, &st, 1);
    if (st & 0x10) {  // double tap
      accWrite(0x21, 0x87);  // clear the latch
      if (!tapMs) tapMs = millis() | 1;
    }
  }
  // Pressing buttons also shakes the board, so drop a double tap that comes within 0.7 s of a press.
  if (tapMs && millis() - tapMs > 150) {
    if ((int32_t)(tapMs - lastPressMs) > 700 && !asleep) paused = !paused;
    tapMs = 0;
  }

#ifdef BLE_STREAM
  pressed |= bleCommand();  // buttons pressed in stream.py's window
#endif
  if (!asleep) {
    int32_t shown = decoded - 1;
    if (pressed & TSButtonLowerRight) paused = !paused;
#ifdef BLE_STREAM  // the board holds only the next few seconds, so stream.py does the seeking
    if (pressed & TSButtonUpperRight) bleSeek(1);
    if (pressed & TSButtonUpperLeft) bleSeek(2);
    if (pressed & TSButtonLowerLeft) bleSeek(3);
#else
    if (pressed & (TSButtonUpperRight | TSButtonUpperLeft | TSButtonLowerLeft)) {
      if (pressed & TSButtonUpperRight) seekTo(shown + SEEK_FRAMES);
      if (pressed & TSButtonUpperLeft) seekTo(shown - SEEK_FRAMES);
      if (pressed & TSButtonLowerLeft) seekTo(0);
      sendFrame(paused);
    }
#endif
    if (pressed & TSButtonLowerRight) sendFrame(paused);  // show or clear the overlay now
  }

  if ((int32_t)(micros() - next) < 0) {
#ifndef BLE_STREAM
    // second half of the frame on screen, decoded - 1
    if ((int32_t)(micros() - next) >= -(int32_t)FRAME_US / 2) sound(2 * decoded + 2 * FRAME_COUNT - 1);
#endif
    return;
  }
  next += FRAME_US;
  if ((int32_t)(micros() - next) > 0) next = micros();  // after a seek or sleep, don't rush to catch up
  readGravity();

  // Face down: +z (into the screen) points up, so the sensor reads about +1 g on z.
  bool down = gz > G * 8 / 10;
  faceDownTicks = down ? min(faceDownTicks + 1, 255) : 0;
  if (!asleep && faceDownTicks > 15) {  // about 1 s
    asleep = true;
    while (!display.getReadyStatusDMA());
    display.endTransfer();
    display.off();
  } else if (asleep && gz < G / 2) {
    asleep = false;
    display.on();
  }
#ifndef BLE_STREAM
  sound(2 * decoded);  // first half of the frame about to be shown
#endif
  if (asleep) return;

#ifdef BLE_STREAM
  if (!bleShowWaiting()) return;
  if (!paused || seekState) streamStep();  // a seek shows its frame even when paused
#else
  if (!paused) {
    if (decoded == FRAME_COUNT) rewindVideo();  // loop
    step();
  }
#endif
  sendFrame(paused);  // also redraws a paused frame so it stays level as the board turns
}
