#!/usr/bin/env -S uv run --script
# /// script
# dependencies = ["bleak", "numpy", "pygame-ce", "sounddevice"]
# ///
"""Stream badapple/frames.h over Bluetooth to a TinyScreen+ running the BLE_STREAM build.

usage: uv run stream.py [--frames badapple/frames.h] [--audio VIDEO]
Loops the video until you press Ctrl+C or close the window, which mirrors the board's screen and takes
the board's controls as keys (space play/pause, arrows skip 5 s, R restart), and reconnects if the board
drops out. With --audio (the video convert.py was given; needs ffmpeg),
the computer plays its soundtrack in step with the frame the board is showing, pausing with it.
"""
import argparse, asyncio, bisect, multiprocessing, re, subprocess, time
import numpy as np, sounddevice as sd
from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

SR = 48000

RING, FRAME_MAX = 4096, 1024  # must match ble.ino
IN_FLIGHT = 200  # bytes sent but not yet received: 10 packets, under the board's 16-event pool
TO_BOARD = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
FROM_BOARD = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
BUTTONS = "6e400004-b5a3-f393-e0a9-e50e24dcca9e"  # one byte of TinyScreen button bits
KEYS = {"space": 1 << 3, "right": 1 << 2, "left": 1 << 1, "r": 1 << 0}  # play/pause, +5 s, -5 s, restart


def keyframe(pic, k):
    """Encode pic as runs from a blank picture, in the format the board decodes."""
    edges = np.flatnonzero(np.diff(pic, prepend=0, append=1 - pic[-1]))  # where each run ends
    runs = np.diff(edges, prepend=0)  # alternating blank, set, blank... starting with blank
    bits = []
    for j, r in enumerate(runs):
        v = int(r) + (1 << k[j & 1])
        bits.append("0" * (v.bit_length() - 1 - k[j & 1]) + format(v, "b"))
    b = "".join(bits)
    b += "0" * (-len(b) % 8)
    return int(b, 2).to_bytes(len(b) // 8, "big")


def load(path):
    """Split frames.h's bitstream into one byte-aligned chunk per frame. Also returns each frame's
    picture, and as a keyframe (drawn from a blank picture) for seeking."""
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

    frames, keys, pics, pic = [], [], [], np.zeros(n, np.uint8)
    for _ in range(d["FRAME_COUNT"]):
        start, pos, cur = p, 0, 0
        while pos < n:  # skip this frame's runs, reading exactly as the board does
            z = 0
            while not bit():
                z += 1
            v = 1
            for _ in range(z + k[cur]):
                v = v << 1 | bit()
            if cur:
                pic[pos:pos + v - (1 << k[cur])] ^= 1
            pos += v - (1 << k[cur])
            cur ^= 1
        assert pos == n, "frames.h is damaged"
        lo, hi, nbits = start >> 3, (p + 7) >> 3, p - start  # bits start..p, left-aligned in bytes
        v = int.from_bytes(data[lo:hi], "big") >> (hi * 8 - p) & ((1 << nbits) - 1)
        nbytes = (nbits + 7) // 8
        assert nbytes <= FRAME_MAX
        frames.append((v << (nbytes * 8 - nbits)).to_bytes(nbytes, "big"))
        keys.append(keyframe(pic, k))
        assert len(keys[-1]) <= FRAME_MAX
        pics.append(pic.reshape(d["SRC_H"], d["SRC_W"]).copy())
    return frames, keys, pics, d["FRAME_US"]


def bgr233(c):  # the display's 8-bit colour: bbbgggrr
    return (c & 3) * 255 // 3, (c >> 2 & 7) * 255 // 7, (c >> 5) * 255 // 7


SCALE, BODY, SCREEN_AT = 4, (480, 340), (48, 32)  # drawn model: screen pixel size, case size, screen offset
BUTTONS_AT = {1 << 1: (0, 0.3), 1 << 2: (1, 0.3), 1 << 0: (0, 0.7), 1 << 3: (1, 0.7)}  # bit: (side, height)


def draw_board(pygame, screen, lit):
    """The board seen from the front, upright, with screen (96x64 surface) in it and lit buttons brighter."""
    bw, bh = BODY
    surf = pygame.Surface((bw + 16, bh), pygame.SRCALPHA)
    for bit, (side, y) in BUTTONS_AT.items():  # buttons stick out of the left and right edges
        r = pygame.Rect(0 if side == 0 else bw + 4, int(bh * y) - 22, 12, 44)
        pygame.draw.rect(surf, (235, 235, 240) if bit in lit else (120, 120, 128), r, border_radius=4)
    pygame.draw.rect(surf, (40, 40, 46), (8, 0, bw, bh), border_radius=28)  # case
    sx, sy = SCREEN_AT
    pygame.draw.rect(surf, (8, 8, 10), (8 + sx - 10, sy - 10, 96 * SCALE + 20, 64 * SCALE + 20), border_radius=8)
    surf.blit(pygame.transform.scale(screen, (96 * SCALE, 64 * SCALE)), (8 + sx, sy))
    font = pygame.font.SysFont(None, 22)
    label = font.render("TinyScreen+", True, (150, 150, 160))
    surf.blit(label, (8 + (bw - label.get_width()) // 2, sy + 64 * SCALE + 18))
    return surf


def mirror(conn):
    """Draw the board in a window, tilted as the board is, with its screen drawn as badapple.ino's
    render() and pause overlay do.
    Runs in its own process: on macOS, pygame in the same process stops Bluetooth from working."""
    import pygame
    pygame.init()
    side = int(np.hypot(BODY[0] + 16, BODY[1])) + 20  # room for the board at any angle
    win = pygame.display.set_mode((side, side))
    pygame.display.set_caption("TinyScreen+  (space play/pause, \u2190 \u2192 5 s, R restart)")
    oy, ox = np.mgrid[0:64, 0:96]
    cs, ss, angle, lit = None, 0, 0.0, {}  # lit: button bit -> when a key pressed it
    while True:
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return
            if e.type == pygame.KEYDOWN and pygame.key.name(e.key) in KEYS:
                conn.send(KEYS[pygame.key.name(e.key)])
                lit[KEYS[pygame.key.name(e.key)]] = time.monotonic()
        if not conn.poll(1 / 30):
            continue
        while conn.poll():  # only the latest state matters
            pic, gx, gy, flags, battery = conn.recv()
        h, w = pic.shape
        if cs is None:
            cs = (w << 16) // 96  # upright until the board says otherwise; 16.16 fixed point as on the board
        if gx * gx + gy * gy > 512 * 512:  # nearly flat: keep the last angle
            m = np.hypot(gx, gy)
            c, s_ = abs(gx) / m, abs(gy) / m
            p = min(w / 2 / (48 * c + 32 * s_), h / 2 / (48 * s_ + 32 * c))
            cs, ss = int(gx / m * p * 65536), int(gy / m * p * 65536)
            angle = np.degrees(np.arctan2(gy, gx))  # board's top is this far anticlockwise from up
        u = np.trunc((-95 * cs + (2 * oy - 63) * ss) / 2).astype(np.int64) + (w << 15) + ox * cs  # C rounds to 0
        v = np.trunc(((2 * oy - 63) * cs + 95 * ss) / 2).astype(np.int64) + (h << 15) - ox * ss
        sx, sy = u >> 16, v >> 16
        ok = (u >= 0) & (v >= 0) & (sx < w) & (sy < h)
        img = np.zeros((64, 96, 3), np.uint8)
        img[ok & (pic[sy.clip(0, h - 1), sx.clip(0, w - 1)] == 1)] = 255
        if flags & 2:  # asleep: screen off
            img[:] = 0
        elif flags & 1:  # paused: pause bars and battery
            for x, y, rw, rh, col in [(2, 2, 3, 10, 0x92), (7, 2, 3, 10, 0x92), (76, 3, 16, 8, 0x92),
                                      (92, 5, 2, 4, 0x92), (77, 4, 14, 6, 0x00),
                                      (77, 4, battery, 6, 0x1C if battery > 3 else 0xE0)]:
                img[y:y + rh, x:x + rw] = bgr233(col)
        now = time.monotonic()
        board = draw_board(pygame, pygame.surfarray.make_surface(img.swapaxes(0, 1)),
                           {b for b, t in lit.items() if now - t < 0.15})
        board = pygame.transform.rotozoom(board, angle, 1)
        win.fill((214, 216, 222))
        win.blit(board, board.get_rect(center=(side // 2, side // 2)))
        pygame.display.flip()


async def feed_mirror(state, press, quit):
    """Start the mirror window, send it state() 30 times a second and pass its key presses to
    press(); quit() once it is closed."""
    conn, child = multiprocessing.Pipe()
    proc = multiprocessing.Process(target=mirror, args=(child,), daemon=True)
    proc.start()
    while proc.is_alive():
        conn.send(state())
        while conn.poll():
            press(conn.recv())
        await asyncio.sleep(1 / 30)
    quit()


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
    frames, keys, pics, frame_us = load(args.frames)
    seek_frames = 5_000_000 // frame_us
    print(f"{len(frames)} frames, largest {max(map(len, frames))} bytes.")
    moved = asyncio.Event()
    client, lost = None, False
    shown = (0, 0.0)  # frame the board shows (0: none yet), and when it got there
    tilt = (1024, 0, 0, 0)  # board's gx, gy, flags (1 paused, 2 asleep), battery bar

    def on_report(_, b):  # board reports bytes it has received and played, seek presses, tilt
        nonlocal got, used, shown, seq, seek, tilt
        got, used = int.from_bytes(b[:4], "little"), int.from_bytes(b[4:8], "little")
        tilt = (int.from_bytes(b[10:12], "little", signed=True), int.from_bytes(b[12:14], "little", signed=True),
                b[14], b[15])
        if b[8] != seq:
            seq, seek = b[8], b[9]
        k = bisect.bisect_right(ends, (used, len(frames)))
        if k and ends[k - 1][1] != shown[0]:
            shown = (ends[k - 1][1], time.monotonic())
        moved.set()

    def on_lost(_):
        nonlocal lost
        lost = True
        moved.set()

    async def wait_while(busy):  # until the board reports progress; raises if the link dropped
        while busy():
            if lost:
                raise BleakError("disconnected")
            moved.clear()
            await moved.wait()

    def press(buttons):  # a key in the window: act as that board button
        if client and not lost:
            asyncio.create_task(client.write_gatt_char(BUTTONS, bytes([buttons]), response=False))

    def board_time():  # the board holds each frame for one frame time, then waits for the next
        f, t = shown
        return None if not f else (f - 1) * frame_us / 1e6 + min(time.monotonic() - t, frame_us / 1e6)

    audio = args.audio and play_audio(args.audio, board_time)
    blank, me = np.zeros_like(pics[0]), asyncio.current_task()
    screen = asyncio.create_task(
        feed_mirror(lambda: (pics[shown[0] - 1] if shown[0] else blank, *tilt), press, me.cancel))
    while True:  # reconnect whenever the board restarts or goes out of range
        print("Looking for BadApple...")
        dev = await BleakScanner.find_device_by_name("BadApple", timeout=20)
        if not dev:
            print("Not found yet: is the BLE_STREAM build flashed and the board on?")
            continue
        got = used = sent = seq = 0
        ends = []  # (stream offset where each sent frame ends, its number counting from 1)
        # A restarted board starts blank, so carry on from the frame it showed with a keyframe.
        seek, lost, resume = 0, False, shown[0]
        try:
            async with BleakClient(dev, disconnected_callback=on_lost) as client:
                await client.start_notify(FROM_BOARD, on_report)
                print("Connected, streaming. Ctrl+C or close the window to stop.")
                t0 = time.time()
                i = 0  # next frame to send, counting from 0; len(frames): clear the picture and loop
                while True:
                    if seek or resume:  # board drops what it has until the 0xFFFE marker, then draws it
                        here = max(shown[0], 1)
                        num = resume or {1: here + seek_frames, 2: here - seek_frames}.get(seek, 1)
                        num = max(1, min(len(frames), num))
                        pkt = b"\xfe\xff" + len(keys[num - 1]).to_bytes(2, "little") + keys[num - 1]
                        seek = resume = 0
                        i = num
                        ends.clear()  # the frames already sent will never be shown
                    elif i == len(frames):
                        pkt, num, i = b"\xff\xff", None, 0
                    else:
                        pkt, num = len(frames[i]).to_bytes(2, "little") + frames[i], i + 1
                        i += 1
                    await wait_while(lambda: sent + len(pkt) - used > RING)  # board's buffer is full
                    for j in range(0, len(pkt), 20):
                        chunk = pkt[j:j + 20]
                        await wait_while(lambda: sent + len(chunk) - got > IN_FLIGHT)
                        await client.write_gatt_char(TO_BOARD, chunk, response=False)
                        sent += len(chunk)
                    if num:
                        ends.append((sent, num))
                    if time.time() - t0 >= 5:
                        t0 = time.time()
                        print(f"board showing frame {shown[0]}/{len(frames)}, {sent - used} bytes buffered")
        except (BleakError, asyncio.TimeoutError, OSError) as e:
            print(f"Lost the board ({e}); reconnecting.")
        client = None

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
