"""Erzeugt die PNG-Icons für Webmanifest und Homescreen (pure Python, keine Abhängigkeiten).

Motiv: dunkelgrünes, abgerundetes Quadrat mit warmweißem Kompass-Ring und
Kernpunkt – ruhig, zeitlos, konsistent zur Wortmarke. 3x-Supersampling für
weiche Kanten; der maskable-Status nutzt die 80%-Safe-Zone.

Aufruf:  py tools/make_icons.py
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "app" / "static" / "icons"

BG = (36, 84, 67)     # #245443 dunkelgrün
FG = (250, 249, 246)  # #FAF9F6 warmweiß

SIZES = {
    "icon-192.png": 192,
    "icon-512.png": 512,
    "icon-maskable-512.png": 512,
    "apple-touch-icon.png": 180,
}

SUPERSAMPLE = 3


def _clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else (1.0 if value > 1.0 else value)


def _rounded_rect_coverage(x: float, y: float, size: float, radius: float) -> float:
    """Weiche Deckung (0..1) der abgerundeten Vollfläche."""
    dx = max(abs(x - size / 2) - (size / 2 - radius), 0.0)
    dy = max(abs(y - size / 2) - (size / 2 - radius), 0.0)
    dist = math.hypot(dx, dy)
    return _clamp01(radius - dist + 0.5)


def _ring_coverage(x: float, y: float, center: float, mid_r: float, thickness: float) -> float:
    dist = math.hypot(x - center, y - center)
    half = thickness / 2
    return _clamp01(half - abs(dist - mid_r) + 0.5)


def _dot_coverage(x: float, y: float, center: float, radius: float) -> float:
    dist = math.hypot(x - center, y - center)
    return _clamp01(radius - dist + 0.5)


def _render(size: int, maskable: bool) -> bytes:
    """Rasterisiert das Motiv (Supersampling) und gibt RGBA-PNG-Bytes zurück."""
    scale = 0.8 if maskable else 1.0
    center = size / 2
    mid_r = size * 0.27 * scale
    thickness = size * 0.075 * scale
    dot_r = size * 0.055 * scale
    corner = size * 0.21
    motif_bound = mid_r + thickness / 2 + 1  # Bounding-Box für Ring/Punkt

    sup = SUPERSAMPLE
    step = 1.0 / sup
    rows: list[bytes] = []
    for py in range(size):
        row = bytearray(size * 4)
        for px in range(size):
            r_sum = g_sum = b_sum = a_sum = 0.0
            for sy in range(sup):
                y = py + (sy + 0.5) * step
                for sx in range(sup):
                    x = px + (sx + 0.5) * step
                    alpha = _rounded_rect_coverage(x, y, size, corner)
                    if alpha <= 0.0:
                        continue
                    fg = 0.0
                    if abs(x - center) <= motif_bound and abs(y - center) <= motif_bound:
                        fg = max(
                            _ring_coverage(x, y, center, mid_r, thickness),
                            _dot_coverage(x, y, center, dot_r),
                        )
                    # Gerade Kanäle: Motiv (FG) über Grund (BG), Gesamt-Alpha = Fläche
                    r = FG[0] * fg + BG[0] * (1 - fg)
                    g = FG[1] * fg + BG[1] * (1 - fg)
                    b = FG[2] * fg + BG[2] * (1 - fg)
                    # Premultielt akkumulieren, am Ende unpremultielsen
                    r_sum += r * alpha
                    g_sum += g * alpha
                    b_sum += b * alpha
                    a_sum += alpha
            if a_sum <= 0.0:
                offset = px * 4
                row[offset:offset + 4] = b"\x00\x00\x00\x00"
                continue
            inv = 1.0 / a_sum
            out_r = int(round(min(255.0, max(0.0, r_sum * inv * 255.0))))
            out_g = int(round(min(255.0, max(0.0, g_sum * inv * 255.0))))
            out_b = int(round(min(255.0, max(0.0, b_sum * inv * 255.0))))
            # Alpha = Mittel der Subpixel-Deckungsgrade (0..255)
            out_a = int(round(min(255.0, max(0.0, (a_sum / (sup * sup)) * 255.0))))
            offset = px * 4
            row[offset] = out_r
            row[offset + 1] = out_g
            row[offset + 2] = out_b
            row[offset + 3] = out_a
        rows.append(bytes(row))
    return _png(size, size, rows)


def _png(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + row for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, size in SIZES.items():
        maskable = "maskable" in name
        data = _render(size, maskable)
        path = OUT_DIR / name
        path.write_bytes(data)
        print(f"erzeugt: {path.relative_to(BASE_DIR)} ({size}x{size}, {len(data)} Bytes)")


if __name__ == "__main__":
    main()
