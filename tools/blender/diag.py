"""Numbers for review items: builds the scene (no line-art render) and prints the measures that matter.
    blender -b --python tools/blender/diag.py -- slug [slug ...]"""
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import kit
import poses_photo as PP


def J(rig, b):
    return kit.joint(rig, b)


def flex(a, b, c):
    return round(math.degrees((b - a).angle(c - b)), 1)


def measures(rig, slug):
    m = {}
    sh = (J(rig, "upperarm01.L") + J(rig, "upperarm01.R")) / 2
    feet = (J(rig, "foot.L") + J(rig, "foot.R")) / 2
    hip = J(rig, "root")
    body_ax = (hip - sh).normalized()           # shoulders -> hips
    for sd in "LR":
        m[f"elbow_flex.{sd}"] = flex(J(rig, f"upperarm01.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"wrist.{sd}"))
        m[f"knee_flex.{sd}"] = flex(J(rig, f"upperleg01.{sd}"), J(rig, f"lowerleg01.{sd}"), J(rig, f"foot.{sd}"))
        w = J(rig, f"wrist.{sd}")
        m[f"wrist_toward_hips_cm.{sd}"] = round((w - sh).dot(body_ax) * 100, 1)
        m[f"wrist_z.{sd}"] = round(w.z, 3)
        ua = (J(rig, f"lowerarm01.{sd}") - J(rig, f"upperarm01.{sd}")).normalized()
        m[f"upperarm_elev_deg.{sd}"] = round(math.degrees(math.asin(max(-1, min(1, ua.z)))), 1)
    t = J(rig, "neck01") - hip
    m["trunk_from_vertical"] = round(math.degrees(t.angle(Vector((0, 0, 1)))), 1)
    bar = bpy.data.objects.get("pullup_bar") or next((o for o in bpy.data.objects if o.name.startswith("pullup_bar")), None)
    if bar:
        bz = (bar.matrix_world @ Vector(bar.bound_box[0])).z
        head_pts = PP.region(bpy.data.objects["Athlete"], "head")
        by = sum((bar.matrix_world @ Vector(c)).y for c in bar.bound_box) / 8
        m["head_vs_bar"] = dict(closest_cm=round(min(math.hypot(p.y - by, p.z - bz - 0.016) for p in head_pts) * 100, 1),
                                head_top_above_bar_cm=round((max(p.z for p in head_pts) - bz) * 100, 1))
    neck, head = J(rig, "neck01"), J(rig, "head", ) if False else J(rig, "head")
    hd = (kit.joint(rig, "head", tail=True) - J(rig, "head")).normalized()
    m["head_vs_trunk_deg"] = round(math.degrees(hd.angle((J(rig, "neck01") - J(rig, "root")).normalized())), 1)
    m["feet_z"] = round(min(J(rig, f"foot.{s}").z for s in "LR"), 3)
    m["head_z"] = round(J(rig, "head").z, 3)
    objs = {}
    for o in bpy.data.objects:
        if o.type == "MESH" and o.name != "Athlete" and not o.name.startswith("Grooves"):
            bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
            lo = Vector([min(p[i] for p in bb) for i in range(3)])
            hi = Vector([max(p[i] for p in bb) for i in range(3)])
            key = o.name.split(".")[0]
            objs.setdefault(key, []).append((tuple(round(v, 2) for v in (lo + hi) / 2), tuple(round(v, 2) for v in hi - lo)))
    m["objects"] = {k: v[:3] for k, v in sorted(objs.items())}
    return m


for slug in sys.argv[sys.argv.index("--") + 1:]:
    bpy.ops.wm.read_homefile(use_empty=True)
    body, rig = kit.load()
    PP._IDX.clear()
    PP.build(rig, slug, 1)
    print("DIAG", slug, measures(rig, slug), flush=True)
