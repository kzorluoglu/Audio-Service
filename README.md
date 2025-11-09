# Audio Service (Docker)

Self‑hosted audio microservice providing:

- STT: Speech‑to‑Text via faster‑whisper (CPU)
- TTS: Text‑to‑Speech via Piper + ONNX voices

A generic STT+TTS service suitable for any app.

## Quick Start

- Run with Docker (no repo needed):

```bash
docker run -d \
  --name audio-service \
  -p 8001:8001 \
  d8devs/audio-service:latest
```

- API: http://localhost:8001

- Default voices are baked into the image. Verify:

```bash
curl -s http://localhost:8001/tts/voices | jq
```

- Docker Compose (optional): create a `compose.yml` with:

```
services:
  audio:
    image: d8devs/audio-service:latest
    environment:
      - STT_MODEL=small
      - STT_COMPUTE_TYPE=int8
    ports:
      - "8001:8001"
    restart: unless-stopped
```

Then run:

```bash
docker compose up -d
```

## Endpoints

- `GET /` → `{ service, stt_model, voices }`
- `POST /stt` (multipart)
  - fields:
    - `audio`: audio file (webm/ogg/wav)
    - `language`: optional (`auto`, `en`, `de`, `tr`, …)
  - returns: `{ text, language, language_probability }`
- `GET /tts/voices` → `{ voices: ["de_DE-thorsten-low.onnx", ...] }`
- `POST /tts` (form)
  - fields: `text`, `voice` (filename from `/voices`)
  - returns: `audio/wav` stream
- `POST /tts/voice_from_url` (form)
  - fields: `url` (direct .onnx), `config_url` (matching .onnx.json, optional)
  - downloads files into `/voices`
- `POST /tts/voice_upload` (multipart)
  - fields: `onnx` (file), `config` (file) → saves both into `/voices`

## Voices

Piper requires a voice pair: `voice.onnx` and `voice.onnx.json`.

Options to install voices on the host:

- Script (Python, via huggingface_hub):

```bash
./scripts/download_piper_voices.sh            # defaults to docker/voices
# or a custom folder
./scripts/download_piper_voices.sh voices
```

- Script (curl‑only):

```bash
./scripts/download_piper_voices_curl.sh       # defaults to docker/voices
```

- Manual: download from Hugging Face (use resolve/main, not blob):

```
https://huggingface.co/datasets/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten-low/de_DE-thorsten-low.onnx
https://huggingface.co/datasets/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten-low/de_DE-thorsten-low.onnx.json
```

### Custom voices (optional)

The image includes default voices from `docker/voices`. To override or add more voices at runtime, you can mount a host directory:

```
docker run -d -p 8001:8001 \
  -v $(pwd)/voices:/voices \
  d8devs/audio-service:latest
```

Without a mount, the baked-in voices are used.

## Configuration

Environment variables:

- `STT_MODEL` (default `small`) – faster‑whisper model id
- `STT_COMPUTE_TYPE` (default `int8`) – e.g. `int8`, `int8_float16`, `int16`, `float16`
- `STT_LANGUAGE` (default `auto`) – language hint for STT

The image enables CORS for browser access.

## Examples

- STT:

```bash
curl -s -X POST http://localhost:8001/stt \
  -F language=de \
  -F audio=@/path/to/sample.wav
```

- TTS:

```bash
curl -s -X POST http://localhost:8001/tts \
  -F text='Hallo! Ich helfe dir bei Mathe.' \
  -F voice=de_DE-thorsten-low.onnx \
  -o out.wav && \
  ffplay -nodisp -autoexit out.wav
```

## Build & Push (Docker Hub)

- One‑off:

```bash
docker build -t d8devs/audio-service:latest -f docker/Dockerfile .
docker login
docker push d8devs/audio-service:latest
```

- Multi‑arch:

```bash
docker buildx create --use
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -t d8devs/audio-service:latest \
  -f docker/Dockerfile --push .
```

For README sync and automated pushes, consider a GitHub Actions workflow using `docker/build-push-action` and `peter-evans/dockerhub-description`.

## Licensing

- Engine: Piper (MIT), faster‑whisper (MIT)
- Models/voices: check each voice’s license (many are CC‑BY‑4.0 or CC0; commercial use allowed with attribution; verify before distribution).

## Troubleshooting

- `/tts/voices` is empty
  - Ensure voices are under the mounted path (`./voices` by default). Restart the container after adding files.
- STT works but TTS fails
  - Check selected `voice` exists in `/voices` and the `.onnx.json` is present.
- CORS errors in browser
  - This image enables permissive CORS. If accessing from a different host, ensure network/firewall allows it.
