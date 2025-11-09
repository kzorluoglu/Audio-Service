import io
import os
import subprocess
import tempfile
from typing import Optional

from fastapi import FastAPI, File, UploadFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
import requests
from faster_whisper import WhisperModel
import re


app = FastAPI(title="Audio Service", version="1.0")

# Enable CORS for local development and browser access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---- STT (Whisper via faster-whisper) ----
STT_MODEL = os.getenv("STT_MODEL", "small")
STT_COMPUTE_TYPE = os.getenv("STT_COMPUTE_TYPE", "int8")
STT_LANGUAGE = os.getenv("STT_LANGUAGE", "auto")

_whisper_model: Optional[WhisperModel] = None


def get_whisper() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        _whisper_model = WhisperModel(STT_MODEL, device="cpu", compute_type=STT_COMPUTE_TYPE)
    return _whisper_model


@app.post("/stt")
async def stt(audio: UploadFile = File(...), language: Optional[str] = Form(None)):
    lang = (language or STT_LANGUAGE or "auto").strip()
    # Save to temp file because faster-whisper expects a filepath or bytes
    with tempfile.NamedTemporaryFile(suffix=os.path.splitext(audio.filename or "audio")[1] or ".wav", delete=True) as tmp:
        data = await audio.read()
        tmp.write(data)
        tmp.flush()
        segments, info = get_whisper().transcribe(tmp.name, language=None if lang == "auto" else lang)
    text = "".join([seg.text for seg in segments])
    return {"text": text.strip(), "language": info.language, "language_probability": info.language_probability}


# ---- TTS (Piper) ----
PIPER_BIN = os.getenv("PIPER_BIN", "/usr/local/bin/piper")
VOICES_DIR = os.getenv("VOICES_DIR", "/voices")


def list_voices():
    try:
        return [f for f in os.listdir(VOICES_DIR) if f.endswith(".onnx")]
    except Exception:
        return []


@app.get("/tts/voices")
def tts_voices():
    return {"voices": list_voices()}


@app.post("/tts")
async def tts(text: str = Form(...), voice: str = Form(...)):
    voice_path = os.path.join(VOICES_DIR, voice)
    if not os.path.isfile(voice_path):
        return JSONResponse(status_code=400, content={"error": f"Voice not found: {voice}"})

    # Sanitize and normalize text for TTS
    norm = sanitize_text(text, voice)
    if not norm.strip():
        return JSONResponse(status_code=400, content={"error": "empty_text"})

    # Call Piper to synthesize WAV to stdout (feed as lines)
    cmd = [PIPER_BIN, "-m", voice_path, "-f", "-", "-q"]
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None and proc.stdout is not None
        # Piper expects newline-delimited utterances; ensure trailing newline
        if not norm.endswith("\n"):
            norm = norm + "\n"
        proc.stdin.write(norm.encode("utf-8"))
        proc.stdin.close()
        audio_bytes, err = proc.stdout.read(), proc.stderr.read()
        code = proc.wait()
        if code != 0:
            return JSONResponse(status_code=500, content={"error": "piper_failed", "detail": err.decode("utf-8", "ignore")})
    except FileNotFoundError:
        return JSONResponse(status_code=500, content={"error": "piper_not_found"})

    return StreamingResponse(io.BytesIO(audio_bytes), media_type="audio/wav")


@app.post("/tts/voice_from_url")
def tts_add_voice(url: str = Form(...), config_url: Optional[str] = Form(None)):
    os.makedirs(VOICES_DIR, exist_ok=True)
    # Download .onnx
    onnx_name = os.path.basename(url.split("?")[0])
    if not onnx_name.endswith(".onnx"):
        return JSONResponse(status_code=400, content={"error": "invalid_onnx_url"})
    onnx_path = os.path.join(VOICES_DIR, onnx_name)
    r = requests.get(url, timeout=60)
    if r.status_code != 200:
        return JSONResponse(status_code=400, content={"error": "download_failed", "status": r.status_code})
    with open(onnx_path, "wb") as f:
        f.write(r.content)

    # Download sidecar JSON
    cfg_name = onnx_name + ".json"
    cfg_path = os.path.join(VOICES_DIR, cfg_name)
    if config_url:
        r2 = requests.get(config_url, timeout=60)
        if r2.status_code != 200:
            return JSONResponse(status_code=400, content={"error": "config_download_failed", "status": r2.status_code})
        with open(cfg_path, "wb") as f:
            f.write(r2.content)
    else:
        # Try same URL + .json
        try:
            r2 = requests.get(url + ".json", timeout=30)
            if r2.status_code == 200:
                with open(cfg_path, "wb") as f:
                    f.write(r2.content)
        except Exception:
            pass

    return {"ok": True, "voices": list_voices()}


@app.post("/tts/voice_upload")
async def tts_upload_voice(onnx: UploadFile = File(...), config: UploadFile = File(...)):
    os.makedirs(VOICES_DIR, exist_ok=True)
    if not onnx.filename.endswith(".onnx"):
        return JSONResponse(status_code=400, content={"error": "onnx_required"})
    onnx_path = os.path.join(VOICES_DIR, os.path.basename(onnx.filename))
    cfg_path = os.path.join(VOICES_DIR, os.path.basename(config.filename))
    with open(onnx_path, "wb") as f:
        f.write(await onnx.read())
    with open(cfg_path, "wb") as f:
        f.write(await config.read())
    return {"ok": True, "voices": list_voices()}


@app.get("/")
def root():
    return {"service": "audio", "stt_model": STT_MODEL, "voices": list_voices()}


# ---------- Helpers ----------

_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U0001F900-\U0001F9FF\u2600-\u26FF\u2700-\u27BF\uFE0F]",
    flags=re.UNICODE,
)

def strip_markdown(s: str) -> str:
    # Remove code blocks
    s = re.sub(r"```[\s\S]*?```", " ", s)
    # Inline code
    s = re.sub(r"`([^`]*)`", r"\1", s)
    # Images ![alt](url) -> alt
    s = re.sub(r"!\[([^\]]*)\]\([^\)]*\)", r"\1", s)
    # Links [text](url) -> text
    s = re.sub(r"\[([^\]]+)\]\([^\)]*\)", r"\1", s)
    # Headings / blockquotes / list markers
    s = re.sub(r"^\s{0,3}[#>\-*+\d\.]+\s+", "", s, flags=re.MULTILINE)
    # Bold/italic
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = re.sub(r"_([^_]+)_", r"\1", s)
    # HTML tags
    s = re.sub(r"<[^>]+>", " ", s)
    return s

def sanitize_text(s: str, voice_name: str) -> str:
    s = strip_markdown(s)
    # Replace slashes with a spoken conjunction based on likely language
    conj = " or "
    v = voice_name.lower()
    if "de_" in v or "-de" in v or "_de" in v:
        conj = " oder "
    elif "tr_" in v or "-tr" in v or "_tr" in v:
        conj = " veya "
    s = s.replace("/", conj)
    # Remove emoji and unwanted symbols
    s = _EMOJI_RE.sub(" ", s)
    # Collapse whitespace and force single-utterance line for Piper
    s = re.sub(r"\s+", " ", s).strip()
    return s
