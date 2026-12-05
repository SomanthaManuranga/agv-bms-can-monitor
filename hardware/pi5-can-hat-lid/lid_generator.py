"""
Custom lid for the official Raspberry Pi 5 case (red/white) with the Waveshare
RS485 CAN HAT mounted on top. MDA Topic 1, Team AGV-AVBD1.

The lid is a cap that slides OVER the outside of the white top part of the
case (where the original lid sat). An inner ledge rests on the top rim, so the
cap always sits at the same height. It has a slot for the CAN cable and vent
slots for the case fan. No screws, no clips.

Case size: from the official Raspberry Pi 5 case product brief (Oct 2023):
98.5 x 70.3 x 33 mm ("dimensions may be subject to change"). Because printed
parts and real cases vary, print the FIT TEST RINGS first and choose the fit.

Run:   python lid_generator.py        -> writes the STL files into ./stl
Needs: pip install manifold3d numpy  (matplotlib optional, for preview images)
"""
import math
import struct
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, JoinType, Manifold

OUT = Path(__file__).resolve().parent / "stl"

# ---------------------------------------------------------------- parameters (mm)
CASE_L = 98.5          # outer length of the case top (official product brief)
CASE_W = 70.3          # outer width of the case top (official product brief)
FITS = {"tight": 0.2, "normal": 0.4, "loose": 0.6}   # gap per side between cap and case

WALL = 2.0             # side wall thickness of the cap
TOP = 2.0              # top plate thickness
SKIRT = 6.0            # how far the cap reaches down over the outside of the case
LEDGE = 2.0            # inner ledge that rests on the case's top rim (how far it reaches inward)
LEDGE_T = 1.5          # thickness of that ledge
INNER_R = 2.0          # inner corner radius (small, so it cannot hit the case's rounded corners)

HEIGHTS = {            # free space above the case rim, inside the cap
    "compact": 24.0,   # HAT + stacking header pins + screw terminal
    "tall": 36.0,      # also room for jumper plugs / wires on the pins
}

CABLE_SLOT_W = 14.0    # slot for the CAN cable (centre of one short wall)
CABLE_SLOT_ABOVE_RIM = 12.0   # how high the slot reaches above the rim

VENT_W = 2.4           # vent slots in the top plate
VENT_LEN = 44.0
VENT_PITCH = 6.0
VENT_COUNT = 7

RING_ABOVE_LEDGE = 1.5 # fit test ring: height above the ledge


# --------------------------------------------------------------------- helpers
def rounded_rect(length, width, radius):
    """2D rounded rectangle centred on the origin."""
    radius = max(min(radius, length / 2 - 0.01, width / 2 - 0.01), 0.01)
    core = CrossSection.square([length - 2 * radius, width - 2 * radius], center=True)
    return core.offset(radius, JoinType.Round, circular_segments=48)


def prism(section, z0, z1):
    return section.extrude(z1 - z0).translate([0, 0, z0])


def box(x0, x1, y0, y1, z0, z1):
    return Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def make_lid(clearance, headroom):
    """Cap modelled the right way up: z = 0 is the bottom edge of the skirt,
    the rim of the case is at z = SKIRT, the top plate is at the top."""
    in_l, in_w = CASE_L + 2 * clearance, CASE_W + 2 * clearance
    out_l, out_w = in_l + 2 * WALL, in_w + 2 * WALL
    height = SKIRT + headroom + TOP

    shell = prism(rounded_rect(out_l, out_w, INNER_R + WALL), 0, height)
    skirt_cavity = prism(rounded_rect(in_l, in_w, INNER_R), -1, SKIRT)
    # Ledge: a thin inward flange at rim height, then a 45° slope back out to the
    # normal 2 mm wall - so the lid prints upside down without supports.
    inset = clearance + LEDGE
    narrow_l, narrow_w = in_l - 2 * inset, in_w - 2 * inset
    flange = prism(rounded_rect(narrow_l, narrow_w, INNER_R), SKIRT - 0.01, SKIRT + LEDGE_T + 0.01)
    slope = (rounded_rect(narrow_l, narrow_w, INNER_R)
             .extrude(inset, scale_top=(in_l / narrow_l, in_w / narrow_w))
             .translate([0, 0, SKIRT + LEDGE_T]))
    upper_cavity = prism(rounded_rect(in_l, in_w, INNER_R), SKIRT + LEDGE_T + inset - 0.01, SKIRT + headroom)
    lid = shell - skirt_cavity - flange - slope - upper_cavity

    # cable slot: open at the bottom, centred on the +X short wall
    slot = box(in_l / 2 - LEDGE - 1, out_l / 2 + 1, -CABLE_SLOT_W / 2, CABLE_SLOT_W / 2,
               -1, SKIRT + CABLE_SLOT_ABOVE_RIM)
    lid = lid - slot

    # vent slots through the top plate (rounded ends)
    vent = (CrossSection.square([VENT_LEN - VENT_W, VENT_W], center=True)
            .offset(VENT_W / 2 - 0.01, JoinType.Round, circular_segments=24))
    first = -(VENT_COUNT - 1) / 2 * VENT_PITCH
    for i in range(VENT_COUNT):
        lid = lid - prism(vent.rotate(90).translate([first + i * VENT_PITCH, 0]), height - TOP - 1, height + 1)
    return lid, height


def make_test_ring(clearance, marks):
    """Thin ring with the same skirt + ledge as the lid. `marks` small notches identify it."""
    in_l, in_w = CASE_L + 2 * clearance, CASE_W + 2 * clearance
    out_l, out_w = in_l + 2 * WALL, in_w + 2 * WALL
    height = SKIRT + RING_ABOVE_LEDGE
    ring = prism(rounded_rect(out_l, out_w, INNER_R + WALL), 0, height)
    ring = ring - prism(rounded_rect(in_l, in_w, INNER_R), -1, SKIRT)
    ring = ring - prism(rounded_rect(in_l - 2 * (clearance + LEDGE), in_w - 2 * (clearance + LEDGE), INNER_R),
                        SKIRT - 1, height + 1)
    for i in range(marks):   # 1, 2 or 3 notches in the top edge of one long wall
        x = -6 + i * 6
        ring = ring - box(x - 1.5, x + 1.5, out_w / 2 - WALL - 0.5, out_w / 2 + 1, height - 1.5, height + 1)
    return ring, height


def flip_for_printing(part, height):
    """Turn upside down so the flat top lies on the print bed (no supports needed)."""
    return part.mirror([0, 0, 1]).translate([0, 0, height])


def write_stl(part, path):
    mesh = part.to_mesh()
    verts = np.asarray(mesh.vert_properties)[:, :3].astype(np.float64)
    tris = np.asarray(mesh.tri_verts, dtype=np.int64)
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    normals = np.cross(b - a, c - a)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, lengths, out=np.zeros_like(normals), where=lengths > 0)
    with open(path, "wb") as fh:
        fh.write(b"Pi5 CAN HAT lid - AGV-AVBD1".ljust(80, b" "))
        fh.write(struct.pack("<I", len(tris)))
        for n, p, q, r in zip(normals, a, b, c):
            fh.write(struct.pack("<12fH", *n, *p, *q, *r, 0))
    return len(tris)


def describe(part):
    lo, hi = part.bounding_box()[:3], part.bounding_box()[3:]
    size = [round(h - l, 2) for l, h in zip(lo, hi)]
    return size, round(part.volume() / 1000, 1)   # cm³


def main():
    OUT.mkdir(exist_ok=True)
    report = []
    for marks, (fit, clearance) in enumerate(FITS.items(), start=1):
        ring, h = make_test_ring(clearance, marks)
        name = f"1_fit_test_ring_{fit}_{marks}notch.stl"
        n = write_stl(flip_for_printing(ring, h), OUT / name)
        report.append((name, *describe(ring), n))
    for hname, headroom in HEIGHTS.items():
        for fit, clearance in FITS.items():
            lid, h = make_lid(clearance, headroom)
            assert lid.status().name == "NoError" and lid.genus() >= 0
            name = f"2_lid_{hname}_{fit}.stl"
            n = write_stl(flip_for_printing(lid, h), OUT / name)
            report.append((name, *describe(lid), n))
    print(f"{'file':40s} {'size L x W x H (mm)':24s} {'volume':>9s} {'triangles':>9s}")
    for name, size, vol, n in report:
        print(f"{name:40s} {' x '.join(f'{s:.1f}' for s in size):24s} {vol:7.1f} cm3 {n:9d}")


if __name__ == "__main__":
    main()
