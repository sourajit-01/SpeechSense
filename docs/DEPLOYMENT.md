# Deployment and operations

## Container stack

With `.env` configured, run `docker compose up --build`. Only Caddy is exposed. Keep PostgreSQL, Redis, the API, worker, and metrics on the private network. Bind the published web port to loopback for a machine-only installation, or enforce an equivalent firewall rule.

For public use, point DNS to the deployment, expose TCP 80 and 443, set `SPEECH_SITE` to the public hostname, put the HTTPS origin in `SPEECH_ORIGINS`, and set `SPEECH_SECURE_COOKIE=1`. Use a protected disk or encrypted storage volume for recordings, databases, and backups. Retention handled by the app covers the live store. Set a corresponding expiration policy on external backups and volumes. User-account recovery, email verification, migrations for future schema changes, and highly available processing require additional infrastructure.

This topology uses a single API process for live-session coordination and a single worker for file jobs. Scale background capacity with multiple worker replicas as CPU and memory allow. Share the media volume across replicas. An interrupted file upload can be retried as a whole. A stopped worker can leave an in-flight row until the stale-job sweep. Request buffering, TTLs, and reservations should be load-tested before public rollout.

`docker compose --profile observability up` adds Prometheus and Grafana. Grafana is bound to localhost on port 3100. Set `GRAFANA_PASSWORD` before starting that profile. Prometheus scrapes API and worker process metrics, and Grafana displays outcomes and processing latency.

The GitHub Actions workflow tests source changes. A `v*` release tag also builds and publishes API and web images to the repository's GitHub Container Registry after checks pass. Select the desired image tag and deploy it using your environment's container configuration.

## Optional diarization

Install `requirements-diarization.txt`, accept the Community-1 model conditions at Hugging Face, and provide `HF_TOKEN` as a secret environment variable. Set `SPEECH_ENABLE_DIARIZATION=1`. For Compose set `SPEECH_IMAGE_REQUIREMENTS=requirements-diarization.txt` before rebuilding. Linux and FFmpeg are recommended for this optional profile.

## Quantized serving and rollback

Convert the supplied adapter to an immutable CTranslate2 model directory. Register the baseline directory and the candidate directory, then promote only after validation.

```sh
python -m ml.inference.convert --adapter artifacts/whisper-tiny-lora --out models/whisper-lora-int8
python -m ml.inference.registry register whisper-base path/to/baseline-ct2
python -m ml.inference.registry register whisper-lora models/whisper-lora-int8
python -m ml.inference.registry promote whisper-base
python -m ml.inference.registry promote whisper-lora
python -m ml.inference.registry rollback
```

Set `SPEECH_MODEL_REGISTRY` to the registry's SQLite file. In a container, mount the registry and the same absolute model paths into both API and worker. Registration fingerprints artifacts and promotion verifies the fingerprints before switching the serving pointer. Update the pointer only after smoke tests on your own workload.

Run `mlflow ui --backend-store-uri sqlite:///mlflow.db` to inspect tracked parameters, metrics, and output artifacts. Use DVC with an approved remote to version public training datasets. Keep private recordings and tokens outside Git and DVC.

