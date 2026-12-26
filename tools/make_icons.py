"""Erzeugt die PNG-Icons für Webmanifest und Homescreen (pure Python, keine Abhängigkeiten).

Motiv (V0.1.1): Kompassnadel – dunkelgrünes, abgerundetes Quadrat mit
zweifarbiger Nadel (warmweiße Nord-, goldene Süd-Hälfte, auf Nordost
gedreht) und kleinem Nabe-Punkt. Ruhig, zeitlos, konsistent zur
Wortmarke und zum favicon.svg. 3x-Supersampling für weiche Kanten; der
maskable-Status nutzt die 80%-Safe-Zone.

Aufruf:  py tools/make_icons.py
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "app" / "static" / "icons"

BG = (36, 84, 67)      # #245443 dunkelgrün
FG = (250, 249, 246)   # #FAF9F6 warmweiß (Norderteil der Nadel)
GOLD = (195, 154, 87)  # #C39A57 Akzent (Süderteil der Nadel)

SIZES = {
    "icon-192.png": 192,
    "icon-512.png": 512,
    "icon-maskable-512.png": 512,
    "apple-touch-icon.png": 180,
}

SUPERSAMPLE = 3

# Nadelgeometrie in Einheiten von „size“ (Vergleich: favicon.svg, 64er-Raster):
# Spitze 8/64=0.125 vom Rand -> halbe Länge 24/64=0.375; halbe Breite 6.5/64.
NEEDLE_HALF_LENGTH = 0.375
NEEDLE_HALF_WIDTH = 6.5 / 64.0
NEEDLE_TILT = math.radians(45)  # Drehung auf Nordost
HUB_RADIUS = 3.4 / 64.0
HUB_DOT_RADIUS = 1.6 / 64.0


def _clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else (1.0 if value > 1.0 else value)


def _rounded_rect_coverage(x: float, y: float, size: float, radius: float) -> float:
    """Weiche Deckung (0..1) der abgerundeten Vollfläche."""
    dx = max(abs(x - size / 2) - (size / 2 - radius), 0.0)
    dy = max(abs(y - size / 2) - (size / 2 - radius), 0.0)
    dist = math.hypot(dx, dy)
    return _clamp01(radius - dist + 0.5)


def _needle_coverage(x: float, y: float, center: float, length: float, width: float) -> tuple[float, int]:
    """(Deckung, Farbe) der zweifarbigen Nadel an einer Bildschirmposition.

    Die Koordinaten werden um 45° zurückgedreht; im Nadel-Raum steht die
    Nadel senkrecht (Spitze oben/unten, Breite linear zur Mitte). Farbe:
    1 = Nord Hälfte (warmweiß), 0 = Süd Hälfte (gold), -1 = keine Nadel.
    """
    dx = x - center
    dy = y - center
    cos_t = math.cos(NEEDLE_TILT)
    sin_t = math.sin(NEEDLE_TILT)
    # Inverse Drehung (-45°): Nadel-Achse wird vertikal
    rx = dx * cos_t + dy * sin_t
    ry = -dx * sin_t + dy * cos_t
    # Kanten-Näherung: |rx| <= width * (1 - |ry|/length)
    edge = width * (1.0 - abs(ry) / length)
    if abs(ry) > length:
        return 0.0, -1
    # Gradient der Randfunktion ~ sqrt(1 + (width/length)^2)
    norm = math.sqrt(1.0 + (width / length) ** 2)
    cover = _clamp01((edge - abs(rx)) / norm + 0.5)
    if cover <= 0.0:
        return 0.0, -1
    return cover, (1 if ry < 0.0 else 0)


def _dot_coverage(x: float, y: float, center: float, radius: float) -> float:
    dist = math.hypot(x - center, y - center)
    return _clamp01(radius - dist + 0.5)


def _render(size: int, maskable: bool) -> bytes:
    """Rasterisiert das Motiv (Supersampling) und gibt RGBA-PNG-Bytes zurück."""
    scale = 0.8 if maskable else 1.0
    center = size / 2
    length = size * NEEDLE_HALF_LENGTH * scale
    width = size * NEEDLE_HALF_WIDTH * scale
    hub_r = size * HUB_RADIUS * scale
    dot_r = size * HUB_DOT_RADIUS * scale
    corner = size * 0.21
    motif_bound = length + 1  # Bounding-Box der Nadel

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
                    # Grundfarbe; Nadel und Nabe werden darüber gemalt
                    r, g, b = float(BG[0]), float(BG[1]), float(BG[2])
                    if abs(x - center) <= motif_bound and abs(y - center) <= motif_bound:
                        cover, half = _needle_coverage(x, y, center, length, width)
                        if cover > 0.0 and half >= 0:
                            target = FG if half == 1 else GOLD
                            r = target[0] * cover + r * (1 - cover)
                            g = target[1] * cover + g * (1 - cover)
                            b = target[2] * cover + b * (1 - cover)
                    hub = _dot_coverage(x, y, center, hub_r)
                    if hub > 0.0:
                        r = BG[0] * hub + r * (1 - hub)
                        g = BG[1] * hub + g * (1 - hub)
                        b = BG[2] * hub + b * (1 - hub)
                    dot = _dot_coverage(x, y, center, dot_r)
                    if dot > 0.0:
                        r = FG[0] * dot + r * (1 - dot)
                        g = FG[1] * dot + g * (1 - dot)
                        b = FG[2] * dot + b * (1 - dot)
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
            # Hinweis: r/g/b sind bereits 0–255-Werte – keine nochmalige
            # 255-Skalierung (sonst clippingt ALLES auf Weiß, vgl. BUG-008).
            out_r = int(round(min(255.0, max(0.0, r_sum * inv))))
            out_g = int(round(min(255.0, max(0.0, g_sum * inv))))
            out_b = int(round(min(255.0, max(0.0, b_sum * inv))))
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