#ifdef BLE_STREAM
// Streaming over the ST BLE TinyShield (BlueNRG-MS, TinyCircuits STBLE library).
// stream.py writes to the Nordic UART service: per frame a 2-byte little-endian length, then that
// frame's bits exactly as in frames.h. Length 0xFFFF clears the picture (sent when the video loops).
// The board notifies how many bytes it has received and used, seek button presses, and its tilt,
// pause and sleep state so stream.py can mirror the screen (see bleReport). A third characteristic,
// 6E400004, takes one byte of TinyScreen button bits from stream.py's window, acted on as if pressed.
// To seek, stream.py sends length 0xFFFE, then the target frame drawn from a blank picture; the board
// drops everything it gets between the press and that marker.
#define RING 4096  // must match stream.py
uint8_t ring[RING];
uint32_t rxBytes, usedBytes;  // counted from the start of the connection
uint8_t frameBuf[1024];       // must match stream.py
bool bleConnected, bleAdvertise = true;
uint16_t uartServ, uartRx, uartTx, uartCmd;  // uartRx: computer to board, uartTx: board to computer
volatile uint8_t bleButtons;  // from uartCmd, not yet handled

void bleUuid(uint8_t *u, uint8_t id) {  // 6E40xxxx-B5A3-F393-E0A9-E50E24DCCA9E, little-endian
  const uint8_t base[16] = {0x9E, 0xCA, 0xDC, 0x24, 0x0E, 0xE5, 0xA9, 0xE0, 0x93, 0xF3, 0xA3, 0xB5, 0x00, 0x00, 0x40, 0x6E};
  memcpy(u, base, 16);
  u[12] = id;
}

void bleSetup() {
  HCI_Init();
  BNRG_SPI_Init();
  BlueNRG_RST();
  uint8_t addr[] = {0x12, 0x34, 0x00, 0xE1, 0x80, 0x02};
  aci_hal_write_config_data(CONFIG_DATA_PUBADDR_OFFSET, CONFIG_DATA_PUBADDR_LEN, addr);
  aci_gatt_init();
  uint16_t gapServ, nameChar, appearanceChar;
  aci_gap_init_IDB05A1(GAP_PERIPHERAL_ROLE_IDB05A1, 0, 0x07, &gapServ, &nameChar, &appearanceChar);
  aci_gatt_update_char_value(gapServ, nameChar, 0, 8, (uint8_t *)"BadApple");
  uint8_t u[16];
  bleUuid(u, 1);
  aci_gatt_add_serv(UUID_TYPE_128, u, PRIMARY_SERVICE, 9, &uartServ);
  bleUuid(u, 2);
  aci_gatt_add_char(uartServ, UUID_TYPE_128, u, 20, CHAR_PROP_WRITE_WITHOUT_RESP, ATTR_PERMISSION_NONE,
                    GATT_NOTIFY_ATTRIBUTE_WRITE, 16, 1, &uartRx);
  bleUuid(u, 3);
  aci_gatt_add_char(uartServ, UUID_TYPE_128, u, 20, CHAR_PROP_NOTIFY, ATTR_PERMISSION_NONE, 0, 16, 1, &uartTx);
  bleUuid(u, 4);
  aci_gatt_add_char(uartServ, UUID_TYPE_128, u, 1, CHAR_PROP_WRITE_WITHOUT_RESP, ATTR_PERMISSION_NONE,
                    GATT_NOTIFY_ATTRIBUTE_WRITE, 16, 0, &uartCmd);
  aci_hal_set_tx_power_level(1, 3);  // +4 dBm
}

// Tell stream.py how many bytes arrived and how many were played. It keeps only a few packets in
// flight past the received count, so they always fit in the library's event pool (patch_stble.py).
uint32_t ackedRx;
uint8_t seekSeq, seekKind;  // seekSeq counts presses; seekKind: 1 forward 5 s, 2 back 5 s, 3 restart
uint8_t seekState;          // 1: dropping data until the 0xFFFE marker, 2: marker seen, drawing the frame
uint32_t reportMs;
// 16 bytes: uint32 received, uint32 used, uint8 seek count, uint8 seek kind, int16 gx, int16 gy
// (low-passed gravity), uint8 flags (1: paused, 2: asleep), uint8 battery bar 0..14.
void bleReport() {
  HCI_Process();  // sending a command discards queued events to make room, so take our data first
  uint8_t r[16];
  int16_t g[2] = {(int16_t)gx, (int16_t)gy};
  memcpy(r, &rxBytes, 4);
  memcpy(r + 4, &usedBytes, 4);
  r[8] = seekSeq;
  r[9] = seekKind;
  memcpy(r + 10, g, 4);
  r[14] = paused | asleep << 1;
  r[15] = batteryFill;
  ackedRx = rxBytes;
  reportMs = millis();
  aci_gatt_update_char_value(uartServ, uartTx, 0, sizeof(r), r);
}

void bleSeek(uint8_t kind) {
  if (!bleConnected) return;
  seekKind = kind;
  seekSeq++;
  seekState = 1;
  bleReport();
}

void bleLoop() {
  HCI_Process();
  // let stream.py send more; while paused or asleep, keep its mirror up to date
  if (bleConnected && (rxBytes - ackedRx >= 100 || millis() - reportMs >= 100)) bleReport();
  if (bleAdvertise) {
    bleAdvertise = false;
    const char name[] = {AD_TYPE_COMPLETE_LOCAL_NAME, 'B', 'a', 'd', 'A', 'p', 'p', 'l', 'e'};
    hci_le_set_scan_resp_data(0, NULL);
    aci_gap_set_discoverable(ADV_IND, 50 * 1000 / 625, 100 * 1000 / 625, STATIC_RANDOM_ADDR, NO_WHITE_LIST_USE,
                             sizeof(name), name, 0, NULL, 0, 0);
  }
}

uint8_t bleCommand() {  // buttons pressed in stream.py's window since the last call
  uint8_t b = bleButtons;
  bleButtons = 0;
  return b;
}

// Until a computer connects, show a message instead of video. Returns true once connected.
bool bleShowWaiting() {
  static bool shown;
  if (bleConnected) {
    shown = false;
    return true;
  }
  if (!shown) {
    shown = true;
    while (!display.getReadyStatusDMA());
    display.endTransfer();
    display.clearScreen();
    display.setFont(liberationSans_8ptFontInfo);
    display.fontColor(TS_8b_White, TS_8b_Black);
    display.setCursor(8, 18);
    display.print("Waiting for");
    display.setCursor(8, 32);
    display.print("stream.py ...");
  }
  return false;
}

uint8_t ringAt(uint32_t i) { return ring[i % RING]; }

// Apply the next received frame to fb, if it has fully arrived.
void streamStep() {
  for (;;) {
    if (rxBytes - usedBytes < 2) return;
    uint16_t len = ringAt(usedBytes) | ringAt(usedBytes + 1) << 8;
    if (len == 0xFFFE) {  // seek marker: the next frame is drawn from a blank picture
      usedBytes += 2;
      if (seekState == 1) seekState = 2;
      rewindVideo();
      continue;
    }
    if (seekState == 1) {  // sent before the seek: skip without drawing
      uint32_t n = len == 0xFFFF ? 2 : 2u + len;
      if (len != 0xFFFF && len > sizeof(frameBuf)) n = rxBytes - usedBytes;
      if (rxBytes - usedBytes < n) return;
      usedBytes += n;
      bleReport();  // frees ring space at once, so stream.py can send the marker
      continue;
    }
    if (len == 0xFFFF) {
      usedBytes += 2;
      rewindVideo();
      continue;
    }
    if (len > sizeof(frameBuf)) {  // not from stream.py: drop what we have
      usedBytes = rxBytes;
      return;
    }
    if (rxBytes - usedBytes < 2u + len) return;
    for (uint16_t i = 0; i < len; i++) frameBuf[i] = ringAt(usedBytes + 2 + i);
    usedBytes += 2 + len;
    bits = frameBuf;
    bitPos = 0;
    bitEnd = len * 8;
    decodeFrame();
    decoded++;
    if (seekState == 2) seekState = 0;
    bleReport();
    return;
  }
}

void HCI_Event_CB(void *pckt) {
  hci_uart_pckt *hci = (hci_uart_pckt *)pckt;
  hci_event_pckt *ev = (hci_event_pckt *)hci->data;
  if (hci->type != HCI_EVENT_PKT) return;
  if (ev->evt == EVT_DISCONN_COMPLETE) {
    bleConnected = false;
    bleAdvertise = true;
  } else if (ev->evt == EVT_LE_META_EVENT) {
    evt_le_meta_event *meta = (evt_le_meta_event *)ev->data;
    if (meta->subevent == EVT_LE_CONN_COMPLETE) {
      bleConnected = true;
      rxBytes = usedBytes = ackedRx = 0;
      seekSeq = seekState = 0;
      rewindVideo();
    }
  } else if (ev->evt == EVT_VENDOR) {
    evt_blue_aci *blue = (evt_blue_aci *)ev->data;
    if (blue->ecode == EVT_BLUE_GATT_ATTRIBUTE_MODIFIED) {
      evt_gatt_attr_modified_IDB05A1 *m = (evt_gatt_attr_modified_IDB05A1 *)blue->data;
      if (m->attr_handle == uartCmd + 1 && m->data_length) bleButtons |= m->att_data[0];
      if (m->attr_handle != uartRx + 1) return;
      for (uint8_t i = 0; i < m->data_length; i++)
        if (rxBytes - usedBytes < RING) ring[rxBytes++ % RING] = m->att_data[i];
    }
  }
}
#endif
