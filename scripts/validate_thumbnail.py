#!/usr/bin/env python3
"""Validate thumbnail files: dimensions 1280x720, size <2MB, allowed format."""

from __future__ import annotations

import argparse
import os
import struct
from pathlib import Path
from typing import Iterable, Tuple

MAX_SIZE_BYTES = 2 * 1024 * 1024
ALLOWED_EXT = {".png", ".jpg", ".jpeg"}
EXPECTED_DIMENSIONS = (1280, 720)


def parse_png_dimensions(path: Path) -> Tuple[int, int]:
    with path.open("rb") as f:
        sig = f.read(8)
        if sig != b"\x89PNG\r\n\x1a\n":
            raise ValueError("Not a PNG file")
        chunk_len = f.read(4)
        chunk_type = f.read(4)
        if len(chunk_len) < 4 or chunk_type != b"IHDR":
            raise ValueError("Invalid PNG header")
        ihdr = f.read(8)
        width, height = struct.unpack(">II", ihdr)
    return width, height


def parse_jpeg_dimensions(path: Path) -> Tuple[int, int]:
    with path.open("rb") as f:
        data = f.read()

    if len(data) < 4 or data[0:2] != b"\xFF\xD8":
        raise ValueError("Not a JPEG file")

    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue

        while i < len(data) and data[i] == 0xFF:
            i += 1
        if i >= len(data):
            break

        marker = data[i]
        i += 1

        if marker in (0xD8, 0xD9):
            continue

        if i + 1 >= len(data):
            break
        segment_length = (data[i] << 8) + data[i + 1]
        if segment_length < 2:
            raise ValueError("Invalid JPEG segment")

        if marker in {
            0xC0,
            0xC1,
            0xC2,
            0xC3,
            0xC5,
            0xC6,
            0xC7,
            0xC9,
            0xCA,
            0xCB,
            0xCD,
            0xCE,
            0xCF,
        }:
            if i + 7 >= len(data):
                break
            height = (data[i + 3] << 8) + data[i + 4]
            width = (data[i + 5] << 8) + data[i + 6]
            return width, height

        i += segment_length

    raise ValueError("SOF marker not found in JPEG")


def get_dimensions(path: Path) -> Tuple[int, int]:
    ext = path.suffix.lower()
    if ext == ".png":
        return parse_png_dimensions(path)
    if ext in {".jpg", ".jpeg"}:
        return parse_jpeg_dimensions(path)
    raise ValueError(f"Unsupported extension: {ext}")


def iter_images(target: Path) -> Iterable[Path]:
    if target.is_file():
        if target.suffix.lower() in ALLOWED_EXT:
            yield target
        return

    for ext in ALLOWED_EXT:
        yield from target.rglob(f"*{ext}")


def validate(path: Path) -> Tuple[bool, list[str]]:
    errors: list[str] = []

    if path.suffix.lower() not in ALLOWED_EXT:
        errors.append("unsupported format")
        return False, errors

    size = path.stat().st_size
    if size >= MAX_SIZE_BYTES:
        errors.append(f"file too large: {size} bytes")

    try:
        width, height = get_dimensions(path)
    except Exception as exc:
        errors.append(f"cannot read dimensions: {exc}")
        return False, errors

    if (width, height) != EXPECTED_DIMENSIONS:
        errors.append(f"invalid dimensions: {width}x{height}, expected 1280x720")

    return len(errors) == 0, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate YouTube thumbnail files")
    parser.add_argument("target", type=Path, help="Image file or directory")
    args = parser.parse_args()

    if not args.target.exists():
        print(f"ERROR: target not found: {args.target}")
        return 2

    files = list(iter_images(args.target))
    if not files:
        print("No image files found (.png/.jpg/.jpeg)")
        return 1

    failed = 0
    for file_path in sorted(files):
        ok, errors = validate(file_path)
        if ok:
            print(f"PASS {file_path}")
        else:
            failed += 1
            print(f"FAIL {file_path}")
            for err in errors:
                print(f"  - {err}")

    print(f"\nSummary: {len(files) - failed} passed, {failed} failed, total {len(files)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
