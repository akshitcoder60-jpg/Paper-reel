"""Narration (the system's own voices), background music and the audio track."""
import json, os, shutil, subprocess, sys, time, wave
from fractions import Fraction

import av
import numpy as np

SR = 24000
SILENT = np.zeros(0, np.int16)
_tts = None


def load(path):
    """Reads a 16-bit WAV as mono at SR, without needing FFmpeg decoders."""
    with wave.open(path) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        data = data.reshape(-1, w.getnchannels()).mean(axis=1)
        rate = w.getframerate()
    if not len(data):
        return SILENT
    at = np.arange(0, len(data), rate / SR)
    return np.interp(at, np.arange(len(data)), data).astype(np.int16)


def save(path, pcm):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def speak_android(texts, paths):
    global _tts
    from jnius import autoclass
    File = autoclass("java.io.File")
    if _tts is None:
        service = autoclass("org.kivy.android.PythonService").mService
        _tts = autoclass("android.speech.tts.TextToSpeech")(service, None)
    for text, path in zip(texts, paths):
        for _ in range(100):            # wait for the voice engine to connect
            if _tts.synthesizeToFile(text, None, File(path), "reel") == 0:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("No text-to-speech voice is available")
        for _ in range(900):            # Android writes the RIFF header last
            if os.path.exists(path):
                with open(path, "rb") as f:
                    if f.read(4) == b"RIFF":
                        break
            time.sleep(0.1)
        else:
            raise RuntimeError("Narration timed out")


def narrate(texts, folder):
    paths = [os.path.join(folder, f"say_{i}.wav") for i in range(len(texts))]
    for path in paths:
        if os.path.exists(path):
            os.remove(path)
    if "ANDROID_ARGUMENT" in os.environ:
        speak_android(texts, paths)
    elif sys.platform == "win32":
        jobs = os.path.join(folder, "say.json")
        with open(jobs, "w", encoding="utf-8") as f:
            json.dump([dict(text=t, path=os.path.abspath(p)) for t, p in zip(texts, paths)], f)
        script = ("$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; "
                  "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  "foreach($j in (Get-Content -Raw -Encoding UTF8 $env:REEL_JOBS | ConvertFrom-Json))"
                  "{ $s.SetOutputToWaveFile($j.path); $s.Speak($j.text) }; $s.Dispose()")
        subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                       env={**os.environ, "REEL_JOBS": os.path.abspath(jobs)},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        for text, path in zip(texts, paths):
            if sys.platform == "darwin":
                command = ["say", "-o", path, "--data-format=LEI16@24000", "-f", "-"]
            elif shutil.which("espeak-ng"):
                command = ["espeak-ng", "-w", path, "--stdin"]
            else:
                raise RuntimeError("Install espeak-ng for narration")
            subprocess.run(command, input=text.encode(), check=True)
    voices = [load(p) for p in paths]     # even out the loudness
    return [(v * (26000 / max(2000, np.abs(v.astype(np.int32)).max()))).astype(np.int16)
            if len(v) else v for v in voices]


def music_bed(folder):
    """Your own music.wav if present, otherwise a soft generated chord loop."""
    own = os.path.join(folder, "music.wav")
    if os.path.exists(own):
        return load(own) * 0.12
    t = np.arange(SR * 4) / SR
    swell = np.sin(np.pi * t / 4)
    chords = ((220, 277.2, 329.6), (185, 220, 277.2), (146.8, 185, 220), (164.8, 207.7, 246.9))
    return np.concatenate([sum(np.sin(2 * np.pi * f * t) for f in c) * swell for c in chords]) * 700


class Soundtrack:
    def __init__(self, out, music):
        self.out, self.music, self.pos, self.level = out, music, 0, 1.0
        self.stream = out.add_stream("aac", rate=SR, options={"aac_coder": "fast"})
        try:
            self.stream.codec_context.layout = "mono"     # half the work of stereo
        except (AttributeError, ValueError):
            pass

    def add(self, path):
        pcm = load(path).astype(np.float32)
        for i in range(0, len(pcm), SR):
            chunk = pcm[i:i + SR]
            if self.music is not None and len(self.music):
                target = 0.45 if np.abs(chunk).max() > 600 else 1.0      # duck under speech
                level = np.linspace(self.level, target, len(chunk))
                self.level = target
                bed = self.music[np.arange(self.pos, self.pos + len(chunk)) % len(self.music)]
                chunk = chunk + bed * level
            chunk = np.clip(chunk, -32768, 32767).astype(np.int16)
            frame = av.AudioFrame.from_ndarray(chunk.reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate, frame.pts, frame.time_base = SR, self.pos, Fraction(1, SR)
            self.pos += len(chunk)
            self.out.mux(self.stream.encode(frame))

    def close(self):
        self.out.mux(self.stream.encode(None))
