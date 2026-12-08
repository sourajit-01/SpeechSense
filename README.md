<p align="center">
  <img src="public/speechsense-mark.svg" width="76" alt="SpeechSense logo">
</p>

<h1 align="center">SpeechSense</h1>
<p align="center"><strong>Every Voice. Every Language.</strong></p>
<p align="center">A multilingual workspace for turning recordings into editable transcripts and subtitles.</p>

<p align="center">
  <a href="https://speechsense-transcribe.vercel.app/"><img alt="Open SpeechSense" src="https://img.shields.io/badge/Live_Demo-Vercel-202024?style=for-the-badge&amp;logo=vercel&amp;logoColor=white"></a>
  <img alt="Next.js frontend" src="https://img.shields.io/badge/Frontend-Next.js-202024?style=for-the-badge&amp;logo=nextdotjs&amp;logoColor=white">
  <img alt="FastAPI backend" src="https://img.shields.io/badge/Backend-FastAPI-047C6E?style=for-the-badge&amp;logo=fastapi&amp;logoColor=white">
  <img alt="Whisper speech recognition" src="https://img.shields.io/badge/ASR-Whisper-A65A47?style=for-the-badge">
  <img alt="Neon PostgreSQL database" src="https://img.shields.io/badge/Database-Neon_PostgreSQL-336791?style=for-the-badge&amp;logo=postgresql&amp;logoColor=white">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/Code-MIT-5B4B98?style=for-the-badge"></a>
</p>

---

## Overview

SpeechSense takes audio or video and produces a timestamped transcript with multilingual Whisper. The recording library lets you review uncertain passages, edit segments against the timeline, search for a moment, and export subtitles.

**[Open the live deployment ↗](https://speechsense-transcribe.vercel.app/)**

Create an account and upload a short clip to try it. On the hosted version, uploads are limited to **4 MB and 2 minutes**. Sign-up, sign-in, real audio transcription, and playback of retained recordings were verified on the public deployment.

## Features

- **Multilingual transcription:** use automatic language detection or choose a language, then jump to transcript segments by timestamp.
- **Review and export:** edit transcript cues, review flagged segments, and export SRT, WebVTT, TXT, or JSON.
- **Private recording library:** sign in to see your own recordings, search transcripts, and decide whether to keep the original media for playback.
- **Microphone studio:** the app includes chunked WebSocket recording and provisional captions. The hosted smoke test covers file uploads, not microphone streaming.
- **Translation and meaning search:** the code supports additional models for translation and semantic search. These can need separate model downloads and are not part of the hosted smoke test.
- **Model research:** training code, a Whisper tiny LoRA adapter, model cards, and multilingual benchmark reports are included.

## Tech stack

| Layer | Technology |
| --- | --- |
| Interface | Next.js, React, TypeScript, Tailwind CSS, TanStack Query, Lucide, Wavesurfer.js |
| API | FastAPI, Python 3.12, SQLAlchemy |
| Speech recognition | Whisper tiny, faster-whisper, CTranslate2 INT8 |
| Audio handling | PyAV on Vercel; FFmpeg for local development |
| Auth | Argon2 password hashing and JWT cookies |
| Database | Neon PostgreSQL on Vercel; SQLite for local development |
| Deployment | Vercel serves Next.js and the same-origin Python API |

## Architecture

```mermaid
flowchart LR
    Browser["SpeechSense studio"] --> Web["Next.js on Vercel"]
    Web --> API["FastAPI"]
    API --> ASR["Whisper tiny · CTranslate2 INT8"]
    API --> DB[("Neon PostgreSQL")]
    ASR --> API
```

Next.js serves the workspace and proxies API requests to the Python function. Whisper generates the timed transcript. Neon stores the account, transcript, and original audio when the user chooses to retain it.

## Run locally

Use Python **3.12** and Node.js **24**. In PowerShell, from the repo root:

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-local.txt
.venv/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --ws-max-size 8192
```

In a second terminal, from the same folder:

```powershell
npm.cmd ci
npm.cmd run dev
```

Open [localhost:3000](http://localhost:3000/). The first transcription may download model weights. Local development uses SQLite and local file storage. To keep existing sessions valid after restarts, set a persistent `SPEECH_JWT_SECRET` in the API environment. Do not use production credentials locally.

## Deploy on Vercel

1. Import the repo using the **Next.js** preset. Keep **Fluid Compute** on.
2. Connect a dedicated Neon project to set **`DATABASE_URL`**.
3. Set **`SPEECH_JWT_SECRET`** as a server-only secret of at least 32 characters. Set **`SPEECH_ORIGINS`** to the exact HTTPS frontend origin.
4. Check **`/api/health`**, then create a test account and transcribe a short synthetic audio clip. Try playback with **Keep original audio** enabled.

Do not commit database URLs, JWT signing keys, model credentials, recordings, or local databases.

## Tests and research

```sh
python -m unittest discover -s tests -v
npm run check
npm run build
```

- [Training notebook](notebooks/train-whisper.ipynb)
- [Evaluation report](docs/EVALUATION.md)
- [Models, datasets, and caveats](docs/MODELS_AND_DATA.md)
- [Evaluation attribution](docs/evidence/ATTRIBUTION.md)
- [Whisper adapter notice](artifacts/whisper-tiny-lora/NOTICE.md)

## Project structure

| Path | Purpose |
| --- | --- |
| `app/`, `components/`, `lib/` | Next.js workspace and client API |
| `api/index.py`, `backend/` | Vercel Python entry point, auth, recordings, and export |
| `ml/`, `notebooks/` | Inference, evaluation, and training |
| `artifacts/`, `docs/` | Adapter, reports, and attribution |
| `tests/` | API and audio tests |
| `public/` | Logo, fonts, and microphone audio worklet |

## License

Application code is released under the [MIT License](LICENSE). Models and evaluation data keep the terms in their notices and attribution files.
