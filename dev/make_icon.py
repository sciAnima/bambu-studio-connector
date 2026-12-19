"""Draw the plugin icon (512 x 512 PNG): a print nozzle laying down layers of a part.

    py dev/make_icon.py [out.png]

Standard library only, so it needs no image package.
"""
import struct
import sys
import zlib
from pathlib import Path

N = 512
out = Path(sys.argv[1]) if len(sys.argv) > 1 else \
    Path(__file__).resolve().parent.parent / "bambu-studio" / ".claude-plugin" / "icon.png"

BG = (24, 32, 44)
LAYERS = [(0, 174, 130), (22, 196, 150), (60, 214, 170), (110, 228, 192)]
NOZZLE = (236, 240, 245)
TIP = (255, 140, 66)


def inside_round_rect(x, y, x0, y0, x1, y1, r):
    if x < x0 or x >= x1 or y < y0 or y >= y1:
        return False
    cx = min(max(x, x0 + r), x1 - r - 1)
    cy = min(max(y, y0 + r), y1 - r - 1)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def pixel(x, y):
    # background: rounded square filling the canvas
    if not inside_round_rect(x, y, 0, 0, N, N, 96):
        return (0, 0, 0, 0)
    # four printed layers, the top one shorter (still being printed)
    base_y, h, gap = 404, 34, 6
    for i, col in enumerate(LAYERS):
        y1 = base_y - i * (h + gap)
        x1 = 412 if i < 3 else 300
        if inside_round_rect(x, y, 100, y1 - h, x1, y1, 14):
            return col + (255,)
    # nozzle: block, then a cone down to the tip just above the top layer
    if inside_round_rect(x, y, 240, 92, 360, 176, 16):
        return NOZZLE + (255,)
    top_layer_top = base_y - 3 * (h + gap) - h
    if 176 <= y < top_layer_top - 14:
        half = 44 - (y - 176) * 30 / (top_layer_top - 14 - 176)
        if abs(x - 300) <= half:
            return NOZZLE + (255,)
    if top_layer_top - 14 <= y < top_layer_top - 2 and abs(x - 300) <= 12:
        return TIP + (255,)
    return BG + (255,)


rows = bytearray()
for y in range(N):
    rows.append(0)
    for x in range(N):
        rows.extend(pixel(x, y))


def chunk(kind, data):
    c = kind + data
    return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)


png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", N, N, 8, 6, 0, 0, 0)) \
    + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(png)
print(out, len(png), "bytes")
