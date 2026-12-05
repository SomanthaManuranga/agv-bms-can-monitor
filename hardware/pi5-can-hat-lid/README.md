# Custom lid – Raspberry Pi 5 official case + Waveshare RS485 CAN HAT

A cap that slides **over the white top part** of the official Raspberry Pi 5 case
(where the original lid sat). An inner ledge rests on the top rim. It has a slot for
the CAN cable and vent slots for the case fan. No screws, no clips, no supports needed.

![preview](preview.png)

## Files (folder `stl`)
| File | What it is |
|---|---|
| `1_fit_test_ring_tight_1notch.stl` | Fit test, gap 0.2 mm per side (1 notch) |
| `1_fit_test_ring_normal_2notch.stl` | Fit test, gap 0.4 mm per side (2 notches) |
| `1_fit_test_ring_loose_3notch.stl` | Fit test, gap 0.6 mm per side (3 notches) |
| `2_lid_compact_<fit>.stl` | Lid with **24 mm** free space above the rim (HAT, header pins, screw terminal) – 103 × 75 × 32 mm |
| `2_lid_tall_<fit>.stl` | Lid with **36 mm** free space (also room for jumper plugs and wires on the pins) – 103 × 75 × 44 mm |

## How to print – 2 steps
1. **Print the 3 fit test rings first** (all three together, about 6 g each, short print).
   Push each one over the white top of the case. Choose the one that slides on with light
   pressure and stays put. The notches on one side tell you which one it is.
2. **Print the lid with the same fit** (`tight`, `normal` or `loose`), compact or tall.
   If you are not sure about the height, take the **tall** one.

The cable slot is in the middle of one short side. Turn the lid round so it is on the side
of the screw terminal. The cable lies on the rim and leaves through the slot.

## Print settings
| Setting | Value |
|---|---|
| Material | PETG (better near the warm Pi) or PLA |
| Orientation | as in the file: flat top on the bed, open side up |
| Supports | none |
| Layer height | 0.2 mm |
| Walls / perimeters | 3 or more (the walls are 2 mm thick) |
| Infill | 15–20 % |
| Brim | optional, helps PETG on big flat parts |

## Where the dimensions come from
- Case outside size **98.5 × 70.3 mm**: official *Raspberry Pi Case for Raspberry Pi 5*
  product brief (Oct 2023), which says "dimensions may be subject to change".
  Other shops list 98 × 70 mm – that is why the fit test rings exist.
- Free height above the rim (24 / 36 mm): estimated from a standard stacking header and the
  photos of your setup, with spare room. Not measured.
- Skirt 6 mm, walls 2 mm, ledge 2 mm, small inner corners (cannot hit the rounded case corners).

## Changing the design
All numbers are at the top of `lid_generator.py` (case size, gap, height, cable slot, vents).
```
pip install manifold3d numpy
python lid_generator.py
```
The new STL files are written to `stl`.
