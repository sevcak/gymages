"""Standing barbell exercises (besides squat_standing / deadlift_lockout in poses.py)."""
from mathutils import Vector

import body as B
import kit


def barbell_row(rig):
    """Bent-over barbell row, top position: hinged ~45 deg, soft knees, bar pulled to the lower ribs,
    overhand grip a little wider than the shoulders, elbows back past the torso."""
    B.orient(rig, rot=[("X", 48)], hip=(0, 0.16, 0.93))
    for sd, s in (("L", 1), ("R", -1)):
        B.leg(rig, sd, ankle=(s * 0.17, -0.02, B.ANKLE_Z), knee=(s * 0.25, -1.0, 0.55))
    B.feet_flat(rig)
    bar = (0, -0.18, 0.95)
    kit.barbell(bar)
    for sd, s in (("L", 1), ("R", -1)):
        t = B.arm(rig, sd, (s * 0.26, bar[1] + 0.02, bar[2] + 0.04), (s * 0.42, 0.75, 1.5))
        info = kit.grip_bar(rig, sd, t, (s * 0.26, bar[1], bar[2]), palm_dir=(0, 1, 0), finger_dir=(0, 0, -1))
        print("GRIP", sd, info)
    B.look(rig, pitch=-30)   # neck in line with the back, eyes a little ahead
    return dict(yaw=-42, pitch=14)
