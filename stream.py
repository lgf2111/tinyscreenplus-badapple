#!/usr/bin/env -S uv run --script
# /// script
# dependencies = ["bleak", "numpy", "sounddevice"]
# ///
"""Stream badapple/frames.h over Bluetooth to a TinyScreen+ running the BLE_STREAM build.

usage: uv run stream.py [--frames badapple/frames.h] [--audio VIDEO]
Loops the video until you press Ctrl+C. With --audio (the video convert.py was given; needs ffmpeg),
the computer plays its soundtrack in step with the frame the board is showing, pausing with it.
"""
import argparse, asyncio, bisect, re, subprocess, time
import numpy as np, sounddevice as sd
from bleak import BleakClient, BleakScanner

SR = 48000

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


def play_audio(path, board_time):
    """Play path's soundtrack, following board_time(): seconds into the video the board is at, or None."""
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-vn", "-f", "f32le", "-ac", "2",
                          "-ar", str(SR), "-"], check=True, stdout=subprocess.PIPE).stdout
    pcm = np.frombuffer(raw, np.float32).reshape(-1, 2)
    pos = 0  # next sample to play

    def fill(out, n, *_):
        nonlocal pos
        b = board_time()
        if b is None:
            return out.fill(0)
        err = pos / SR - (b + stream.latency)  # compare with where the board will be when this is heard
        if err > 1 or err < -0.07:  # board looped, or audio fell behind: jump to the board
            pos, err = max(0, int((b + stream.latency) * SR)), 0
        if err > 0.07:  # board paused or waiting for data: hold until it catches up
            return out.fill(0)
        chunk = pcm[pos:pos + n]
        out[:len(chunk)], out[len(chunk):] = chunk, 0
        pos += n

    stream = sd.OutputStream(SR, channels=2, dtype="float32", latency="low", callback=fill)
    stream.start()
    return stream


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default="badapple/frames.h")
    ap.add_argument("--audio", help="video to take the soundtrack from")
    args = ap.parse_args()
    frames, frame_us = load(args.frames)
    print(f"{len(frames)} frames, largest {max(map(len, frames))} bytes. Looking for BadApple...")
    dev = await BleakScanner.find_device_by_name("BadApple", timeout=20)
    if not dev:
        raise SystemExit("BadApple not found: is the BLE_STREAM build flashed and the board on?")
    async with BleakClient(dev) as c:
        got, used, sent, moved = 0, 0, 0, asyncio.Event()
        ends = []  # (stream offset where each sent frame ends, its number counting from 1)
        shown = (0, 0.0)  # frame the board shows (0: none yet), and when it got there

        def on_report(_, b):  # board reports bytes it has received and bytes it has played
            nonlocal got, used, shown
            got, used = int.from_bytes(b[:4], "little"), int.from_bytes(b[4:8], "little")
            k = bisect.bisect_right(ends, (used, len(frames)))
            if k and ends[k - 1][1] != shown[0]:
                shown = (ends[k - 1][1], time.monotonic())
            moved.set()

        def board_time():  # the board holds each frame for one frame time, then waits for the next
            f, t = shown
            return None if not f else (f - 1) * frame_us / 1e6 + min(time.monotonic() - t, frame_us / 1e6)

        audio = args.audio and play_audio(args.audio, board_time)
        await c.start_notify(FROM_BOARD, on_report)
        print("Connected, streaming. Ctrl+C to stop.")
        t0 = time.time()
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
                    print(f"board showing frame {shown[0]}/{len(frames)}, {sent - used} bytes buffered")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
