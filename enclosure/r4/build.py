"""Concept assembly, mm. x right, v down, z towards viewer. Run with cadquery 2.8."""

import itertools
import json
from pathlib import Path

import cadquery as q

root = Path(__file__).resolve().parent
P = []
mesh = []
assembly = q.Assembly(name="Toki")


def B(x, v, z, w, h, t, r=0):
    a = q.Workplane().box(w, h, t, centered=False)
    if r:
        a = a.edges("|Z").fillet(r)
    return a.translate((x, -v - h, z))


def C(x, v, z, r, t):
    return q.Workplane().circle(r).extrude(t).translate((x, -v, z))


def ring(z, r, s, t):
    return C(37.5, 38.25, z, r, t).cut(C(37.5, 38.25, z - 0.1, s, t + 0.2))


def add(n, g, a, col):
    s = a.val()
    assert s.isValid(), n
    P.append((n, s))
    assembly.add(
        a, name=n, color=q.Color(*[int(col[i : i + 2], 16) / 255 for i in (0, 2, 4)])
    )
    vs, fs = s.tessellate(0.035, 0.105)
    mesh.append(
        [n, g, col, [[round(v.x, 3), round(v.y, 3), round(v.z, 3)] for v in vs], fs]
    )


iv = "fff9ed"
green = "176650"
ink = "203344"
steel = "abb8c4"
gold = "ecac52"
# Cut all visible surfaces from one continuous envelope.
outer = (
    B(-2.5, -2.5, 0, 80, 81.5, 16, 11.5)
    .faces(">Z")
    .edges()
    .fillet(4.8)
    .faces("<Z")
    .edges()
    .fillet(7.3)
)


def slab(z, t):
    return B(-10, -10, z, 100, 100, t)


skin = outer.intersect(slab(0, 1)).cut(ring(0.4, 28.5, 22.5, 1))
add("OuterSkin", 0, skin, iv)
back = outer.intersect(slab(1, 0.6))
add("SteelRing", 1, ring(0.45, 28, 23, 0.4), steel)
walls = outer.intersect(slab(1.6, 12.8)).cut(
    B(-0.85, -0.85, 1.6, 76.7, 78.2, 12.8, 9.85)
    .faces("<Z")
    .edges()
    .fillet(5.65)
    .faces(">Z")
    .edges()
    .fillet(1.7)
)
# Openings for USB, card, top microphone, left buttons and EN slider
for x, v, z, w, h, t in [
    (6, -4, 3, 15, 7, 8),
    (22, -4, 4, 17, 7, 6),
    (3, -4, 5, 2.5, 8, 4),
    (-4, 11.6, 5, 7, 2.8, 3.5),
    (-4, 22.75, 4.75, 7, 8.5, 4.2),
    (73, 6, 5, 7, 8, 5),
]:
    walls = walls.cut(B(x, v, z, w, h, t))
walls = walls.union(B(41, -0.9, 1.6, 2, 78.3, 12.8)).cut(B(40, 4, 5, 6, 11, 5))
walls = walls.union(B(43, 18, 1.6, 32.9, 1.5, 12.8)).cut(B(47, 17, 6, 10, 4, 7))
# right microphone channel to front
walls = walls.cut(C(42, 26, 5, 0.68, 12)).cut(B(40, 25, 5, 3, 2, 4))
for x, y, w, h in [
    (3, 7, 2, 4),
    (37, 5, 2, 4),
    (4, 61, 2, 5),
    (17, 62, 2, 5),
    (45, 4, 2, 3),
    (74, 4, 2, 3),
    (45, 13, 2, 3),
    (74, 13, 2, 3),
]:
    back = back.union(B(max(6, min(x, 67)), max(7, y), 1.6, w, h, 2.4))
back = back.union(B(24, 60, 1.6, 14, 7, 3.4, 1))
add("Back", 2, back, iv)
# Load ledges under both long edges. A slot keeps the flex out of the microphone duct.
for x, w in [(43, 0.64), (74.3, 1.7)]:
    walls = walls.union(B(x, 25, 11.5, w, 43, 0.95))
walls = walls.cut(B(40.8, 34, 10, 2.5, 7, 4.1))
# Narrow retained actuator for the original side key and a recessed reset access.
key = (
    B(-2.45, 23.1, 5.05, 2.1, 7.8, 3.6, 0.75)
    .union(B(-0.4, 22.1, 5.05, 0.7, 9.8, 3.6, 0.25))
    .union(B(0.2, 25.6, 5.85, 1.65, 2.8, 1.85, 0.25))
)
add("SidePTT", 3, key, "cfbaa1")
# A captive lanyard eye in the free space below the speaker, clear of the cell.
ear = B(23, 70, 4, 12, 8, 7, 1).intersect(outer).cut(B(25, 71, 5.4, 8, 10, 4, 1))
ear = ear.union(B(28, 73, 5.4, 2, 2, 4, 0.75))
walls = walls.union(ear).cut(B(25, 75.1, 5.4, 8, 8, 4, 1))
add("Midframe", 2, walls.intersect(outer), iv)
pcb = B(3, 3, 4, 37, 66, 1.2).cut(B(21, 57, 3, 21, 14, 4))
add("MainPCB", 3, pcb, green)
for n, x, v, w, h, t, col in [
    ("USB", 9, 0.6, 9, 8, 3.3, steel),
    ("TF", 23, 2, 15, 13, 2.4, steel),
    ("S3", 4, 34, 18, 20, 3.3, steel),
    ("GH1", 35, 19, 5, 5, 4, iv),
    ("GH2", 35, 31, 5, 8, 4, iv),
    ("LCD_FPC", 12, 55, 9, 2, 1.5, gold),
    ("CameraBTB", 7, 60, 10, 4, 1.5, ink),
    ("SpeakerSocket", 29, 42, 5, 4, 3, iv),
    ("Reset", 2, 11, 4, 4, 3, steel),
    ("Boot", 2, 25, 4, 4, 3, steel),
    ("Hub", 13, 18, 7, 7, 1, ink),
]:
    add(n, 3, B(x, v, 5.2, w, h, t, 0.35), col)
add("Antenna", 3, B(4, 34, 8.5, 4, 20, 0.1), ink)
add("Speaker", 3, B(22, 58, 5, 18, 11, 8, 1), ink)
add(
    "SpeakerSeal",
    4,
    B(22, 58, 13, 18, 11, 1.4, 1).cut(B(23, 59, 12, 16, 9, 3)),
    "565e68",
)
add("PowerPCB", 3, B(43.6, 3.25, 4, 30, 14.25, 1.2, 2.3), green)
for n, x, v, w, h, t, col in [
    ("BQ24074", 48, 7, 3, 3, 1, ink),
    ("TPS61023", 67, 6, 2, 2, 1, ink),
    ("Inductor", 67, 10, 4, 4, 2.5, steel),
    ("EN", 72, 7, 5, 5, 3, ink),
    ("PackPads", 48, 14, 8, 2, 0.5, gold),
    ("USBpads", 45, 5, 2, 8, 0.5, gold),
]:
    add(n, 3, B(x, v, 5.2, w, h, t, 0.2), col)
add("BatteryPad", 2, B(45, 22, 1.6, 25, 49, 2, 4), "c6ccc9")
add("803050", 3, B(43.9, 21.2, 3.6, 30, 50, 8, 2.5), "92caba")
add("Sleeve", 3, B(44.4, 22, 11.6, 29, 3, 0.1, 0.4), gold)
add("KeyBridge", 4, B(43.15, 23, 12.45, 32.45, 46, 0.95, 2), "e5e8e4")
add(
    "KeyFlex",
    4,
    B(52, 33, 13.4, 14, 14, 0.16, 2).union(B(40.5, 35, 13.4, 13, 5, 0.16)),
    gold,
)
add("Dome", 4, C(59, 40, 13.56, 3, 0.22), "b3b8bd")
cap = (
    C(59, 40, 14.35, 7.04, 1.58)
    .edges(">Z")
    .fillet(0.5)
    .cut(q.Workplane().sphere(31).translate((59, -40, 46.25)))
)
cap = cap.union(C(59, 40, 14.05, 7.8, 0.30)).union(C(59, 40, 13.85, 2.4, 0.2))
add("TalkButton", 5, cap, "f4e6d3")
add("Display", 5, B(3, 3, 11, 37, 53.5, 3.4, 1.6), ink)
add("Glass", 5, B(4, 4, 14.4, 35, 51.5, 1.3, 1.3), "132632")
add("Lens", 5, C(11, 63.5, 7, 3.6, 8.6), "162234")
add("Optics", 5, C(11, 63.5, 15.6, 2.5, 0.3), "45647d")
front = (
    outer.intersect(slab(14.4, 1.6))
    .cut(B(3.7, 3.7, 14, 35.6, 52.1, 4, 1.4))
    .cut(C(11, 63.5, 14, 4, 3))
    .cut(C(42, 26, 14, 0.68, 3))
    .cut(C(59, 40, 14, 7.32, 3))
)

for i in range(6):
    for j in range(3):
        front = front.cut(
            C(24 + i * 2.65, 60.6 + j * 2.45 + 0.65 * (i % 2), 14, 0.65, 3)
        )
add("Front", 6, front, iv)
errors = []
for (n, A), (k, D) in itertools.combinations(P, 2):
    a, b = A.BoundingBox(), D.BoundingBox()
    if any(
        getattr(a, i + "max") <= getattr(b, i + "min") + 1e-6
        or getattr(b, i + "max") <= getattr(a, i + "min") + 1e-6
        for i in "xyz"
    ):
        continue
    v = A.intersect(D).Volume()
    if v > 0.00001:
        errors.append((n, k, v))
print(errors, flush=True)
assert not errors
assembly.export(str(root / "Toki-R4.step"))
(root / "review.html").write_text(
    (root / "view.in")
    .read_text()
    .replace("PIXELS_RLE", (root / "display.rle").read_text())
    .replace("MESH_DATA", json.dumps(mesh, separators=(",", ":")))
)
print(len(P), len(mesh), len(list(itertools.combinations(P, 2))))
