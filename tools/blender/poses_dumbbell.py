"""Standing / free-weight dumbbell and kettlebell exercises."""
import math

from mathutils import Vector

import body as B
import gear as G
import kit


def bicep_curl(rig):
    """Alternating standing dumbbell curl: his left arm near the top (forearm ~60 deg above horizontal,
    palm toward the shoulder), his right arm hanging straight with the dumbbell at his side
    (supinated, palm forward). Handles run across the body (along X)."""
    up = math.radians(60)
    d = Vector((0, -math.cos(up), math.sin(up)))         # forearm direction (curling arm)
    palm = Vector((0, math.sin(up), math.cos(up)))       # palm faces up-back toward the shoulder
    elbow = Vector((0.205, 0.0, 1.215))
    wrist = elbow + d * 0.265
    handle = wrist + d * 0.085 + palm * 0.03 + Vector((0.025, 0, 0))
    G.dumbbell(handle, axis=(1, 0, 0), name="Dumbbell_L")
    t = B.arm(rig, "L", wrist, elbow + Vector((0.1, 0.4, -0.2)))
    print("GRIP", "L", kit.grip_bar(rig, "L", t, handle, bar_axis=(1, 0, 0), palm_dir=tuple(palm), finger_dir=tuple(d)))
    # hanging arm: straight down beside the thigh, palm forward
    # hanging arm, palm forward and turned slightly in (natural carry): the dumbbell's inner head
    # swings forward, clear of the thigh
    wrist_r = Vector((-0.26, -0.06, 0.93))
    ax = Vector((1, -0.5, 0)).normalized()
    palm_r = Vector((-0.5, -1, 0)).normalized()
    handle_r = wrist_r + palm_r * 0.03 + Vector((0, 0, -0.085))
    G.dumbbell(handle_r, axis=tuple(ax), name="Dumbbell_R")
    t = B.arm(rig, "R", wrist_r, (-0.3, 0.45, 1.1))
    print("GRIP", "R", kit.grip_bar(rig, "R", t, handle_r, bar_axis=tuple(ax), palm_dir=tuple(palm_r), finger_dir=(0, 0, -1)))
    return dict(yaw=38, pitch=4)
