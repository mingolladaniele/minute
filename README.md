<p align="center">
  <img src="assets/icon.png" width="96" alt="minute icon">
</p>

<h1 align="center">minute</h1>

<p align="center"><b>minute turns every call into notes on your own PC: free, no account, no bot, and plain files you keep forever.</b></p>

<p align="center">The open-source alternative to Granola: meeting notes for Windows.</p>

https://github.com/user-attachments/assets/ff2905ae-c100-4119-8630-8bc437eab4f6

<p align="center"><a href="https://youtu.be/eCSfcGBmGZM">Watch the demo on YouTube</a></p>

- **Your files.** Every call is plain Markdown in a folder you choose. Open it in Obsidian or any editor.
- **Private.** Transcription runs on your PC, no audio leaves it. With Ollama, nothing does. Open source, so you can check.
- **Free, no limits.** Every call stays, forever. No account, no sign-up.
- **Hear it again.** Keeps the audio of each call, you and them on separate tracks, playable from the note. Turn it off in Settings.
- **Your AI.** DeepSeek, Ollama offline, or any OpenAI-compatible API.
- **Any call app.** Meet, Zoom, Teams, Slack, WhatsApp. Starts when a call takes the mic, stops when it ends. No bot joins.
- **Your notes, enriched.** Write what matters, minute completes it with the transcript: summary, decisions, next steps.
- **Search.** Type a word and the list shows the calls that have it, in context. Click one to land on the words, in the notes or the transcript.
- **Ask.** Questions about one call or all of them, with links to the calls it used.
- **14 languages**, detected on their own, even when a call switches language: Arabic, Chinese, Dutch, English, French, German, Greek, Italian, Japanese, Korean, Polish, Portuguese, Spanish, Vietnamese.

## Install

Download `minute-setup-<version>.exe` from [Releases](https://github.com/mingolladaniele/minute/releases) and run it (no admin rights). The speech model, [Cohere Transcribe 2.0 Nano](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf) (about 530 MB, Apache 2.0), downloads once on its own.

## Choose the AI

**Settings > AI**, then **Test**:

- **DeepSeek** (default): a key from [platform.deepseek.com](https://platform.deepseek.com/api_keys).
- **Ollama** (free, offline): `ollama pull qwen3:8b`, enter `qwen3:8b`, raise Ollama's context length to 32k.
- **Other**: any OpenAI-compatible API (endpoint, model, key).

Set **Your name** too, so Ask knows which tasks are yours.

## Run from source

```powershell
uv sync
uv run python scripts/fetch_engine.py   # speech engine into vendor\
uv run python -m minute
```

## Test

```powershell
scripts\simulate-call.cmd   # a fake 3-minute call; needs ffmpeg, wear headphones
```

## Build

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1   # installer in dist\; needs Inno Setup 6
```

## About this project

minute is a side project: don't expect regular updates or support. I hope it's a good base for others to build something even better. Fork it, change it, ship it.

[MIT License](LICENSE)
