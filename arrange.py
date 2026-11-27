#!/usr/bin/env python3
# /// script
# dependencies = ["mido"]
# ///
"""Lay the Bad Apple!! tune from onlinesequencer.net/5246584 (saved as MIDI) over the video's soundtrack,
as one line of notes the buzzer can play: badapple/melody.mid, in video time. Then make melody.h with
uv run melody.py badapple/melody.mid

usage: uv run arrange.py SEQUENCE.mid
The sequence is one 16th-note step per 960 ticks and covers the song only once (intro, verse, chorus,
a chorus a semitone up); the video's song runs at 138 bpm from 1.31 s and repeats parts, so it is cut
into blocks of 128 steps and placed by PLAN, found by matching it against the video's singing.
"""
import sys
import mido

STEP_TICKS, START, BPM = 960, 1.31, 138
# video block i (128 steps, 13.9 s, from START) plays sequence steps PLAN[i][0].. transposed PLAN[i][1]
INTRO, VERSE1, VERSE2, CHORUS1, CHORUS2, OUTRO = 0, 128, 256, 384, 512, -1  # OUTRO: RIFF, not the sequence
DRUMS = -2  # the opening 15 s are percussion only: blips, see drum()
PLAN = [(DRUMS, 0), (INTRO, 0), (VERSE1, 0), (VERSE2, 0), (CHORUS1, 0), (CHORUS2, 0), (CHORUS1, 0),
        (CHORUS2, 0), (INTRO, 0), (VERSE1, 0), (VERSE2, 0), (CHORUS1, 0), (CHORUS2, 0), (CHORUS1, 1),
        (CHORUS2, 1), (OUTRO, 0)]
PICKUP = 4  # CHORUS2's last 4 steps lead into the next chorus: dropped before the intro or outro, else in the higher key
# the outro's guitar riff (tab bars 122-123, E minor): top notes of D/E hammer-ons, repeated every 8 steps
RIFF = [(0, 62), (2, 62), (3, 64), (5, 62), (6, 64)]  # (step, note)
RIFF_START = 64  # bar 122 opens on E instead of the first D (a low E in the tab, played in the riff's octave)
HIGH = 79  # G5 and up are accents above the tune


# The kicks of the opening drum chart's first two bars, a 16th step per character, looped.
BEAT = "k...k...k...kkkk" "k...k...k...k.k."


def drum(step):
    """Low blip on a kick, else None."""
    if step >= 112:  # the bar before the tune (0:13-0:15) is just a kick per beat in the video
        return 45 if step % 4 == 0 else None
    return 45 if BEAT[step % len(BEAT)] == "k" else None


DROP = {(368, 73)}  # (step, note): a chord note above the tune at the end of VERSE2
LOW = 58   # below B♭3 is the bass part, but in the intro E♭3 and up is a riff fill: played an octave up
FILL = 51
Q = 4      # quarter steps: the sequence has a few notes half a step off the grid

# every note as (start, end) in quarter steps
t, on, notes = 0, {}, []
for msg in mido.MidiFile(sys.argv[1]).tracks[0]:
    t += msg.time
    if msg.type == "note_on" and msg.velocity:
        on.setdefault(msg.note, []).append(t)
    elif msg.type in ("note_on", "note_off") and on.get(msg.note):
        start = on[msg.note].pop(0)
        if round((t - start) / STEP_TICKS) == 3:  # 3-step notes are an accent voice above the tune
            continue
        n = msg.note + 12 if FILL <= msg.note < LOW and start < 128 * STEP_TICKS else msg.note
        if LOW <= n < HIGH and (start // STEP_TICKS, n) not in DROP:
            notes.append((start * Q // STEP_TICKS, t * Q // STEP_TICKS, n))

# the tune: whichever sounding note is highest, quarter step by quarter step
top = [None] * max(e for s, e, n in notes)
for i, (s, e, n) in enumerate(notes):
    for q in range(s, e):
        if top[q] is None or n > notes[top[q]][2]:
            top[q] = i

sec = 60 / BPM / 4 / Q  # one quarter step
line = []  # (start s, end s, note) in video time
for b, (src, up) in enumerate(PLAN):
    if src == DRUMS:
        for k in range(128):
            if drum(k):  # the hits land 0.4 step after the tune's grid
                t = START + (b * 128 + k + 0.4) * Q * sec
                line.append([t, t + 0.05, drum(k), "drum"])  # 1-2 slots, never rounded to 0
        continue
    if src == OUTRO:
        for k in range(0, 64, 8):  # the song stops 4 bars in (217.0 s); the video runs on silent
            for s, n in RIFF:
                t = START + (b * 128 + k + s) * Q * sec
                line.append([t, t + 2 * Q * sec, RIFF_START if k == s == 0 else n, None])
        continue
    for q in range(128 * Q):
        if src == CHORUS2 and q >= (128 - PICKUP) * Q and b + 1 < len(PLAN):
            if PLAN[b + 1][0] in (INTRO, OUTRO):
                continue
            up = max(up, PLAN[b + 1][1])
        i = top[src * Q + q]
        t = START + (b * 128 * Q + q) * sec
        if i is None:
            continue
        if line and line[-1][3] == i and abs(line[-1][1] - t) < 1e-6:
            line[-1][1] = t + sec
        else:
            line.append([t, t + sec, notes[i][2] + up, i])
# no rests: each note holds until the next, except a gap before the same note again, or the board's
# 30 notes a second would join them into one
for a, b in zip(line, line[1:]):
    if a[3] != "drum":  # drums stay short
        a[1] = b[0] - (1 / 30 if a[2] == b[2] else 0)

mid = mido.MidiFile(ticks_per_beat=480)
tempo = mido.bpm2tempo(BPM)
tr = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=tempo)])
mid.tracks.append(tr)
tick = lambda s: round(mido.second2tick(s, 480, tempo))
last = 0
for s, e, n, _ in line:
    tr.append(mido.Message("note_on", note=n, velocity=100, time=tick(s) - last))
    tr.append(mido.Message("note_off", note=n, time=tick(e) - tick(s)))
    last = tick(e)
mid.save("badapple/melody.mid")
print(f"badapple/melody.mid: {len(line)} notes, {line[-1][1]:.1f} s")
