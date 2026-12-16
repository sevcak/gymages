"""Cable station exercises."""
from mathutils import Vector

import body as B
import gear as G
import kit


def tricep_pushdown(rig):
    """Cable tricep pushdown, bottom (lockout): facing the column, slight forward lean, elbows pinned
    at the sides, arms straight, overhand on a short straight bar at thigh height."""
    B.orient(rig, rot=[("X", 8)], hip=(0, 0.06, 1.0))
    for sd, s in (("L", 1), ("R", -1)):
        B.leg(rig, sd, ankle=(s * 0.16, 0.02, B.ANKLE_Z), knee=(s * 0.2, -1.0, 0.55))
    B.feet_flat(rig)
    col, pulley = G.cable_column((0, -0.72, 0), pulley_z=2.0, face=(0, 1, 0), arm=0.5)
    bar = Vector((0, -0.22, 0.86))
    G.straight_bar(bar, length=0.5)
    G.cable(pulley, bar)
    for sd, s in (("L", 1), ("R", -1)):
        t = B.arm(rig, sd, (s * 0.12, bar.y + 0.02, bar.z + 0.06), (s * 0.4, 0.5, 1.0))
        info = kit.grip_bar(rig, sd, t, (s * 0.12, bar.y, bar.z), palm_dir=(0, 0, -1), finger_dir=(0, -1, 0))
        print("GRIP", sd, info)
    return dict(yaw=-62, pitch=6, target=(0, -0.2, 1.05))
