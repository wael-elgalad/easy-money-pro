#!/usr/bin/env python3
"""
Generate PWA launcher icons (public/icons/icon-192.png and icon-512.png)
using only the Python standard library — no PIL / no external deps.

Run this once after cloning if the binary icon files are missing:
    python3 scripts/gen_icons.py

Design: rounded dark square with a gold coin/disc in the center,
matching the Easy Money Pro dark trading theme.
"""
import os
import struct
import zlib


def png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def make_icon(size: int, path: str) -> None:
    bg = (13, 17, 23)      # near-black navy background
    fg = (212, 175, 55)    # gold disc
    ring = (240, 205, 110) # lighter gold ring

    cx = cy = size / 2.0
    disc_r = size * 0.34
    ring_r = size * 0.38
    corner_r = size * 0.18  # rounded-corner radius

    rows = []
    for y in range(size):
        row = bytearray(b"\x00")  # PNG filter type 0 for this scanline
        for x in range(size):
            dx = min(x, size - 1 - x)
            dy = min(y, size - 1 - y)
            # rounded-rectangle mask (transparent outside)
            inside = True
            if dx < corner_r and dy < corner_r:
                cdx = corner_r - dx
                cdy = corner_r - dy
                inside = cdx * cdx + cdy * cdy <= corner_r * corner_r

            if not inside:
                row += b"\x00\x00\x00\x00"  # fully transparent
                continue

            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if d <= disc_r:
                c = fg
            elif d <= ring_r:
                c = ring
            else:
                c = bg
            row += bytes(c) + b"\xff"

        rows.append(bytes(row))

    raw = b"".join(rows)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    png = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", zlib.compress(raw, 9))
        + png_chunk(b"IEND", b"")
    )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    print(f"wrote {path} ({len(png)} bytes)")


def main() -> None:
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    icons_dir = os.path.join(repo_root, "public", "icons")
    for size in (192, 512):
        make_icon(size, os.path.join(icons_dir, f"icon-{size}.png"))


if __name__ == "__main__":
    main()
