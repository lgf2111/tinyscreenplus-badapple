#!/usr/bin/env -S uv run --script
# /// script
# dependencies = ["bleak"]
# ///
"""Stream badapple/frames.h over Bluetooth to a TinyScreen+ running the BLE_STREAM build.

usage: uv run stream.py [--frames badapple/frames.h]
Loops the video until you press Ctrl+C.
"""
import argparse, asyncio, bisect, re, time
from bleak import BleakClient, BleakScanner

RING, FRAME_MAX = 4096, 1024  # must match ble.ino
IN_FLIGHT = 200  # bytes sent but not yet received: 10 packets, under the board's 16-event pool
TO_BOARD = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
FROM_BOARD = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"


def load(path):
    """Split frames.h's bitstream into one byte-aligned chunk per frame."""
    src = open(path).read()
    d = {k: int(v) for k, v in re.findall(r"#define (\w+) (\d+)", src)}
    data = bytes(int(x) for x in re.findall(r"\d+", src.split("{", 1)[1]))
    n, k = d["SRC_W"] * d["SRC_H"], (d["K0"], d["K1"])
    p = 0

    def bit():
        nonlocal p
        v = data[p >> 3] >> (7 - (p & 7)) & 1
        p += 1
        return v

    frames = []
    for _ in range(d["FRAME_COUNT"]):
        start, pos, cur = p, 0, 0
        while pos < n:  # skip this frame's runs, reading exactly as the board does
            z = 0
            while not bit():
                z += 1
            v = 1
            for _ in range(z + k[cur]):
                v = v << 1 | bit()
            pos += v - (1 << k[cur])
            cur ^= 1
        assert pos == n, "frames.h is damaged"
        lo, hi, nbits = start >> 3, (p + 7) >> 3, p - start  # bits start..p, left-aligned in bytes
        v = int.from_bytes(data[lo:hi], "big") >> (hi * 8 - p) & ((1 << nbits) - 1)
        nbytes = (nbits + 7) // 8
        assert nbytes <= FRAME_MAX
        frames.append((v << (nbytes * 8 - nbits)).to_bytes(nbytes, "big"))
    return frames, d["FRAME_US"]


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default="badapple/frames.h")
    frames, frame_us = load(ap.parse_args().frames)
    print(f"{len(frames)} frames, largest {max(map(len, frames))} bytes. Looking for BadApple...")
    dev = await BleakScanner.find_device_by_name("BadApple", timeout=20)
    if not dev:
        raise SystemExit("BadApple not found: is the BLE_STREAM build flashed and the board on?")
    async with BleakClient(dev) as c:
        got, used, sent, moved = 0, 0, 0, asyncio.Event()

        def on_report(_, b):  # board reports bytes it has received and bytes it has played
            nonlocal got, used
            got, used = int.from_bytes(b[:4], "little"), int.from_bytes(b[4:8], "little")
            moved.set()

        await c.start_notify(FROM_BOARD, on_report)
        print("Connected, streaming. Ctrl+C to stop.")
        t0, ends = time.time(), []  # stream offset where each sent frame ends
        while True:
            for i, f in enumerate([None] + frames):  # None: clear the picture before each loop
                pkt = b"\xff\xff" if f is None else len(f).to_bytes(2, "little") + f
                while sent + len(pkt) - used > RING:  # board's buffer is full: wait for it to play
                    moved.clear()
                    await moved.wait()
                for j in range(0, len(pkt), 20):
                    chunk = pkt[j:j + 20]
                    while sent + len(chunk) - got > IN_FLIGHT:
                        moved.clear()
                        await moved.wait()
                    await c.write_gatt_char(TO_BOARD, chunk, response=False)
                    sent += len(chunk)
                if f is not None:
                    ends.append((sent, i))
                if time.time() - t0 >= 5:
                    t0 = time.time()
                    k = bisect.bisect_right(ends, (used, len(frames)))
                    shown = ends[k - 1][1] if k else 0
                    print(f"board showing frame {shown}/{len(frames)}, {sent - used} bytes buffered")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
