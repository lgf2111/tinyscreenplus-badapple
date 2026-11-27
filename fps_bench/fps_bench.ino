// Max-FPS benchmark for TinyScreen+: full 96x64 frames, 8-bit color, DMA, at several SPI clocks.
#include <SPI.h>
#include <TinyScreen.h>

TinyScreen display = TinyScreen(TinyScreenPlus);
uint8_t frame[2][96 * 64];

// The core clamps SPI to 12 MHz, so set SERCOM4 BAUD directly: f = 48 MHz / div.
void setSpiDiv(uint8_t div) {
  SERCOM4->SPI.CTRLA.bit.ENABLE = 0;
  while (SERCOM4->SPI.SYNCBUSY.bit.ENABLE);
  SERCOM4->SPI.BAUD.reg = div / 2 - 1;
  SERCOM4->SPI.CTRLA.bit.ENABLE = 1;
  while (SERCOM4->SPI.SYNCBUSY.bit.ENABLE);
}

float bench(uint8_t div) {
  setSpiDiv(div);
  uint32_t n = 0, t0 = millis();
  while (millis() - t0 < 3000) {
    display.goTo(0, 0);
    display.startData();
    display.writeBufferDMA(frame[n & 1], sizeof(frame[0]));
    uint32_t w = micros();
    while (!display.getReadyStatusDMA()) if (micros() - w > 100000) { SerialUSB.println("DMA timeout"); return 0; }
    display.endTransfer();
    n++;
  }
  return n * 1000.0f / (millis() - t0);
}

void setup() {
  SerialUSB.begin(115200);
  delay(4000);  // give the host time to open the USB serial port
  display.begin();
  display.setBitDepth(TSBitDepth8);
  display.setBrightness(15);
  display.initDMA();
  memset(frame[0], 0x00, sizeof(frame[0]));  // black
  memset(frame[1], 0xFF, sizeof(frame[1]));  // white
}

void loop() {
  const uint8_t divs[] = {4, 2};
  float fps[2];
  for (int i = 0; i < 2; i++) fps[i] = bench(divs[i]);
  setSpiDiv(4);
  display.clearScreen();
  display.setFont(liberationSans_10ptFontInfo);
  display.fontColor(TS_8b_Green, TS_8b_Black);
  for (int i = 0; i < 2; i++) {
    SerialUSB.print("SPI "); SerialUSB.print(48 / divs[i]); SerialUSB.print(" MHz: ");
    SerialUSB.print(fps[i], 1); SerialUSB.println(" fps");
    display.setCursor(0, i * 16);
    display.print(48 / divs[i]); display.print("MHz "); display.print(fps[i], 0); display.print("fps");
  }
  delay(5000);
}
