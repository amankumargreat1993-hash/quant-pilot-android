#!/usr/bin/env python3
"""Resumable, integrity-checked download of the official Qwen3-VL GGUF bundle."""
from __future__ import annotations
import argparse
import importlib
import sys
import time
from pathlib import Path
from typing import Any

REPO_ID = "Qwen/Qwen3-VL-2B-Instruct-GGUF"
FILES = {
    "Qwen3VL-2B-Instruct-Q4_K_M.gguf": 800_000_000,
    "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf": 300_000_000,
}


def expected_file_size(api: Any, filename: str) -> int | None:
    try:
        info = api.model_info(REPO_ID, revision="main", files_metadata=True)
        for item in info.siblings or []:
            if item.rfilename == filename:
                size = getattr(item, "size", None)
                if size:
                    return int(size)
                lfs = getattr(item, "lfs", None)
                if isinstance(lfs, dict) and lfs.get("size"):
                    return int(lfs["size"])
                if lfs is not None and getattr(lfs, "size", None):
                    return int(lfs.size)
    except Exception:
        return None
    return None


def validate_gguf(path: Path, minimum_size: int, expected_size: int | None = None) -> None:
    if not path.is_file():
        raise RuntimeError(f"Downloader did not create {path.name}.")
    size = path.stat().st_size
    if size < minimum_size:
        raise RuntimeError(f"{path.name} is only {size:,} bytes; at least {minimum_size:,} are required.")
    if expected_size and size != expected_size:
        raise RuntimeError(f"{path.name} size mismatch: local file has {size:,} bytes but metadata reports {expected_size:,} bytes.")
    with path.open("rb") as stream:
        magic = stream.read(4)
    if magic != b"GGUF":
        raise RuntimeError(f"{path.name} failed GGUF header validation; the download may be an HTML error or corrupt file.")


def download_models(destination: Path, *, hf_api: Any = None, hub_download: Any = None, sleep=time.sleep) -> list[Path]:
    try:
        hub = importlib.import_module("huggingface_hub")
        HfApi = hub.HfApi
        hf_hub_download = hub.hf_hub_download
    except Exception as exc:
        raise RuntimeError("huggingface_hub is missing; install it before downloading the model bundle.") from exc
    api = hf_api if hf_api is not None else HfApi()
    downloader = hub_download if hub_download is not None else hf_hub_download
    destination.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for filename, minimum in FILES.items():
        expected = expected_file_size(api, filename)
        last_error: Exception | None = None
        force_refresh = False
        for attempt in range(1, 5):
            try:
                # First use the Hub's resumable cache. If a completed path fails
                # the GGUF/size integrity checks, the next attempt explicitly
                # forces a fresh fetch rather than repeatedly reusing a bad file.
                try:
                    downloaded = downloader(repo_id=REPO_ID, filename=filename, revision="main",
                                             local_dir=str(destination), force_download=force_refresh)
                except TypeError as signature_error:
                    if "force_download" not in str(signature_error):
                        raise
                    downloaded = downloader(repo_id=REPO_ID, filename=filename, revision="main",
                                             local_dir=str(destination))
                path = Path(downloaded)
                try:
                    validate_gguf(path, minimum, expected)
                except Exception:
                    force_refresh = True
                    raise
                outputs.append(path)
                print(f"VERIFIED {filename}: {path.stat().st_size:,} bytes")
                break
            except Exception as exc:
                last_error = exc
                if attempt < 4:
                    delay = min(30, 3 * (2 ** (attempt - 1)))
                    mode = "fresh download requested" if force_refresh else "resumable cache retained"
                    print(f"Attempt {attempt}/4 failed for {filename}: {type(exc).__name__}: {exc}", file=sys.stderr)
                    print(f"Retrying in {delay}s ({mode}).", file=sys.stderr)
                    sleep(delay)
        else:
            raise RuntimeError(f"Could not verify {filename} after four resumable attempts. Partial cache preserved. Last error: {last_error}") from last_error
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    try:
        files = download_models(args.destination)
        for path in files:
            print(f"QWEN_OK {path}")
        return 0
    except Exception as exc:
        print(f"Qwen download/verification failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
