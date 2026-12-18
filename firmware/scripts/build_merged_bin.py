#!/usr/bin/env python3
"""
EduBot AI — Xiaozhi-Style Merged Firmware Packager (ESP32-S3 N16R8, 16MB Flash)
================================================================================
Packages ESP-IDF build outputs into:
  1. `edubot-esp32s3-n16r8-v<VERSION>-merged.bin` -> Single-file USB / Web Flasher image (offset 0x0)
  2. `edubot-esp32s3-n16r8-v<VERSION>-app.bin`    -> Pure application binary for wireless Dual-OTA
  3. `edubot-esp32s3-n16r8-v<VERSION>-manifest.json` -> SHA-256 checksums & sizes

Usage:
  python firmware/scripts/build_merged_bin.py --build-dir firmware/build --version 1.0.0 --output-dir storage/ota_bins
  python firmware/scripts/build_merged_bin.py --dry-run --version 1.0.0
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

BOARD_PROFILE = "esp32s3-n16r8"
CHIP = "esp32s3"
FLASH_MODE = "qio"
FLASH_FREQ = "80m"
FLASH_SIZE = "16MB"

# Default ESP32-S3 N16R8 offsets matching firmware/partitions.csv
DEFAULT_FLASH_PARTS = [
    ("0x0", "bootloader/bootloader.bin"),
    ("0x8000", "partition_table/partition-table.bin"),
    ("0xf000", "ota_data_initial.bin"),
    ("0x20000", "edubot_firmware.bin"),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_flash_entries(build_dir: Path) -> tuple[list[tuple[str, Path]], Path]:
    """Reads ESP-IDF flasher_args.json if present; otherwise falls back to standard N16R8 offsets."""
    flasher_args_path = build_dir / "flasher_args.json"
    entries: list[tuple[str, Path]] = []
    app_bin: Path | None = None

    if flasher_args_path.exists():
        meta = json.loads(flasher_args_path.read_text(encoding="utf-8"))
        flash_files: dict[str, str] = meta.get("flash_files", {})
        for offset, rel_path in sorted(flash_files.items(), key=lambda kv: int(kv[0], 16)):
            full_path = build_dir / rel_path
            entries.append((offset, full_path))
            if offset.lower() in ("0x20000", "0x10000") or rel_path.endswith("edubot_firmware.bin"):
                app_bin = full_path
    else:
        for offset, rel_path in DEFAULT_FLASH_PARTS:
            full_path = build_dir / rel_path
            entries.append((offset, full_path))
            if offset == "0x20000":
                app_bin = full_path

    assert app_bin is not None
    return entries, app_bin


def build_esptool_command(
    entries: list[tuple[str, Path]],
    merged_out: Path,
) -> list[str]:
    esptool_exe = shutil.which("esptool.py") or shutil.which("esptool")
    base_cmd = [esptool_exe] if esptool_exe else [sys.executable, "-m", "esptool"]
    cmd = [
        *base_cmd,
        "--chip",
        CHIP,
        "merge_bin",
        "-o",
        str(merged_out),
        "--flash_mode",
        FLASH_MODE,
        "--flash_freq",
        FLASH_FREQ,
        "--flash_size",
        FLASH_SIZE,
    ]
    for offset, path in entries:
        cmd.extend([offset, str(path)])
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(description="Bundle EduBot ESP32-S3 N16R8 merged & OTA binaries")
    parser.add_argument("--build-dir", type=Path, default=Path("firmware/build"))
    parser.add_argument("--output-dir", type=Path, default=Path("storage/ota_bins"))
    parser.add_argument("--version", type=str, required=True, help="Semantic version e.g. 1.0.0")
    parser.add_argument("--dry-run", action="store_true", help="Validate command & offsets without running esptool")
    args = parser.parse_args()

    version = args.version.strip().lstrip("v")
    entries, app_bin = load_flash_entries(args.build_dir)

    merged_filename = f"edubot-{BOARD_PROFILE}-v{version}-merged.bin"
    app_filename = f"edubot-{BOARD_PROFILE}-v{version}-app.bin"
    manifest_filename = f"edubot-{BOARD_PROFILE}-v{version}-manifest.json"

    merged_out = args.output_dir / merged_filename
    app_out = args.output_dir / app_filename
    manifest_out = args.output_dir / manifest_filename
    cmd = build_esptool_command(entries, merged_out)

    if args.dry_run:
        print("[DRY-RUN] EduBot ESP32-S3 N16R8 Merged Binary Plan")
        print(f"  Board Profile : {BOARD_PROFILE} (Flash={FLASH_SIZE}, Mode={FLASH_MODE}, Freq={FLASH_FREQ})")
        print(f"  Version       : {version}")
        print(f"  Merged Output : {merged_out} (flash offset 0x0)")
        print(f"  OTA App Output: {app_out}")
        print("  Flash Segments:")
        for offset, path in entries:
            print(f"    {offset:<8} -> {path}")
        print(f"  Command       : {' '.join(cmd)}")
        return 0

    missing = [str(p) for _, p in entries if not p.exists()]
    if missing:
        print("ERROR: Missing ESP-IDF build artifacts (run `idf.py set-target esp32s3 && idf.py build` first):", file=sys.stderr)
        for m in missing:
            print(f"  - {m}", file=sys.stderr)
        return 1

    args.output_dir.mkdir(parents=True, exist_ok=True)
    print(f"[EduBot] Running: {' '.join(cmd)}")
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        print(f"ERROR: esptool merge_bin failed with exit code {proc.returncode}", file=sys.stderr)
        return proc.returncode

    shutil.copy2(app_bin, app_out)

    manifest = {
        "board_profile": BOARD_PROFILE,
        "chip_model": CHIP,
        "version": version,
        "flash_size": FLASH_SIZE,
        "merged": {
            "filename": merged_filename,
            "flash_offset": "0x0",
            "size_bytes": merged_out.stat().st_size,
            "checksum_sha256": sha256_file(merged_out),
        },
        "ota_app": {
            "filename": app_filename,
            "size_bytes": app_out.stat().st_size,
            "checksum_sha256": sha256_file(app_out),
        },
    }
    manifest_out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
