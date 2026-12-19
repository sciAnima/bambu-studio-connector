"""Write the 20 mm calibration cube used by the bundled demo recipe and the self-test.

    py dev/make_cube.py [size_mm] [out.stl]
"""
import struct
import sys
from pathlib import Path

size = float(sys.argv[1]) if len(sys.argv) > 1 else 20.0
out = Path(sys.argv[2]) if len(sys.argv) > 2 else \
    Path(__file__).resolve().parent.parent / "bambu-studio" / "models" / "calibration_cube_20mm.stl"
s = size
v = [(0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0), (0, 0, s), (s, 0, s), (s, s, s), (0, s, s)]
faces = [  # outward normals, counter-clockwise
    ((0, 0, -1), (0, 2, 1)), ((0, 0, -1), (0, 3, 2)),
    ((0, 0, 1), (4, 5, 6)), ((0, 0, 1), (4, 6, 7)),
    ((0, -1, 0), (0, 1, 5)), ((0, -1, 0), (0, 5, 4)),
    ((1, 0, 0), (1, 2, 6)), ((1, 0, 0), (1, 6, 5)),
    ((0, 1, 0), (2, 3, 7)), ((0, 1, 0), (2, 7, 6)),
    ((-1, 0, 0), (3, 0, 4)), ((-1, 0, 0), (3, 4, 7)),
]
data = bytearray(b"20 mm calibration cube - bambu-studio-connector".ljust(80, b" "))
data += struct.pack("<I", len(faces))
for n, (a, b, c) in faces:
    data += struct.pack("<12fH", *n, *v[a], *v[b], *v[c], 0)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(bytes(data))
print(out, len(data), "bytes")
