# Architecture

```mermaid
flowchart LR
    Browser["Next.js dashboard and microphone worklet"] --> Edge["Caddy HTTPS and WebSockets"]
    Edge --> API["FastAPI"]
    API --> Data[("PostgreSQL")]
    API --> Media[("Private media volume")]
    API --> Queue[("Redis broker")]
    Queue --> Worker["Celery audio jobs"]
    Worker --> Media
    Worker --> Data
    Worker --> ASR["FFmpeg · Silero VAD · Whisper INT8"]
    API --> MT["M2M100 local translation"]
    API --> Search["Multilingual E5 local search"]
    Worker --> Speakers["Optional pyannote"]
    Train["FLEURS and LoRA training"] --> Deploy["Conversion and model registry"]
    Deploy --> ASR
    Train --> MLflow["MLflow"]
    API --> Obs["Prometheus and Grafana"]
    Worker --> Obs
```

## Audio flow

Uploads are authenticated, size-limited and inspected for supported container signatures. FFmpeg reads the first audio track, converts to mono, resamples to 16 kHz, and enforces a decoded duration limit. The preprocessing pipeline removes DC offset and normalizes amplitude. An optional spectral gate suppresses stationary noise. Silero voice activity detection, overlap-based boundary selection, and Whisper timestamps operate on the source clock. The recording is retained only if the account preference or request allows it.

The live studio uses 100 ms frames of mono PCM16. The first four bytes of each WebSocket message carry a little-endian unsigned sequence number. The server acknowledges the next frame index. The browser keeps a bounded resend buffer and reconnects automatically while an active session remains open. Partial inference starts at roughly 2 seconds. It finalizes on a silence boundary or at 5.5 seconds. The live studio reports per-window inference time, real-time factor, and measured time from the latest captured frame to transcript delivery. Saving queues a full-file ASR pass that can change the provisional text.

## Models

Whisper uses log-Mel features, a Transformer encoder and an autoregressive decoder. LoRA modifies only decoder query and value projections while the encoder and original weights stay frozen. Training uses language-specific prompt tokens, audio augmentation, a held-out validation split, time-limited scheduling, gradient accumulation, and mixed precision on CUDA. Wav2Vec2 is the English-only CTC reference. M2M100 translates the stored ASR segments using their input language and requested target.

Speaker diarization uses anonymous, recording-local labels. The enhanced timeline preserves overlapping turns. The exclusive timeline helps associate one speaker with each transcript cue. It can miss speaker changes inside a cue. A transcript reviewer can correct labels and timestamps.

## State and privacy

User JWTs use an HTTP-only same-site cookie, Argon2id password verification, and an expiration time. The application checks ownership at every access to a recording and rejects browser write requests from unexpected origins. Recording rows control media access. Concurrent transcript edits use an optimistic revision counter. Changes to text, timing, or speakers invalidate cached translations.

Exact search uses recording titles and transcript text. Meaning search embeds queries and completed cues locally, ranks cues by cosine similarity, and caches per-recording vectors with the current transcript revision and encoder fingerprint. Editing refreshes stale vectors on the next search. Deleting a recording also removes its vectors.

Standard workers queue by record ID. Each worker atomically claims the queued row, so a repeated task cannot run the recording concurrently. The scheduler purges expired recordings and abandoned work. PostgreSQL and Redis remain private to the container network.

See [deployment](DEPLOYMENT.md) for operating constraints and [API details](API.md) for the HTTP and WebSocket behavior.

