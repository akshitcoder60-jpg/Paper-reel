# Paper Reel

Ask a question or attach files and get a handwritten-style video with narration and music.

## Start on Windows

1. Install Python 3.12 (64-bit).
2. Optional, for free AI lessons: install Ollama from ollama.com, then run `ollama pull qwen3.5:2b`.
3. Extract this zip and double-click `run_windows.bat`.

## Features

- Research-backed lessons: the local AI reads Wikipedia notes first, opens with an agenda, and draws flow, cycle or grid diagrams.
- Subtitles (`.srt`) beside each video, a progress line, evened-out narration and music that dips under speech.
- Adapts to the device: one or two columns by screen width, and video quality, parallel rendering and AI model size by memory and processor.
- Queue: each line in the question box makes its own video. Attachments apply to every typed line.
- Non-stop: carries on with related topics until you press Stop or storage drops below 2 GB.
- Finished videos are collected in the `videos` folder of the app data folder.
- Videos from 2 to 200 minutes in 720p or 1080p. An interrupted render resumes with the same settings.
- AI lessons with flow diagrams, recap and quiz (needs Ollama). Without it, Wikipedia or your document is used.
- Attachments: PDF, DOCX, TXT, MD, CSV, PNG, JPG, WEBP. Scanned PDFs have no readable text.
- Themes: Notebook, Chalkboard, Blueprint, Kraft or Auto mix.
- Six handwritten fonts. Add more `.ttf` files to the app data folder's `fonts`.
- Built-in voice and music. For your own music, put a 16-bit `music.wav` in the data folder (`%APPDATA%\\paperreel`).

## Command line

    py -3.12 engine.py "Oceans" --minutes 5 --files notes.pdf

## Build

- `.exe` (on Windows): `py -3.12 -m pip install pyinstaller`, then `py -3.12 build_exe.py`
- `.apk` (Linux or WSL2): `pip install buildozer cython`, then `buildozer android debug`
- `.aab`: `buildozer android release` (needs your signing key)

Android renders in a foreground service (Android 15+ allows 6 hours a day). Ollama does not run inside the app.

## Before you publish

- Set your contact in `engine.py` and change `org.example` in `buildozer.spec` and `main.py`.
- The x264 encoder is GPL, so a shipped app must follow GPL terms.
- Keep Wikipedia credits (CC BY-SA), check image licenses in `credits.txt`, and keep the font licenses.
- Google Play requires a developer account with a one-time fee and 16 KB page size support.
