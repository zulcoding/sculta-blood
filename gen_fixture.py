#!/usr/bin/env python3
"""Synthetic spreader-like fixture: open-frame beams, named parts, ~40ft.

Independent of Dot's unverified ZIP. Proportions follow the claimed frame
(12.19 x 2.44 x 1.12 m) only as rough scale; geometry is invented boxes.
Output: OBJ subset (v / o / f), Y-up, X long, Z width, metres.
"""
import sys

parts = []  # (name, center, size)

def beam(name, cx, cy, cz, sx, sy, sz):
    parts.append((name, (cx, cy, cz), (sx, sy, sz)))

# main longitudinal beams
beam("beam_main_left", 0, 0.85, -1.05, 12.19, 0.45, 0.30)
beam("beam_main_right", 0, 0.85, 1.05, 12.19, 0.45, 0.30)
# end beams
beam("beam_end_front", 5.95, 0.85, 0, 0.30, 0.45, 2.44)
beam("beam_end_rear", -5.95, 0.85, 0, 0.30, 0.45, 2.44)
# crossmembers
for i, x in enumerate([-4.5, -3.0, -1.5, 0.0, 1.5, 3.0, 4.5]):
    beam(f"crossmember_{i}", x, 0.80, 0, 0.22, 0.32, 1.85)
# twistlock housings at corners
for sx, xn in [(1, "front"), (-1, "rear")]:
    for sz, zn in [(1, "right"), (-1, "left")]:
        beam(f"twistlock_{xn}_{zn}", sx * 5.85, 0.25, sz * 1.13, 0.42, 0.50, 0.30)
        beam(f"flipper_{xn}_{zn}", sx * 5.85, -0.10, sz * 1.42, 0.50, 0.55, 0.28)
# cable reel / motor boxes + actuators
beam("motor_box", 0, 1.25, 0, 1.60, 0.35, 1.10)
beam("actuator_left", -2.30, 1.05, -0.57, 1.10, 0.28, 0.28)
beam("actuator_right", 2.30, 1.05, 0.57, 1.10, 0.28, 0.28)
beam("guide_post_front", 5.60, 1.30, 0, 0.25, 0.60, 0.25)
beam("guide_post_rear", -5.60, 1.30, 0, 0.25, 0.60, 0.25)

FACES = [  # outward-wound tris; corner index bits: x=4, y=2, z=1
    (0, 1, 3), (0, 3, 2),  # -x
    (4, 6, 7), (4, 7, 5),  # +x
    (0, 4, 5), (0, 5, 1),  # -y
    (2, 3, 7), (2, 7, 6),  # +y
    (0, 2, 6), (0, 6, 4),  # -z
    (1, 5, 7), (1, 7, 3),  # +z
]

out = ["# sculta-blood synthetic spreader fixture (invented geometry)"]
vbase = 0
for name, (cx, cy, cz), (sx, sy, sz) in parts:
    corners = []
    for dx in (-0.5, 0.5):
        for dy in (-0.5, 0.5):
            for dz in (-0.5, 0.5):
                corners.append((cx + dx * sx, cy + dy * sy, cz + dz * sz))
    # reorder to (x,y,z) binary index: idx = xi*4+yi*2+zi is what loop gives
    out.append(f"o {name}")
    for x, y, z in corners:
        out.append(f"v {x:.4f} {y:.4f} {z:.4f}")
    for a, b, c in FACES:
        out.append(f"f {vbase+a+1} {vbase+b+1} {vbase+c+1}")
    vbase += 8

path = sys.argv[1] if len(sys.argv) > 1 else "fixture_spreader.obj"
with open(path, "w") as fh:
    fh.write("\n".join(out) + "\n")
print(f"{path}: {len(parts)} parts, {vbase} verts, {len(parts)*12} tris")
