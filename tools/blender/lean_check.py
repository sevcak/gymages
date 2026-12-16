"""Lean check for standing exercises: trunk angle from vertical and centre-of-mass offset in front of the
feet, levelled by the old 'feet' rule (soles flat) vs the 'stand' rule (centre of mass over the feet).

    blender -b --python tools/blender/lean_check.py -- slug [slug ...]   -> build/lean_check.json
"""
import json
import math
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, __import__("os").path.dirname(__file__))
import kit
import mhr_retarget as R

slugs = sys.argv[sys.argv.index("--") + 1:]
body, rig = kit.load()
out = {}


def measure():
    J = lambda b: kit.joint(rig, b)
    t = J("neck01") - J("root")
    com, sup = R.center_of_mass(rig), R.support_center(rig)
    fwd = Vector((0, -1, 0))       # after R.face the body faces -Y
    return dict(trunk_from_vertical=round(math.degrees(t.angle(Vector((0, 0, 1)))), 1),
                com_ahead_of_feet_cm=round((com - sup).dot(fwd) * 100, 1),
                soles=R.flatten_feet.__name__ and {sd: round(math.degrees(R._foot_normal(rig, sd).angle(Vector((0, 0, 1)))), 1)
                                                   for sd in "LR"})


for slug in slugs:
    for f in (0, 1):
        mhr = R.load(kit.ROOT / "build" / "poses" / f"{slug}_{f}.glb")
        row = {}
        for rule in ("feet", "stand"):
            R.apply(rig, mhr)
            R.level(rig, rule)
            R.face(rig)
            row[rule] = measure()
        out[f"{slug}_{f}"] = row
        print("LEAN", slug, f, row, flush=True)
(kit.ROOT / "build" / "lean_check.json").write_text(json.dumps(out, indent=1))
