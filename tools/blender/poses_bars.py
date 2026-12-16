"""Hanging and supported bar exercises: pull-up, chin-up, dips, hanging raises."""
from mathutils import Vector

import body as B
import gear as G
import kit


def pull_up(rig):
    """Pull-up, top position: overhand grip a bit wider than the shoulders, chin just over the bar,
    elbows down and out, legs straight below with a slight bend, toes pointed."""
    bar = Vector((0, -0.06, 2.25))
    G.pullup_bar(bar, width=1.3)
    B.orient(rig, rot=[("X", -6)], hip=(0, 0.07, bar.z - 0.64))
    for sd, s in (("L", 1), ("R", -1)):
        h = B.hips(rig)
        B.leg(rig, sd, ankle=(s * 0.12, h.y + 0.1, h.z - 0.9), knee=(s * 0.16, h.y - 1.0, h.z - 0.45))
        B.foot_flex(rig, sd, 25)   # relaxed, slightly pointed
    for sd, s in (("L", 1), ("R", -1)):
        t = B.arm(rig, sd, (s * 0.37, bar.y + 0.02, bar.z - 0.07), (s * 0.75, bar.y + 0.05, bar.z - 0.5))
        info = kit.grip_bar(rig, sd, t, (s * 0.37, bar.y, bar.z), palm_dir=(0, -1, 0), finger_dir=(0, 0, 1))
        print("GRIP", sd, info)
    B.look(rig, pitch=-14)   # chin up over the bar
    return dict(yaw=35, pitch=2, target=(0, 0, 1.4))
