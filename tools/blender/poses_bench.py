"""Bench exercises: lying, inclined and seated on a bench."""
from mathutils import Vector

import body as B
import gear as G
import kit


def bench_press(rig):
    """Flat barbell bench press, lockout: lying on the back (head toward +Y), feet planted,
    bar over the shoulders on straight arms, grip ~1.5x shoulder width."""
    B.orient(rig, rot=[("X", -90)], hip=(0, -0.28, 0.58))
    bench, pads = G.bench(center=(0, -0.28 + 0.36, 0))   # hips ~0.22 m from the foot end
    st = B.settle(rig, kit.bpy.data.objects["Athlete"], pads, sink=0.012)
    print("SETTLE", st)
    hip = B.hips(rig)
    for sd, s in (("L", 1), ("R", -1)):
        B.leg(rig, sd, ankle=(s * 0.3, hip.y - 0.53, B.ANKLE_Z), knee=(s * 0.32, hip.y - 0.5, 1.6))   # shins ~vertical
    B.feet_flat(rig)
    sh = (kit.joint(rig, "upperarm01.L") + kit.joint(rig, "upperarm01.R")) / 2
    bar = (0, sh.y - 0.02, sh.z + 0.6)
    kit.barbell(bar)
    for sd, s in (("L", 1), ("R", -1)):
        t = B.arm(rig, sd, (s * 0.4, bar[1], bar[2] - 0.05), (s * 0.9, sh.y - 0.1, sh.z + 0.1))
        info = kit.grip_bar(rig, sd, t, (s * 0.4, bar[1], bar[2]), palm_dir=(0, 0, 1), finger_dir=(0, 1, 0))
        print("GRIP", sd, info)
    return dict(yaw=-78, pitch=16, target=(0, -0.1, 0.62))
