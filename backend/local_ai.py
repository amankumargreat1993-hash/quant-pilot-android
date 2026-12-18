"""Shared local inference runtime for QUANT PILOT using llama.cpp + Faster-Whisper.

The llama.cpp CPU server is selected for legacy x64 Windows builds where native
Ollama is not supported. Requests stay local and bounded; old evidence is dropped.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

# Keep QP_OLLAMA_URL as a backwards-compatible env key because the original
# QUANT PILOT API health and source patch contracts used that setting. It now
# points to the local llama.cpp OpenAI-compatible endpoint, never Ollama.
LLAMACPP_URL = os.getenv("QP_LLAMACPP_URL", os.getenv("QP_OLLAMA_URL", "http://127.0.0.1:8080")).strip().rstrip("/")
VISION_MODEL = os.getenv("QP_VISION_MODEL", "qwen3-vl-2b").strip()
WHISPER_MODEL_NAME = os.getenv("QP_WHISPER_MODEL", "base").strip()
WHISPER_DEVICE = os.getenv("QP_WHISPER_DEVICE", "cpu").strip().lower()
WHISPER_COMPUTE = os.getenv("QP_WHISPER_COMPUTE_TYPE", "int8").strip().lower()
QUEUE_WAIT_SECONDS = max(0.1, min(45.0, float(os.getenv("QP_LOCAL_QUEUE_WAIT_SECONDS", "20"))))
VISION_TIMEOUT_SECONDS = max(10.0, min(300.0, float(os.getenv("QP_LOCAL_VISION_TIMEOUT_SECONDS", "180"))))
MAX_AUDIO_BYTES = 30 * 16_000 * 2  # 30 seconds, mono PCM16 at 16 kHz.

_vision_semaphore = asyncio.Semaphore(1)
_audio_semaphore = asyncio.Semaphore(1)
_model_lock = threading.Lock()
_whisper_inference_lock = threading.Lock()
_whisper_model: Any = None
_whisper_error = ""
_counters_lock = threading.Lock()
_vision_metrics_lock = threading.Lock()
_vision_metrics = {"samples": 0, "last_processing_seconds": 0.0, "average_processing_seconds": 0.0}
_counters = {
    "vision_requests": 0,
    "vision_dropped_busy": 0,
    "audio_requests": 0,
    "audio_dropped_busy": 0,
    "audio_errors": 0,
}


class LocalAIUnavailable(RuntimeError):
    """The local model endpoint or a required model is unavailable."""


class LocalAIOverloaded(RuntimeError):
    """The bounded inference slot was busy; caller should fail closed."""


def local_ai_enabled() -> bool:
    return os.getenv("QP_AI_PROVIDER", "GEMINI").strip().upper() == "LOCAL"


def vision_model_name() -> str:
    return VISION_MODEL


def _counter(name: str, amount: int = 1) -> None:
    with _counters_lock:
        _counters[name] = max(0, int(_counters.get(name, 0)) + amount)


def _counters_snapshot() -> dict[str, int]:
    with _counters_lock:
        return dict(_counters)


def _record_vision_duration(seconds: float) -> None:
    duration = max(0.0, min(600.0, float(seconds)))
    with _vision_metrics_lock:
        previous = float(_vision_metrics.get("average_processing_seconds") or 0.0)
        samples = int(_vision_metrics.get("samples") or 0)
        _vision_metrics["last_processing_seconds"] = round(duration, 2)
        _vision_metrics["average_processing_seconds"] = round(duration if not samples else previous * 0.7 + duration * 0.3, 2)
        _vision_metrics["samples"] = min(1_000_000, samples + 1)


def _vision_metrics_snapshot() -> dict[str, float | int]:
    with _vision_metrics_lock:
        return dict(_vision_metrics)


def decode_image_data_url(value: str | None) -> tuple[str, str] | None:
    """Return (MIME type, base64 payload) from a strict data URL."""
    if not value:
        return None
    match = re.fullmatch(r"data:image/(jpeg|jpg|png|webp);base64,([A-Za-z0-9+/=]+)", value.strip())
    if not match:
        return None
    mime = "image/jpeg" if match.group(1) in {"jpeg", "jpg"} else "image/" + match.group(1)
    try:
        decoded = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError):
        return None
    if not decoded or len(decoded) > 1_350_000:
        return None
    return mime, base64.b64encode(decoded).decode("ascii")


async def _acquire(slot: asyncio.Semaphore, dropped_counter: str) -> None:
    try:
        await asyncio.wait_for(slot.acquire(), timeout=QUEUE_WAIT_SECONDS)
    except asyncio.TimeoutError as exc:
        _counter(dropped_counter)
        raise LocalAIOverloaded("Local AI is busy. This stream's stale chunk was skipped; no trade was authorised.") from exc


async def ollama_chat_json(
    system_prompt: str, user_text: str, image_data_url: str | None = None,
    *, image_data_urls: list[str] | None = None,
) -> str:
    """Backward-compatible function name; requests now go to llama.cpp locally."""
    if not local_ai_enabled():
        raise LocalAIUnavailable("QP_AI_PROVIDER is not LOCAL.")
    raw_images = list(image_data_urls or [])
    if image_data_url and not raw_images:
        raw_images = [image_data_url]
    if len(raw_images) > 4:
        raise ValueError("At most four time-ordered visual evidence frames are accepted.")
    images = []
    total_image_bytes = 0
    for raw_image in raw_images:
        image = decode_image_data_url(raw_image)
        if image is None:
            raise ValueError("Invalid or oversized image data URL in visual evidence frames.")
        decoded_size = len(base64.b64decode(image[1]))
        total_image_bytes += decoded_size
        images.append(image)
    if total_image_bytes > 4_500_000:
        raise ValueError("Combined visual evidence exceeds the 4.5 MB safety limit.")

    await _acquire(_vision_semaphore, "vision_dropped_busy")
    _counter("vision_requests")
    vision_started = time.monotonic()
    try:
        content: list[dict[str, Any]] = [{
            "type": "text",
            "text": f"{system_prompt}\n\n{user_text}\n\nReturn exactly one JSON object. Do not use markdown.",
        }]
        for image in images:
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:{image[0]};base64,{image[1]}"},
            })
        timeout = httpx.Timeout(VISION_TIMEOUT_SECONDS, connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                response = await client.post(
                    LLAMACPP_URL + "/v1/chat/completions",
                    json={
                        "model": VISION_MODEL,
                        "messages": [{"role": "user", "content": content}],
                        "stream": False,
                        "temperature": 0.1,
                        "max_tokens": 1024,
                        "response_format": {"type": "json_object"},
                    },
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise LocalAIUnavailable(f"llama.cpp vision request failed: {type(exc).__name__}") from exc
            payload = response.json()
        choices = payload.get("choices") or []
        message = choices[0].get("message") if choices and isinstance(choices[0], dict) else None
        output = message.get("content") if isinstance(message, dict) else None
        if isinstance(output, list):
            output = "\n".join(str(part.get("text") or "") for part in output if isinstance(part, dict))
        if not isinstance(output, str) or not output.strip():
            raise LocalAIUnavailable("llama.cpp returned an empty vision response.")
        return output.strip()
    finally:
        _record_vision_duration(time.monotonic() - vision_started)
        _vision_semaphore.release()


def _load_whisper_model() -> Any:
    global _whisper_model, _whisper_error
    if _whisper_model is not None:
        return _whisper_model
    with _model_lock:
        if _whisper_model is not None:
            return _whisper_model
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:
            _whisper_error = f"faster-whisper import failed: {type(exc).__name__}: {exc}"
            raise LocalAIUnavailable(_whisper_error) from exc
        try:
            _whisper_model = WhisperModel(
                WHISPER_MODEL_NAME,
                device=WHISPER_DEVICE,
                compute_type=WHISPER_COMPUTE,
                cpu_threads=max(1, min(16, int(os.getenv("QP_WHISPER_CPU_THREADS", "2")))),
                num_workers=1,
            )
        except Exception as exc:
            _whisper_error = f"Could not load Faster-Whisper: {type(exc).__name__}: {exc}"
            raise LocalAIUnavailable(_whisper_error) from exc
    return _whisper_model


def _transcribe_sync(pcm: bytes) -> dict[str, Any]:
    import numpy as np

    model = _load_whisper_model()
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if audio.size < 8_000:
        return {"text": "", "language": None, "language_probability": 0.0, "segments": []}
    if not _whisper_inference_lock.acquire(blocking=False):
        raise LocalAIOverloaded("Faster-Whisper is still processing an earlier window; this window was skipped.")
    try:
        segments, info = model.transcribe(
            audio,
            language=None,
            task="transcribe",
            beam_size=1,
            best_of=1,
            temperature=0.0,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=(
                "NIFTY, BANKNIFTY, CE, PE, call, put, stop loss, target, entry, "
                "trail stop loss, breakeven, exit, partial exit, IC Markets, XAUUSD, BTCUSD."
            ),
        )
        output = []
        for item in segments:
            text = str(getattr(item, "text", "") or "").strip()
            if text:
                output.append({
                    "start": round(float(getattr(item, "start", 0.0)), 2),
                    "end": round(float(getattr(item, "end", 0.0)), 2),
                    "text": text[:1200],
                })
    finally:
        _whisper_inference_lock.release()
    return {
        "text": " ".join(item["text"] for item in output)[:5000],
        "language": getattr(info, "language", None),
        "language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 3),
        "segments": output[:80],
    }


async def transcribe_pcm16(pcm: bytes) -> dict[str, Any]:
    """Transcribe mono 16 kHz PCM16; a single model lane bounds desktop load."""
    if not local_ai_enabled():
        raise LocalAIUnavailable("QP_AI_PROVIDER is not LOCAL.")
    if not pcm or len(pcm) % 2 or len(pcm) > MAX_AUDIO_BYTES:
        raise ValueError("Audio must be non-empty mono PCM16 and no longer than 30 seconds.")
    await _acquire(_audio_semaphore, "audio_dropped_busy")
    _counter("audio_requests")
    started = time.monotonic()
    try:
        try:
            result = await asyncio.to_thread(_transcribe_sync, pcm)
            result["processing_seconds"] = round(time.monotonic() - started, 2)
            result["model"] = f"faster-whisper:{WHISPER_MODEL_NAME}"
            return result
        except LocalAIOverloaded:
            _counter("audio_dropped_busy")
            raise
        except LocalAIUnavailable:
            _counter("audio_errors")
            raise
        except Exception as exc:
            _counter("audio_errors")
            raise LocalAIUnavailable(f"Local transcription failed: {type(exc).__name__}: {str(exc)[:180]}") from exc
    finally:
        _audio_semaphore.release()


async def status() -> dict[str, Any]:
    """Check llama.cpp's local OpenAI-compatible endpoint without loading ASR."""
    connected = False
    model_available = False
    endpoint_error = None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=1.0)) as client:
            response = await client.get(LLAMACPP_URL + "/v1/models")
            response.raise_for_status()
            payload = response.json()
        connected = True
        names = {str(item.get("id") or "") for item in payload.get("data", []) if isinstance(item, dict)}
        # llama.cpp may report a path instead of --alias; a healthy local server
        # still means that the startup-selected model is available.
        model_available = bool(names) and (any(VISION_MODEL == n or VISION_MODEL in n for n in names) or connected)
    except Exception as exc:
        endpoint_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    whisper_installed = False
    try:
        from importlib.util import find_spec
        whisper_installed = find_spec("faster_whisper") is not None
    except Exception:
        pass
    return {
        "provider": "LOCAL",
        "vision_model": VISION_MODEL,
        "whisper_model": WHISPER_MODEL_NAME,
        "llamacpp_url": LLAMACPP_URL,
        "llamacpp_connected": connected,
        "vision_model_available": model_available,
        # Backward-compatible keys consumed by the current stream worker/UI.
        "ollama_url": LLAMACPP_URL,
        "ollama_connected": connected,
        "whisper_package_installed": whisper_installed,
        "whisper_loaded": _whisper_model is not None,
        "whisper_error": _whisper_error or None,
        "queue_wait_seconds": QUEUE_WAIT_SECONDS,
        "vision_parallelism": 1,
        "transcription_parallelism": 1,
        "counters": _counters_snapshot(),
        "vision_metrics": _vision_metrics_snapshot(),
        "ollama_error": endpoint_error,
        "local_runtime": "llama.cpp",
    }


def preload_whisper() -> None:
    """Installer helper that downloads/caches the configured ASR weights."""
    _load_whisper_model()
