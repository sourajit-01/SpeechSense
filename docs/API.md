# API

Open `/docs` for Swagger. The API also serves `/openapi.json`. Sensitive responses carry a no-store cache policy.

| Area | Routes |
| --- | --- |
| Account | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout` |
| Preferences | `GET /api/settings`, `PATCH /api/settings` |
| Upload and microphone | `POST /api/recordings/upload`, `POST /api/recordings/live`, `WS /api/live/{id}` |
| Library | `GET /api/recordings`, `GET /api/recordings/{id}`, `DELETE /api/recordings/{id}` |
| Search | `GET /api/recordings?q=phrase` for exact matches and `GET /api/search/semantic?q=question&size=12` for meaning search |
| Processing | `POST /api/recordings/{id}/retry` for a failed job whose audio is available |
| Editor | `PATCH /api/recordings/{id}/segments`, `GET /api/recordings/{id}/media` |
| Translation and analysis | `POST /api/recordings/{id}/translations`, `GET /api/recordings/{id}/analysis` |
| Exports | `GET /api/recordings/{id}/export/{fmt}?lang=hi&width=42` |
| Dashboards | `GET /api/analytics`, `GET /api/evidence`, `GET /api/capabilities` |
| Operations | `GET /health`, `GET /metrics` on the private service network |

Upload sends multipart form data with `file`, `language`, `retain`, `denoise`, and `speakers`. The API accepts one file per request. Batch upload in the dashboard queues each file independently and reports its outcome. A successful upload returns HTTP 202 with a recording ID. Poll the detail endpoint until its status is `completed` or `failed`.

Transcript edits send the revision returned by the detail endpoint and a complete ordered cue list. An outdated revision returns HTTP 409. The detail endpoint derives each cue's `review_issues`, and the editor can set its `reviewed` state. Changes to transcript text, timing, or speakers invalidate cached translations. Estimated Whisper language probability and mean decoder log probability are uncalibrated model diagnostics.

Meaning search scores completed transcript cues from the signed-in account. Each hit includes its recording ID, cue ID, timestamps, text, detected language, and similarity score. The dashboard uses the cue ID to open a direct link to the relevant audio position.

WebSocket connections require the configured browser origin and the owner cookie. The first frame in each connection is JSON `ready` with the next expected frame number and saved final segments. Resend any unacknowledged 100 ms PCM frames in order. For each binary payload the first four bytes are the unsigned little-endian sequence index. The payload then contains exactly 3,200 bytes of signed PCM16 little-endian samples at 16 kHz. Acknowledge messages report the next expected frame. Send plain text `stop` only after all sent frames are acknowledged. The server returns `saved` with the recording ID and queues the full-file transcript.

