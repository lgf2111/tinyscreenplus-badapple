#!/usr/bin/env python3
"""Fix TinyCircuits' STBLE library for streaming: run once after installing it.

1. On SAMD its Disable_SPI_IRQ/Enable_SPI_IRQ are empty, so the BLE interrupt can read the chip while
   the main loop is doing the same, which locks up the board as soon as a computer connects.
   This makes them mask the external interrupt controller, as the library expects.
2. It keeps only 2 received events, and sending anything (like the board's progress report) throws
   away unprocessed events to make room, so incoming video data is lost. This raises it to 16,
   more than the 10 packets stream.py ever has in flight.

usage: python3 patch_stble.py [path/to/Arduino/libraries/STBLE]
"""
import pathlib, sys

lib = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path.home() / "Documents/Arduino/libraries/STBLE")
fixes = {
    "src/arduino_bluenrg_ble.cpp": {
        "  //HAL_NVIC_EnableIRQ(BNRG_SPI_EXTI_IRQn);  \n": "  NVIC_EnableIRQ(EIC_IRQn);  // patched by patch_stble.py\n",
        "  //HAL_NVIC_DisableIRQ(BNRG_SPI_EXTI_IRQn);\n": "  NVIC_DisableIRQ(EIC_IRQn);  // patched by patch_stble.py\n",
    },
    "src/STBlueNRG/hci.c": {
        "#define HCI_READ_PACKET_NUM_MAX 		 (2)\n": "#define HCI_READ_PACKET_NUM_MAX 		 (16)  // patched by patch_stble.py\n",
    },
}
for name, subs in fixes.items():
    f = lib / name
    src = f.read_text()
    for old, new in subs.items():
        if new in src:
            continue
        if src.count(old) != 1:
            sys.exit(f"{f} isn't the version this script knows; stopped here")
        src = src.replace(old, new)
    f.write_text(src)
print(f"patched {lib}")
