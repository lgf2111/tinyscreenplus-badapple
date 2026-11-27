# tinyscreenplus-badapple

Bad Apple!! on a TinyCircuits TinyScreen+ (SAMD21, 96x64 SSD1331 OLED), with two ways to flash it:
standalone from flash, or streamed over Bluetooth from a computer.
With the Accelerometer TinyShield (BMA253) stacked on, the picture stays level with the ground however you hold the board, and always fills the screen.

## Play it (`badapple/`)

```bash
arduino-cli lib install TinyScreen
```

### Option 1: standalone

The video is stored in the board's flash and plays by itself, no computer needed.

```bash
arduino-cli compile -b TinyCircuits:samd:tinyscreen -u -p <port> badapple
```

It also beeps the tune, retro style, one note at a time, on a passive piezo buzzer wired between pin A0 and GND (no other parts). The first 15 s are kick-drum blips, then the melody follows the song until its music stops. The buzzer is quiet while paused or asleep.

### Option 2: stream over Bluetooth

Needs the ST BLE TinyShield (ASD2116) stacked on. The board stores no video (the sketch is 30 KB); `stream.py` on a computer sends the same compressed frames as it plays.

The BLE library isn't in the Arduino library manager. Unzip TinyCircuits' [`examples/STBLE.zip`](https://github.com/TinyCircuits/TinyCircuits-TinyShield-BLE-ASD2116/tree/master/examples) into your Arduino `libraries` folder and fix it with `patch_stble.py` (as shipped, it freezes when a computer connects and loses incoming data). Then (with [uv](https://docs.astral.sh/uv/), which installs `stream.py`'s dependencies by itself):

```bash
python3 patch_stble.py
arduino-cli compile -b TinyCircuits:samd:tinyscreen --build-property "compiler.cpp.extra_flags=-DBLE_STREAM" -u -p <port> badapple
uv run stream.py
```

(In the Arduino IDE, uncomment `#define BLE_STREAM` at the top of `badapple.ino` instead of passing the flag.)

The board shows "Waiting for stream.py" until a computer connects, then plays as frames arrive. It advertises as `BadApple`, using the Nordic UART service.
Each frame is sent as a 2-byte length followed by its bits. The board reports how many bytes it has received and played, so the computer keeps at most 200 bytes in flight and never gets more than 4 KB ahead.
A skip button press goes out in the same report; the board drops what it still holds until a 0xFFFE marker, followed by the target frame coded from a blank picture (at most 190 bytes).
The video needs about 1 KB/s on average; the largest frame is 256 bytes.
For sound, give it the video you converted: `uv run stream.py --audio VIDEO` (needs ffmpeg). The computer plays the soundtrack in step with the frame the board reports, so it pauses, waits and loops with the board.
A window on the computer shows a drawing of the board, tilted as the board is, with its screen drawn the same way from the frame, tilt and pause state the board reports; closing it stops the stream.
With the window in front, space plays/pauses, the left and right arrows skip 5 s and R restarts, the same as the board's buttons, which light up in the drawing.
If the board restarts or goes out of range, `stream.py` reconnects by itself and carries on from the frame it was showing.
On macOS, run `stream.py` from Terminal; the first time, macOS asks to let Terminal use Bluetooth.
All the controls work the same. The board holds only the next few seconds, so for skip and restart it tells `stream.py`, which sends the new spot's whole picture and carries on from there.

### Playback

The whole 3:39 video, 3286 frames at 56x42 and 15 fps. It loops forever. Standalone, it beeps the tune on a buzzer on A0; for the real soundtrack, stream it over Bluetooth with `--audio` (Option 2).

The video is rotated every frame to match gravity, so its top always points up, at any angle.
It is zoomed just enough at each angle that it covers every pixel of the screen, keeping its 4:3 shape: 1.71x upright and upside down (4 px cut off at the top and bottom), 2.29x sideways, up to 2.75x at the steepest tilt.
Lying flat, gravity gives no direction, so it keeps the last angle.
Written for the accelerometer shield; not tested without it.

### Controls

| Button | Action |
|--------|--------|
| Lower right | Play / pause |
| Upper right | Skip forward 5 s |
| Upper left | Skip back 5 s |
| Lower left | Restart |
| Double-tap the case | Play / pause (ignored within 0.7 s of a button press) |
| Lay it face down | Screen off and paused; turn it back up to carry on |

While paused, the top corners show pause bars and the battery level (3.3 V empty, 4.2 V full, read on A4).

Each frame only stores what changed from the one before, so playing saves a 294-byte snapshot every 10 s of video (6.5 KB RAM in total).
Seeking back restarts from the nearest snapshot: 69 ms in the worst case, against 2.1 s when it had to decode again from the start.

How it fits in 248 KB of flash: each 1-bit frame is XORed with the previous one, and the runs of unchanged and changed pixels are Exp-Golomb coded (k=4 and k=1).
That makes the video 219 KB, about 66 bytes per frame (1 bit per pixel would be 294 bytes). The sketch is 244 KB in total.
Reading the accelerometer, decoding and drawing a frame took at most 5.8 ms (measured before the zoom was added, which costs one square root per frame), well inside the 66 ms a frame lasts at 15 fps.

Size options measured on this video (the free flash is about 225 KB):

| Resolution | FPS | Size |
|-----------|-----|------|
| 48x36 | 15 | 167 KB |
| **56x42** | **15** | **219 KB** |
| 60x45 | 15 | 245 KB, too big |
| 64x48 | 15 | 272 KB, too big |
| 48x36 | 30 | 247 KB, too big |

### Re-encode from your own copy

```bash
python3 convert.py path/to/badapple.mp4 --w 56 --h 42 --fps 15
```

This writes `badapple/frames.h` and stops with an error if decoding the result doesn't give back every frame exactly. It needs ffmpeg.

### Change the tune

`badapple/melody.mid` is the beeped tune in video time; edit it in any MIDI editor (one note at a time; where notes overlap, the later one plays), then make `badapple/melody.h` from it and flash again:

```bash
uv run melody.py badapple/melody.mid --preview beeps.wav
```

`--preview` writes the beeps as a WAV to listen to first. `arrange.py` made `melody.mid`: it lays a song sequence (the tune from [onlinesequencer.net/5246584](https://onlinesequencer.net/5246584), saved as MIDI) over the video's timing, plus the intro kicks and the outro riff (`uv run arrange.py SEQUENCE.mid`). `uv run melody.py VIDEO` instead pulls the sung melody out of the soundtrack, roughly.

## Credits

The Bad Apple!! PV shadow-art video was made by Anira; the song is Alstroemeria Records' arrangement of a Touhou Project tune by ZUN.
`badapple/frames.h` is a heavily downscaled 1-bit version of that video. All rights belong to its creators.


## Max FPS benchmark (`fps_bench/`)

The first step: find the fastest frame rate the board can push.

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
