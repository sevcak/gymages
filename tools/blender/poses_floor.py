"""Floor / bodyweight exercises."""
from mathutils import Matrix, Vector

import body as B
import kit


def _floor_feet(rig, body):
    """Move the body so its lowest foot skin touches the floor."""
    skin = B.posed_skin(body, every=2)
    hy = B.hips(rig).y
    low = min(p.z for p in skin.values() if p.y > hy + 0.45)   # feet only (head is toward -Y)
    kit.move_root(rig, Vector((0, 0, -low)))


def push_up(rig):
    """Push-up, top position: straight line from head to heels, arms straight and vertical under the
    shoulders, hands a little wider than the shoulders, fingers forward, up on the toes."""
    import bpy
    body = bpy.data.objects["Athlete"]
    # reach: shoulder joint to the floor under a straight arm (palm centre + skin)
    reach = (kit.joint(rig, "upperarm01.L") - kit.joint(rig, "wrist.L")).length + 0.07   # + heel-of-hand thickness
    root = rig.pose.bones["root"]
    best = None
    for ang in [60 + 0.5 * i for i in range(41)]:   # body angle: shoulders at arm's reach above the floor
        root.matrix_basis = Matrix.Identity(4)
        kit.update()
        B.orient(rig, rot=[("X", ang)], hip=(0, 0.0, 0.5))
        _floor_feet(rig, body)
        sh = (kit.joint(rig, "upperarm01.L").z + kit.joint(rig, "upperarm01.R").z) / 2
        err = abs(sh - (reach - 0.005))
        if best is None or err < best[0]:
            best = (err, ang)
    root.matrix_basis = Matrix.Identity(4)
    kit.update()
    B.orient(rig, rot=[("X", best[1])], hip=(0, 0.0, 0.5))
    _floor_feet(rig, body)
    print("PUSHUP angle", best[1], "reach", round(reach, 3))
    sh = {sd: kit.joint(rig, f"upperarm01.{sd}") for sd in "LR"}
    for sd, s in (("L", 1), ("R", -1)):
        # palm centre a little in front of the shoulder joint puts the wrist right under it
        B.hand_flat(rig, sd, (s * 0.25, sh[sd].y - 0.03, 0.0), normal=(0, 0, 1), finger_dir=(s * 0.1, -1, 0),
                    elbow=(s * 0.6, sh[sd].y + 0.25, 0.3))
    # arms are locked straight: pivot the whole body about the toes until the heels of the hands
    # just touch the floor (toes stay planted)
    import math
    pb = rig.pose.bones["root"]
    mw = rig.matrix_world
    for _ in range(4):
        skin = B.posed_skin(body, every=1)
        hy = B.hips(rig).y
        hand_low = min((p for p in skin.values() if p.y < hy - 0.3), key=lambda p: p.z)
        toe = min((p for p in skin.values() if p.y > hy + 0.45), key=lambda p: p.z)
        if abs(hand_low.z) < 0.002:
            break
        ang = math.atan2(-hand_low.z, toe.y - hand_low.y)   # raise the hand end by -z
        R = (Matrix.Translation(toe) @ Matrix.Rotation(-ang, 4, "X") @ Matrix.Translation(-toe))
        pb.matrix = mw.inverted() @ R @ mw @ pb.matrix
        kit.update()
        skin = B.posed_skin(body, every=1)
        kit.move_root(rig, Vector((0, 0, -min(p.z for p in skin.values() if p.y > hy + 0.45))))
        kit.update()
    B.look(rig, pitch=-15)
    return dict(yaw=-80, pitch=8, target=(0, 0.1, 0.45))
