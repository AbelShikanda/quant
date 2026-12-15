"""Generate deterministic PNG icons for the local Quantment PWA (stdlib only).

Run:  python tools/generate_pwa_icons.py
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[1] / "goldbot" / "web"


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def _png(size: int, path: Path, *, maskable: bool = False) -> None:
    cx = cy = size / 2.0
    outer = 0.34 if maskable else 0.42
    core = 0.19 if maskable else 0.25
    highlight_radius = 0.045 if maskable else 0.06
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # filter type: None
        for x in range(size):
            dx = x - cx
            dy = y - cy
            radius = math.hypot(dx, dy)
            glow = max(0.0, 1.0 - radius / (size * 0.68))
            red = 5 + int(10 * glow)
            green = 7 + int(16 * glow)
            blue = 12 + int(24 * glow)
            if size * outer <= radius <= size * (outer + 0.026):
                red, green, blue = 246, 196, 83
            elif size * (outer + 0.026) < radius <= size * (outer + 0.034):
                red, green, blue = 92, 66, 20
            if radius <= size * core:
                u = radius / (size * core)
                red = min(255, int(168 * (1.0 - u) + 34 * u + 42 * (1.0 - u)))
                green = min(255, int(85 * (1.0 - u) + 211 * u + 30 * (1.0 - u)))
                blue = min(255, int(247 * (1.0 - u) + 238 * u + 20 * (1.0 - u)))
            if math.hypot(x - size * 0.43, y - size * 0.38) <= size * highlight_radius:
                red = green = blue = 255
            rows.extend((red, green, blue))
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    print(f"wrote {path} ({size}x{size}, {len(png)} bytes)")


def main() -> int:
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    _png(192, WEB_DIR / "icon-192.png")
    _png(512, WEB_DIR / "icon-512.png")
    _png(512, WEB_DIR / "icon-512-maskable.png", maskable=True)
    _png(180, WEB_DIR / "apple-touch-icon.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
