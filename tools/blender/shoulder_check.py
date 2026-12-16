"""Shoulder check: source (MHR) vs MPFB rig. Upper arm angle to the trunk (flexion/extension in the sagittal
plane, abduction), clavicle elevation, and the MPFB bone chain around the shoulder.
Run: blender -b --python tools/blender/shoulder_check.py -- slug_frame ..."""
import math
import sys

from mathutils import Vector

sys.path.insert(0, __import__("os").path.dirname(__file__))
import kit
import mhr_retarget as R

body, rig = kit.load()
J = lambda b: kit.joint(rig, b)
for sd in "L":
    b = rig.data.bones[f"upperarm01.{sd}"]
    chain = []
    while b:
        chain.append(b.name)
        b = b.parent
    print("CHAIN", " <- ".join(chain[:6]))
print("SHOULDER01 groups", [g.name for g in body.vertex_groups if "shoulder" in g.name or "clavicle" in g.name])


def angles(sh, el, neck, pelvis, lsh, rsh, sd):
    trunk = (neck - pelvis).normalized()
    side = (lsh - rsh).normalized()
    if sd == "R":
        side = -side
    front = side.cross(trunk) if sd == "L" else trunk.cross(side)
    ua = (el - sh).normalized()
    down = -trunk
    # sagittal angle: forward (+) / backward (-) of the trunk line, in the trunk-front plane
    sag = math.degrees(math.atan2(ua.dot(front), ua.dot(down)))
    abd = math.degrees(math.asin(max(-1, min(1, ua.dot(side)))))
    return round(sag, 1), round(abd, 1)


for name in sys.argv[sys.argv.index("--") + 1:]:
    m = R.load(kit.ROOT / "build" / "poses" / f"{name}.glb")
    P = lambda i: m[i]["pose_head"]
    for sd, (sh, el, cl) in (("L", (75, 76, 74)), ("R", (39, 40, 38))):
        src = angles(P(sh), P(el), P(110), P(34), P(75), P(39), sd)
        clav_src = round(math.degrees(math.asin((P(sh) - P(cl)).normalized().dot((P(110) - P(34)).normalized()))), 1)
        R.apply(rig, m)
        rg = angles(J(f"upperarm01.{sd}"), J(f"lowerarm01.{sd}"), J("neck01"), J("root"),
                    J("upperarm01.L"), J("upperarm01.R"), sd)
        clav_rig = round(math.degrees(math.asin((J(f"upperarm01.{sd}") - J(f"clavicle.{sd}")).normalized().dot(
            (J("neck01") - J("root")).normalized()))), 1)
        print("SHOULDER", name, sd, "source sag/abd", src, "rig", rg, "clav_elev src", clav_src, "rig", clav_rig)
