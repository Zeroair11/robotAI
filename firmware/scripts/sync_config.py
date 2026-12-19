#!/usr/bin/env python3
"""
EduBot AI — Unified Config Sync & Firmware Audit Tool.

Reads `config/system.config.yaml` (Single Source of Truth) and verifies or updates
the synced block inside `firmware/main/config/firmware_config.h`.
Also enforces:
  1. ZERO hardcoded `GPIO_NUM_*` anywhere in `firmware/main/` outside `firmware_config.h`
  2. ZERO forbidden ESP32-S3 N16R8 GPIOs (35-37, 26-32, 19-20, 43-44, 45-46)
  3. ZERO duplicate GPIO assignments
  4. 100% symbol validity for all `config::k*` references across `.h/.cc`
  5. 1:1 parity with `docs/hardware_wiring.md`, `CMakeLists.txt`, and `partitions.csv`

Usage:
    python firmware/scripts/sync_config.py --check
    python firmware/scripts/sync_config.py --write
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
YAML_PATH = REPO_ROOT / "config" / "system.config.yaml"
FW_CONFIG_PATH = REPO_ROOT / "firmware" / "main" / "config" / "firmware_config.h"
FW_MAIN_DIR = REPO_ROOT / "firmware" / "main"
WIRING_DOC_PATH = REPO_ROOT / "docs" / "hardware_wiring.md"
PARTITIONS_PATH = REPO_ROOT / "firmware" / "partitions.csv"
CMAKE_PATH = FW_MAIN_DIR / "CMakeLists.txt"

START_MARKER = "// <SYNC_FROM_SYSTEM_YAML_START>"
END_MARKER = "// <SYNC_FROM_SYSTEM_YAML_END>"

FORBIDDEN_N16R8_GPIOS = set(range(35, 38)) | set(range(26, 33)) | {19, 20, 43, 44, 45, 46}


def build_synced_block(cfg: dict) -> str:
    hw = cfg["hardware"]
    proto = cfg["protocol"]
    edu = cfg["education_defaults"]
    lines = [
        START_MARKER,
        f'inline constexpr const char* kBoardProfile = "{hw["board_profile"]}";',
        f'inline constexpr const char* kChipModel = "{hw["target_chip"]}";',
        f'inline constexpr int kFlashSizeMB = {int(hw["flash_size_mb"])};',
        f'inline constexpr int kPsramSizeMB = {int(hw["psram_size_mb"])};',
        "",
        f'inline constexpr int kProtocolVersion = {int(proto["version"])};',
        f'inline constexpr const char* kAudioFormat = "{proto["audio_format"]}";',
        f'inline constexpr int kSampleRateHz = {int(proto["sample_rate"])};',
        f'inline constexpr int kChannels = {int(proto["channels"])};',
        f'inline constexpr int kFrameDurationMs = {int(proto["frame_duration_ms"])};',
        f'inline constexpr int kOpusBitrateBps = {int(proto["opus_bitrate_bps"])};',
        f'inline constexpr int kYamlMaxVolumePercent = {int(edu["max_volume_percent"])};',
        f'inline constexpr int kDefaultVolumePercent = {int(edu["default_volume_percent"])};',
        f'inline constexpr uint32_t kTelemetryIntervalMs = {int(proto["heartbeat_interval_seconds"]) * 1000};',
        END_MARKER,
    ]
    return "\n".join(lines)


def sync_or_check_yaml(*, write: bool) -> list[str]:
    errors: list[str] = []
    cfg = yaml.safe_load(YAML_PATH.read_text(encoding="utf-8"))
    expected = build_synced_block(cfg)

    header_text = FW_CONFIG_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )
    match = pattern.search(header_text)
    if not match:
        return [f"Missing sync markers ({START_MARKER} ... {END_MARKER}) in {FW_CONFIG_PATH}"]

    current = match.group(0)
    if current != expected:
        if write:
            updated = pattern.sub(expected, header_text, count=1)
            FW_CONFIG_PATH.write_text(updated, encoding="utf-8")
            print(f"[sync_config] Updated {FW_CONFIG_PATH} from {YAML_PATH}")
        else:
            errors.append(
                "firmware_config.h is out of sync with config/system.config.yaml! "
                "Run `python firmware/scripts/sync_config.py --write` to update."
            )
    return errors


def audit_firmware() -> list[str]:
    errors: list[str] = []
    cfg_text = FW_CONFIG_PATH.read_text(encoding="utf-8")

    # 1. Ensure firmware/main/config/ has ONLY firmware_config.h
    config_headers = sorted(p.name for p in (FW_MAIN_DIR / "config").glob("*.h"))
    if config_headers != ["firmware_config.h"]:
        errors.append(f"Expected single header in firmware/main/config/, found: {config_headers}")

    # 2. Extract all 21 GPIO constants from firmware_config.h
    pins = re.findall(r"constexpr\s+gpio_num_t\s+(\w+)\s*=\s*GPIO_NUM_(\d+)\s*;", cfg_text)
    pin_map = {name: int(num) for name, num in pins}
    if len(pins) != 21:
        errors.append(f"Expected 21 GPIO constants in firmware_config.h, found {len(pins)}")

    used_nums = list(pin_map.values())
    if len(used_nums) != len(set(used_nums)):
        errors.append(f"Duplicate GPIO numbers detected in firmware_config.h: {pin_map}")

    bad_pins = set(used_nums) & FORBIDDEN_N16R8_GPIOS
    if bad_pins:
        errors.append(f"Forbidden ESP32-S3 N16R8 GPIO(s) used: {sorted(bad_pins)}")

    # 3. Verify ZERO hardcoded GPIO_NUM_* or legacy includes anywhere outside firmware_config.h
    defined_symbols = set(re.findall(r"\b(k[A-Z][A-Za-z0-9_]*)\b", cfg_text))
    for path in sorted(FW_MAIN_DIR.rglob("*")):
        if path.suffix not in (".h", ".cc", ".c") or path.resolve() == FW_CONFIG_PATH.resolve():
            continue
        txt = path.read_text(encoding="utf-8")
        rel = path.relative_to(REPO_ROOT).as_posix()

        if re.search(r"\bGPIO_NUM_\d+\b", txt):
            errors.append(f"Hardcoded GPIO_NUM_* found outside firmware_config.h in {rel}")
        if "board_config.h" in txt or "audio_config.h" in txt:
            errors.append(f"Legacy board_config.h / audio_config.h include remains in {rel}")
        for ref in re.findall(r"\bconfig::(k[A-Z][A-Za-z0-9_]*)\b", txt):
            if ref not in defined_symbols:
                errors.append(f"Undefined symbol config::{ref} referenced in {rel}")

    # 4. Verify docs/hardware_wiring.md matches every GPIO number
    wiring_txt = WIRING_DOC_PATH.read_text(encoding="utf-8")
    for name, num in pin_map.items():
        if f"GPIO {num}" not in wiring_txt:
            errors.append(f"Pin {name} (GPIO {num}) missing from docs/hardware_wiring.md")

    # 5. Verify CMakeLists.txt lists every .cc file 1:1
    cmake_txt = CMAKE_PATH.read_text(encoding="utf-8")
    cc_files = sorted(p.relative_to(FW_MAIN_DIR).as_posix() for p in FW_MAIN_DIR.rglob("*.cc"))
    for f in cc_files:
        if f not in cmake_txt:
            errors.append(f"Source file {f} missing from firmware/main/CMakeLists.txt")

    # 6. Verify 16MB Dual OTA partition table bounds
    end = 0
    with PARTITIONS_PATH.open(encoding="utf-8") as fh:
        for row in csv.reader(fh):
            if not row or row[0].strip().startswith("#"):
                continue
            off = int(row[3].strip(), 16)
            sz = int(row[4].strip(), 16)
            if off < end:
                errors.append(f"Partition overlap at {row[0]}")
            end = off + sz
    if end > 16 * 1024 * 1024:
        errors.append(f"Partitions exceed 16MB Flash: {end} bytes")

    if not errors:
        print(
            f"[sync_config] PASS — Single config header verified "
            f"(21/21 safe GPIOs, 0 hardcoded GPIOs, 0 forbidden/dup, "
            f"{len(cc_files)} C++ files, 100% YAML & wiring doc parity, {end / (1024 * 1024):.2f}MB/16MB)."
        )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync & audit EduBot AI firmware_config.h")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Verify sync without modifying files (default)")
    group.add_argument("--write", action="store_true", help="Update firmware_config.h from system.config.yaml")
    args = parser.parse_args()

    errs = sync_or_check_yaml(write=args.write)
    errs.extend(audit_firmware())
    if errs:
        for e in errs:
            print(f"[sync_config] ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
