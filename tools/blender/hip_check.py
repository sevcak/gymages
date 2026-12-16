"""Hip flexion and trunk lean: source (MHR joints from the GLB) vs the retargeted MPFB rig, plus the MPFB
rest pose. Run: blender -b --python tools/blender/hip_check.py -- slug_frame ..."""
import math
import sys

from mathutils import Vector

sys.path.insert(0, __import__("os").path.dirname(__file__))
import kit
import mhr_retarget as R

body, rig = kit.load()
J = lambda b: kit.joint(rig, b)


def rig_angles():
    trunk = J("neck01") - J("root")
    thigh = ((J("lowerleg01.L") - J("upperleg01.L")) + (J("lowerleg01.R") - J("upperleg01.R"))) / 2
    shin = ((J("foot.L") - J("lowerleg01.L")) + (J("foot.R") - J("lowerleg01.R"))) / 2
    return dict(hip_flex=round(180 - math.degrees(trunk.angle(thigh)), 1),
                knee_flex=round(math.degrees(thigh.angle(shin)), 1),
                trunk_vs_shin=round(180 - math.degrees(trunk.angle(shin)), 1))


for pb in rig.pose.bones:
    pb.matrix_basis.identity()
kit.update()
print("REST", rig_angles())
for name in sys.argv[sys.argv.index("--") + 1:]:
    m = R.load(kit.ROOT / "build" / "poses" / f"{name}.glb")
    P = lambda i: m[i]["pose_head"]
    trunk = P(110) - P(34)
    thigh = ((P(3) - P(2)) + (P(19) - P(18))) / 2
    shin = ((P(4) - P(3)) + (P(20) - P(19))) / 2
    src = dict(hip_flex=round(180 - math.degrees(trunk.angle(thigh)), 1),
               knee_flex=round(math.degrees(thigh.angle(shin)), 1),
               trunk_vs_shin=round(180 - math.degrees(trunk.angle(shin)), 1))
    # MHR rest
    RP = lambda i: m[i]["rest_head"]
    rt, rth = RP(110) - RP(34), ((RP(3) - RP(2)) + (RP(19) - RP(18))) / 2
    R.apply(rig, m)
    print("HIP", name, "source", src, "rig", rig_angles(), "mhr_rest_hip", round(180 - math.degrees(rt.angle(rth)), 1))
