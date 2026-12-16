"""Pose the athlete from SAM 3D Body GLBs and write numbers + shaded review renders.

    blender -b --python tools/blender/pose_from_mhr.py -- build/poses/<name>.glb[::<rule>[::<pitch>]] ...

rule = how to level the body (see mhr_retarget.up_vector): feet, thighs, back, front, plank, ...

Per GLB -> build/mhr/<name>.json (segment errors vs source, flexion, limb metrics),
           build/mhr/<name>_side.png, <name>_34.png (shaded), build/mhr/<name>.blend
"""
import json
import pathlib
import sys
import traceback

import bpy
from mathutils import Vector

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import body as B  # noqa: E402
import kit  # noqa: E402
import measure  # noqa: E402
import mhr_retarget as R  # noqa: E402

OUT = kit.ROOT / "build" / "mhr"


def one(glb, rule="none", pitch=0.0):
    glb = pathlib.Path(glb)
    name = glb.stem
    OUT.mkdir(parents=True, exist_ok=True)
    body, rig = kit.load()
    mhr = R.load(glb)
    R.apply(rig, mhr)
    lev = R.level(rig, rule, pitch)
    turn = R.face(rig)
    low = min(p.z for p in B.posed_skin(body, every=4).values())   # lowest skin point on z = 0
    kit.move_root(rig, Vector((0, 0, -low)))
    rep = dict(source=str(glb), level_rule=rule, level_deg=round(lev, 1), turn_deg=round(turn, 1), vs_source=R.report(rig, mhr),
               limbs=measure.limb_metrics(rig), segments=measure.segment_angles(rig))
    (OUT / f"{name}.json").write_text(json.dumps(rep, indent=1))
    print("MHR", name, json.dumps(rep))
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f"{name}.blend"))
    # frame the whole body: aim at the middle of the skin bounding box
    pts = list(B.posed_skin(body, every=8).values())
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    tgt = tuple((lo + hi) / 2)
    size = max(1.0, (hi - lo).length)        # bounding-box diagonal fits any view
    measure.shaded_render(OUT / f"{name}_side.png", yaw=-90, target=tgt, size=size)
    bpy.data.objects.remove(bpy.data.objects["Cam"], do_unlink=True)
    measure.shaded_render(OUT / f"{name}_34.png", yaw=-40, target=tgt, size=size)


# args: <glb>[:rule[:pitch]] ...
for arg in sys.argv[sys.argv.index("--") + 1:]:
    g, *opt = arg.split("::")
    try:
        one(g, *(opt[:1] or ["none"]), *(float(x) for x in opt[1:2]))
    except Exception:
        print("MHR_FAIL", g)
        traceback.print_exc()