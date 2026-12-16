"""Numbers for a posed exercise, plus a shaded side render for human review.

    blender -b --python tools/blender/measure.py -- <pose> [yaw]

Prints `MEASURE {json}` and writes build/measure/<pose>.json and build/measure/<pose>.png.

Angles:
  flex  = joint flexion in degrees: 0 = straight, positive = bending the way the joint can bend,
          negative = hyperextension (bent the wrong way).
  reach = end-to-root distance / rest limb length (1.0 = fully straight; >1.0 means stretched).
"""
import json
import math
import pathlib
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import body as B  # noqa: E402
import kit  # noqa: E402
import poses  # noqa: E402

# (name, root bone, middle bone, end bone, flexion side in the root bone's rest frame)
# rest pose faces -Y: knees flex backward (+Y), elbows flex forward (-Y)
LIMBS = [
    ("knee", "upperleg01", "lowerleg01", "foot", Vector((0, 1, 0))),
    ("elbow", "upperarm01", "lowerarm01", "wrist", Vector((0, -1, 0))),
]


def _rest_rot(rig, bone):
    """Rotation taking the bone's rest orientation to its posed orientation (world)."""
    pb = rig.pose.bones[bone]
    return (rig.matrix_world.to_3x3() @ pb.matrix.to_3x3()
            @ rig.data.bones[bone].matrix_local.to_3x3().inverted())


def limb_metrics(rig):
    out = {}
    rb = rig.data.bones
    for name, r, m, e, flex_dir in LIMBS:
        for sd in "LR":
            a, b, c = (kit.joint(rig, f"{x}.{sd}") for x in (r, m, e))
            u, v = (b - a), (c - b)
            ang = math.degrees(u.angle(v)) if u.length and v.length else 0.0
            post = _rest_rot(rig, f"{r}.{sd}") @ flex_dir
            sign = 1 if v.normalized().dot(post) >= 0 else -1
            rest_len = ((rb[f"{m}.{sd}"].head_local - rb[f"{r}.{sd}"].head_local).length
                        + (rb[f"{e}.{sd}"].head_local - rb[f"{m}.{sd}"].head_local).length)
            out[f"{name}.{sd}"] = dict(flex=round(sign * ang, 1),
                                       reach=round((c - a).length / rest_len, 3),
                                       seg_stretch=[round(u.length / (rb[f"{m}.{sd}"].head_local - rb[f"{r}.{sd}"].head_local).length, 3),
                                                    round(v.length / (rb[f"{e}.{sd}"].head_local - rb[f"{m}.{sd}"].head_local).length, 3)])
    return out


def segment_angles(rig):
    """Elevation of thighs/shins above horizontal (deg) and trunk lean from vertical."""
    out = {}
    for sd in "LR":
        h, k, a = (kit.joint(rig, f"{x}.{sd}") for x in ("upperleg01", "lowerleg01", "foot"))
        for nm, p, q in (("thigh", h, k), ("shin", k, a)):
            d = q - p
            out[f"{nm}.{sd}_elev"] = round(math.degrees(math.atan2(d.z, Vector((d.x, d.y)).length)), 1)
    top, bot = kit.joint(rig, "neck01"), kit.joint(rig, "root")
    d = top - bot
    out["trunk_from_vertical"] = round(math.degrees(math.atan2(Vector((d.x, d.y)).length, d.z)), 1)
    return out


def underside_gap(body, rig, sd, surface_z, bins=6):
    """Thigh underside vs a horizontal seat at surface_z: lowest skin point per slice from hip to knee
    (mm; negative = sinking into the pad)."""
    gi = {body.vertex_groups[n].index for n in (f"upperleg01.{sd}", f"upperleg02.{sd}") if n in body.vertex_groups}
    skin = B.posed_skin(body, every=1)
    h, k = kit.joint(rig, f"upperleg01.{sd}"), kit.joint(rig, f"lowerleg01.{sd}")
    ax = k - h
    L = ax.length
    ax.normalize()
    lows = [None] * bins
    for i, p in skin.items():
        v = body.data.vertices[i]
        if not any(g.group in gi and g.weight > 0.5 for g in v.groups):
            continue
        t = (p - h).dot(ax) / L
        if 0 <= t < 1:
            j = int(t * bins)
            if lows[j] is None or p.z < lows[j]:
                lows[j] = p.z
    return [None if z is None else round((z - surface_z) * 1000) for z in lows]


def shaded_render(path, yaw=-90, target=(0, -0.1, 0.8), size=None):
    """size: metres the frame must span (fits the lens to it; default ~1.9 m)."""
    sc = bpy.context.scene
    for o in list(bpy.data.objects):          # drop line art helpers if any
        if o.type == "GPENCIL" or o.type == "GREASEPENCIL":
            o.hide_render = True
    cam = kit.camera(yaw, 2, target=target, lens=190 if size is None else 360 / (size * 1.15))
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light, sh.color_type = "STUDIO", "OBJECT"
    sh.show_cavity = True
    sh.show_object_outline = True
    for o in bpy.data.objects:
        if o.type == "MESH":
            o.color = (0.85, 0.72, 0.62, 1) if o.name.startswith("Athlete") else (0.45, 0.5, 0.6, 1)
    sc.render.resolution_x = sc.render.resolution_y = 1024
    sc.render.film_transparent = False
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    name = args[0]
    yaw = float(args[1]) if len(args) > 1 else -90
    body, rig = kit.load()
    spec = poses.find(name)(rig)
    kit.update()
    m = dict(pose=name, limbs=limb_metrics(rig), segments=segment_angles(rig))
    seat = bpy.data.objects.get("le_seat")
    if seat is not None:
        top = max((seat.matrix_world @ v.co).z for v in seat.data.vertices)
        m["seat_top"] = round(top, 3)
        m["thigh_gap_mm_hip_to_knee"] = {sd: underside_gap(body, rig, sd, top) for sd in "LR"}
    roller = bpy.data.objects.get("le_roller")
    if roller is not None:
        ank = kit.joint(rig, "foot.L")
        knee = kit.joint(rig, "lowerleg01.L")
        rc = roller.matrix_world.translation if roller.data.vertices is None else \
            sum((roller.matrix_world @ v.co for v in roller.data.vertices), Vector()) / len(roller.data.vertices)
        m["roller_along_shin"] = round((rc - knee).dot((ank - knee).normalized()) / (ank - knee).length, 2)
    out = kit.ROOT / "build" / "measure"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(m, indent=1))
    print("MEASURE", json.dumps(m))
    shaded_render(out / f"{name}.png", yaw=yaw, target=spec.get("target", (0, 0, 0.9)))


if __name__ == "__main__":
    main()
