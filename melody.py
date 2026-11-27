#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["demucs", "librosa", "mido", "numpy", "soundfile"]
# ///
"""Make badapple/melody.h, the tune the standalone build beeps on pin A0: one MIDI note per half video
frame (0 = silent).

usage: uv run melody.py VIDEO      pull the sung melody out of the video's soundtrack into
                                   badapple/melody.mid (to edit in any MIDI editor) and melody.h
       uv run melody.py FILE.mid   make melody.h from an edited MIDI file
--preview melody.wav also writes the beeps as a WAV, to hear what the board will play.
Needs ffmpeg on PATH. The first run downloads demucs's voice separation model.
"""
import argparse, pathlib, re, subprocess, sys, tempfile, wave
import librosa, mido, numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("source", help="video, or .mid file")
ap.add_argument("--midi", default="badapple/melody.mid", help="where a video's melody is saved as MIDI")
ap.add_argument("--frames", default="badapple/frames.h")
ap.add_argument("--out", default="badapple/melody.h")
ap.add_argument("--preview")
a = ap.parse_args()

d = {k: int(v) for k, v in re.findall(r"#define (\w+) (\d+)", open(a.frames).read())}
count, frame_us = d["FRAME_COUNT"], d["FRAME_US"]
slots, slot_us = 2 * count, frame_us / 2  # melody.h has two notes per video frame
SR = 22050


def from_video(video):
    with tempfile.TemporaryDirectory() as tmp:  # the singing alone: pitch tracking can't follow it in the mix
        subprocess.run(["ffmpeg", "-loglevel", "error", "-i", video, "-vn", f"{tmp}/song.wav"], check=True)
        subprocess.run([sys.executable, "-m", "demucs", "--two-stems", "vocals", "-o", tmp, f"{tmp}/song.wav"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        y, _ = librosa.load(next(pathlib.Path(tmp).rglob("vocals.wav")), sr=SR)
        mix, _ = librosa.load(f"{tmp}/song.wav", sr=SR)

    hop = 256
    f0, voiced, _ = librosa.pyin(y, fmin=librosa.note_to_hz("A3"), fmax=librosa.note_to_hz("C6"), sr=SR,
                                 frame_length=2048, hop_length=hop)
    midi = np.where(voiced, np.round(librosa.hz_to_midi(np.nan_to_num(f0, nan=1))), 0).astype(int)
    notes = np.zeros(count, np.uint8)  # most common pitch (or silence) in each video frame
    t = np.arange(len(midi)) * hop / SR
    for i in range(count):
        m = midi[(t >= i * frame_us / 1e6) & (t < (i + 1) * frame_us / 1e6)]
        if len(m):
            v, c = np.unique(m, return_counts=True)
            notes[i] = v[c.argmax()]
    # Slides between sung notes come out as stray semitones: move notes off the song's 7 commonest pitch
    # classes (its scale) to the commoner neighbour.
    pc = np.bincount(notes[notes > 0] % 12, minlength=12)
    scale = set(np.argsort(pc)[-7:])
    for i, n in enumerate(notes):
        if n and n % 12 not in scale:
            notes[i] = max((m for m in (n - 1, n + 1) if m % 12 in scale), key=lambda m: pc[m % 12])
    # Consonants, breaths and wobbles cut notes into flickering bits: a gap under 0.2 s or a note under
    # 0.13 s carries on whatever came before it. (Longer minimum notes lose the song's quick notes.)
    i = 0
    while i < count:
        j = i
        while j < count and notes[j] == notes[i]:
            j += 1
        if i and j - i < (3 if notes[i] == 0 else 2):
            notes[i:j] = notes[i - 1]
        i = j
    return notes, mix


def to_midi(notes, tempo, path):
    """notes as one note per run of equal frames, at the song's tempo so the editor's beats roughly fit."""
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=tempo)])
    mid.tracks.append(tr)
    tick = lambda i: round(mido.second2tick(i * frame_us / 1e6, 480, tempo))
    last, i = 0, 0
    while i < count:
        j = i
        while j < count and notes[j] == notes[i]:
            j += 1
        if notes[i]:
            tr.append(mido.Message("note_on", note=int(notes[i]), velocity=100, time=tick(i) - last))
            tr.append(mido.Message("note_off", note=int(notes[i]), time=tick(j) - tick(i)))
            last = tick(j)
        i = j
    mid.save(path)


def from_midi(path):
    """Back to a note per frame. Overlapping notes: the one that started last plays."""
    notes = np.zeros(slots, np.uint8)
    t, on = 0.0, {}
    for msg in mido.MidiFile(path):  # times in seconds
        t += msg.time
        if msg.type in ("note_on", "note_off"):
            if msg.type == "note_on" and msg.velocity:
                on[msg.note] = t
            elif msg.note in on:
                f0, f1 = (round(x * 1e6 / slot_us) for x in (on.pop(msg.note), t))
                notes[f0:f1] = msg.note
    return notes


if a.source.lower().endswith((".mid", ".midi")):
    notes = from_midi(a.source)
else:
    notes, mix = from_video(a.source)
    bpm = float(np.atleast_1d(librosa.beat.beat_track(y=mix, sr=SR)[0])[0])
    to_midi(notes, mido.bpm2tempo(bpm), a.midi)
    notes = np.repeat(notes, 2)
    print(f"{a.midi}: {bpm:.0f} bpm, open it in a MIDI editor; uv run melody.py {a.midi} after editing")

with open(a.out, "w") as o:
    o.write(f"// Made by melody.py: MIDI note per half video frame, 0 = silent.\n"
            f"const uint8_t melody[{slots}] = {{\n")
    for i in range(0, slots, 32):
        o.write("  " + ", ".join(map(str, notes[i:i + 32])) + ",\n")
    o.write("};\n")
print(f"{a.out}: {slots} half frames, {np.count_nonzero(notes)} with a note")

if a.preview:  # square waves, as tone() makes
    n = int(SR * slot_us / 1e6)
    ph, out = 0.0, []
    for m in notes:
        f = 440 * 2 ** ((int(m) - 69) / 12) if m else 0
        p = ph + np.arange(n) * f / SR
        out.append(np.where(p % 1 < 0.5, 0.2, -0.2) if m else np.zeros(n))
        ph = (p[-1] + f / SR) % 1 if m else 0
    with wave.open(a.preview, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes((np.concatenate(out) * 32767).astype("<i2").tobytes())
    print(f"{a.preview}: preview")
