"""
Download the official Silero VAD v5 ONNX model into `backend/models/silero_vad.onnx`.

Usage:
    python scripts/download_silero_vad.py
    python scripts/download_silero_vad.py --allow-offline   # Exit 0 on network error (Docker build safe)
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

MODEL_URLS = [
    "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
    "https://cdn.jsdelivr.net/gh/snakers4/silero-vad@master/src/silero_vad/data/silero_vad.onnx",
]

MIN_EXPECTED_BYTES = 1_000_000  # Official Silero VAD v5 ONNX is ~2.2 MB


def default_model_path() -> Path:
    return Path(__file__).resolve().parents[1] / "models" / "silero_vad.onnx"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_model(dest: Path, *, force: bool = False, timeout: float = 30.0) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force and dest.stat().st_size >= MIN_EXPECTED_BYTES:
        print(
            f"[silero-vad] Model already exists: {dest} "
            f"({dest.stat().st_size:,} bytes, sha256={sha256_file(dest)[:16]}...)"
        )
        return True

    tmp_path = dest.with_suffix(".onnx.part")
    last_error: Exception | None = None

    for url in MODEL_URLS:
        try:
            print(f"[silero-vad] Downloading from {url} ...")
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "EduBot-AI/1.0 (Silero-VAD-Fetcher)"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp, tmp_path.open("wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)

            size = tmp_path.stat().st_size
            if size < MIN_EXPECTED_BYTES:
                raise RuntimeError(f"Downloaded file too small ({size} bytes)")

            tmp_path.replace(dest)
            print(
                f"[silero-vad] Saved {dest} ({size:,} bytes, sha256={sha256_file(dest)[:16]}...)"
            )
            return True
        except Exception as exc:
            last_error = exc
            print(f"[silero-vad] Mirror failed ({url}): {exc}", file=sys.stderr)
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    print(
        f"[silero-vad] Unable to download silero_vad.onnx ({last_error}). "
        "SileroVADDetector will automatically fall back to calibrated RMS+ZCR VAD.",
        file=sys.stderr,
    )
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Download Silero VAD ONNX model for EduBot AI")
    parser.add_argument("--output", type=Path, default=default_model_path())
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--allow-offline",
        action="store_true",
        help="Return exit code 0 even when offline so Docker builds still succeed with RMS+ZCR fallback.",
    )
    args = parser.parse_args()

    ok = download_model(args.output, force=args.force)
    if ok or args.allow_offline:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
