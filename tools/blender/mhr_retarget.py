"""Retarget a SAM 3D Body pose (MHR skeleton, exported as GLB by tools/comfy/client.py pose) onto the
MPFB athlete rig.

    import mhr_retarget as R
    mhr = R.load("build/poses/leg_extension_100.glb")   # reads the GLB, removes it from the scene again
    R.apply(rig, mhr)                                  # poses the rig (FK, no IK)
    R.face(rig, forward=(0, -1, 0))                    # turn the whole body to face -Y
    print(R.report(rig, mhr))                          # per-segment direction error vs the source (deg)

Method: for each mapped bone, D = (MHR posed world rotation) @ (MHR rest world rotation)^-1 is the rotation
the source applied to that bone. The MPFB bone gets  D @ C @ (MPFB rest world rotation), where C is the
swing that turns the MPFB rest bone direction onto the MHR rest bone direction (both rigs rest facing -Y,
left = +X, but the arms hang differently). Unmapped bones (twist bones, pelvis, shoulder01, neck02/03,
fingers) keep their rest pose relative to the parent.

MHR joint indices: GLB bone_NNN = pred_joint_coords[NNN]; 0 = body_world, then MHR's 126 joints in order.
"""
import math

import bpy
from mathutils import Matrix, Quaternion, Vector

import kit

# MPFB bone -> (MHR joint, MHR child joint used for the rest direction)
MAP = {
    "root": (1, None),
    "spine05": (34, 35), "spine04": (35, 36), "spine03": (35, 36), "spine02": (36, 37), "spine01": (37, 110),
    "neck01": (110, 113), "head": (113, 126),
    "upperleg01.L": (2, 3), "lowerleg01.L": (3, 4), "foot.L": (4, 8),
    "upperleg01.R": (18, 19), "lowerleg01.R": (19, 20), "foot.R": (20, 24),
    "clavicle.L": (74, 75), "upperarm01.L": (75, 76), "lowerarm01.L": (76, 78), "wrist.L": (78, 88),
    "clavicle.R": (38, 39), "upperarm01.R": (39, 40), "lowerarm01.R": (40, 42), "wrist.R": (42, 52),
}
# MPFB bone -> MPFB bone whose rest head ends the segment (for the rest direction); missing = own tail
MP_END = {
    "spine01": "neck01", "neck01": "head",
    "upperleg01.L": "lowerleg01.L", "lowerleg01.L": "foot.L",
    "upperleg01.R": "lowerleg01.R", "lowerleg01.R": "foot.R",
    "clavicle.L": "upperarm01.L", "upperarm01.L": "lowerarm01.L", "lowerarm01.L": "wrist.L",
    "clavicle.R": "upperarm01.R", "upperarm01.R": "lowerarm01.R", "lowerarm01.R": "wrist.R",
}
# MPFB bones whose direction should end up along a source segment, for the report:
# (MPFB head bone, MPFB end bone, MHR head joint, MHR end joint)
SEGMENTS = {
    "thigh.L": ("upperleg01.L", "lowerleg01.L", 2, 3), "shin.L": ("lowerleg01.L", "foot.L", 3, 4),
    "thigh.R": ("upperleg01.R", "lowerleg01.R", 18, 19), "shin.R": ("lowerleg01.R", "foot.R", 19, 20),
    "upperarm.L": ("upperarm01.L", "lowerarm01.L", 75, 76), "forearm.L": ("lowerarm01.L", "wrist.L", 76, 78),
    "upperarm.R": ("upperarm01.R", "lowerarm01.R", 39, 40), "forearm.R": ("lowerarm01.R", "wrist.R", 40, 42),
    "trunk": ("spine05", "neck01", 34, 110),
}


def load(path):
    """{joint index: dict(rest=3x3, pose=3x3, rest_head=Vector, pose_head=Vector)} from a SAM 3D Body GLB."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == "ARMATURE")
    bpy.context.scene.frame_set(0)
    bpy.context.view_layer.update()
    mw = arm.matrix_world
    out = {}
    for b in arm.data.bones:
        i = int(b.name.split("_")[-1])
        pb = arm.pose.bones[b.name]
        out[i] = dict(rest=(mw @ b.matrix_local).to_3x3().normalized(),
                      pose=(mw @ pb.matrix).to_3x3().normalized(),
                      rest_head=(mw @ b.head_local).copy(), pose_head=(mw @ pb.head).copy())
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    for a in [a for a in bpy.data.actions if a.users == 0]:
        bpy.data.actions.remove(a)
    return out


def _swing(a, b):
    """Shortest rotation (3x3) taking direction a onto direction b."""
    return a.normalized().rotation_difference(b.normalized()).to_matrix()


def _order(rig):
    """Mapped bones, parents before children."""
    depth = lambda n: len(rig.data.bones[n].parent_recursive)
    return sorted((n for n in MAP if n in rig.data.bones), key=depth)


def apply(rig, mhr):
    mw3 = rig.matrix_world.to_3x3()
    for pb in rig.pose.bones:                       # start from rest
        pb.matrix_basis = Matrix.Identity(4)
    kit.update()
    for name in _order(rig):
        j, child = MAP[name]
        src = mhr[j]
        D = src["pose"] @ src["rest"].inverted()
        b = rig.data.bones[name]
        rest_w = mw3 @ b.matrix_local.to_3x3()
        if child is not None:
            end = MP_END.get(name)
            mp_dir = mw3 @ ((rig.data.bones[end].head_local if end else b.tail_local) - b.head_local)
            mh_dir = mhr[child]["rest_head"] - src["rest_head"]
            C = _swing(mp_dir, mh_dir)
        else:
            C = Matrix.Identity(3)
        _set_world_rot(rig, name, D @ C @ rest_w)


def _set_world_rot(rig, bone, rot_world):
    pb = rig.pose.bones[bone]
    head = pb.matrix.translation.copy()
    inv = rig.matrix_world.inverted().to_3x3()
    m = (inv @ rot_world).to_4x4()
    m.translation = head
    pb.matrix = m
    kit.update()


def face(rig, forward=(0, -1, 0)):
    """Turn the posed body about world Z so the pelvis faces `forward` (its left hip toward forward x Z)."""
    l, r = kit.joint(rig, "upperleg01.L"), kit.joint(rig, "upperleg01.R")
    left = l - r
    left.z = 0
    want = Vector(forward).cross(Vector((0, 0, 1))) * -1      # facing -Y => left = +X
    ang = math.atan2(left.x * want.y - left.y * want.x, left.dot(want))
    kit.rotate(rig, "root", "Z", math.degrees(ang))
    kit.update()
    return math.degrees(ang)


def _plane_normal(pts, toward):
    """Unit normal of the best-fit plane through pts, pointing to the side of `toward`."""
    import numpy as np
    P = np.array([list(p) for p in pts])
    c = P.mean(axis=0)
    n = Vector(np.linalg.svd(P - c)[2][-1])
    return n if n.dot(Vector(toward) - Vector(c)) > 0 else -n


def _foot_normal(rig, sd):
    """Sole normal: the rest pose stands with flat soles, so it is world +Z carried by the foot bone's
    rotation away from rest."""
    b, pb = rig.data.bones[f"foot.{sd}"], rig.pose.bones[f"foot.{sd}"]
    mw = rig.matrix_world.to_3x3()
    delta = (mw @ pb.matrix.to_3x3()) @ (mw @ b.matrix_local.to_3x3()).inverted()
    return (delta @ Vector((0, 0, 1))).normalized()


# How to find "up" for each support type: the body part that rests on something level.
#   feet       both soles flat on the floor (standing, squats, deadlifts, lunges)
#   thighs     seated on a flat seat: plane of hips + knees, up toward the head
#   back       lying face up on a flat bench/floor: plane of shoulders + hips, up toward the chest
#   front      lying face down: plane of shoulders + hips, up toward the back
#   plank      hands and toes on the floor (push-up): plane of wrists + balls of the feet
#   knees_hands  kneeling on the floor, hands on the floor/wheel: plane of knees + wrists
#   sit_floor  sitting on the floor, heels down: plane of hips + ankles
#   shoulders_feet  bridge: shoulders and feet on the floor
#   hang       hanging from a bar: wrists straight above the pelvis
#   upright    body vertical: ankles straight below the neck (calf raises on the toes)
#   none       keep the camera's up (eye-level photo)
def up_vector(rig, rule):
    J = lambda b: kit.joint(rig, b)
    mid = lambda a, b: (J(a) + J(b)) / 2
    head, pelvis = J("head"), J("root")
    if rule == "feet":
        return (_foot_normal(rig, "L") + _foot_normal(rig, "R")).normalized()
    if rule == "thighs":
        return _plane_normal([J("upperleg01.L"), J("upperleg01.R"), J("lowerleg01.L"), J("lowerleg01.R")], head)
    if rule in ("back", "front"):
        pts = [J("upperarm01.L"), J("upperarm01.R"), J("upperleg01.L"), J("upperleg01.R")]
        sh = mid("upperarm01.L", "upperarm01.R")
        left = J("upperarm01.L") - J("upperarm01.R")
        chest = (pelvis - sh).cross(left)              # points to the front of the body (facing -Y at rest)
        n = _plane_normal(pts, sh + chest)
        return n if rule == "back" else -n
    if rule == "plank":
        return _plane_normal([J("wrist.L"), J("wrist.R"), J("toe1-1.L"), J("toe1-1.R")], pelvis)
    if rule == "knees_hands":
        return _plane_normal([J("wrist.L"), J("wrist.R"), J("lowerleg01.L"), J("lowerleg01.R")], pelvis)
    if rule == "kneel":     # kneeling upright or bent over: shins flat on the floor
        return _plane_normal([J("lowerleg01.L"), J("lowerleg01.R"), J("foot.L"), J("foot.R")], head)
    if rule == "sit_floor":
        return _plane_normal([J("upperleg01.L"), J("upperleg01.R"), J("foot.L"), J("foot.R")], head)
    if rule == "shoulders_feet":
        return _plane_normal([J("upperarm01.L"), J("upperarm01.R"), J("foot.L"), J("foot.R")], pelvis)
    if rule == "hang":
        return (mid("wrist.L", "wrist.R") - pelvis).normalized()
    if rule == "hang_chest":    # inverted row: the bar is straight above the chest / shoulders
        return (mid("wrist.L", "wrist.R") - mid("upperarm01.L", "upperarm01.R")).normalized()
    if rule == "upright":
        return (J("neck01") - mid("foot.L", "foot.R")).normalized()
    if rule == "stand":
        com = center_of_mass(rig)
        if LOAD:          # weight held in the hands, as a fraction of body mass
            com = (com + mid("wrist.L", "wrist.R") * LOAD) / (1 + LOAD)
        return (com - support_center(rig)).normalized()
    if rule == "stand_one":     # balancing on the lower foot (the other leg is working)
        sd = "L" if J("foot.L").z < J("foot.R").z else "R"
        sup = J(f"foot.{sd}").lerp(J(f"toe1-1.{sd}"), 0.5)
        return (center_of_mass(rig) - sup).normalized()
    if rule == "supine_line":   # body face up along the heels -> neck line (pitch then raises the head end)
        L = (J("neck01") - mid("foot.L", "foot.R")).normalized()
        b, pb = rig.data.bones["spine03"], rig.pose.bones["spine03"]
        mw = rig.matrix_world.to_3x3()
        f = ((mw @ pb.matrix.to_3x3()) @ (mw @ b.matrix_local.to_3x3()).inverted()) @ Vector((0, -1, 0))
        return (f - L * f.dot(L)).normalized()
    if rule == "balance_seat":  # sitting on the floor balanced on the buttocks (feet may be up)
        sup = mid("upperleg01.L", "upperleg01.R")
        return (center_of_mass(rig) - sup).normalized()
    if rule == "lunge":         # both balls of the feet on one floor, front sole as flat as that allows
        fl, fr = J("foot.L"), J("foot.R")
        fwd = (J("toe1-1.L") - fl + J("toe1-1.R") - fr)
        front = "L" if (fl - fr).dot(fwd) > 0 else "R"
        rear = "R" if front == "L" else "L"
        d = (J(f"toe1-1.{rear}") - J(f"toe1-1.{front}")).normalized()
        n = _foot_normal(rig, front)
        return (n - d * n.dot(d)).normalized()
    return Vector((0, 0, 1))


LOAD = 0.0   # set by the caller before level(rig, "stand"): load in the hands / body mass


# segment mass fractions (Dempster/Winter) and where along the segment its centre of mass lies
_MASS = [  # (from bone, to bone or None = own tail, fraction from the 'from' end, mass fraction)
    ("root", "neck01", 0.5, 0.497), ("head", None, 0.5, 0.081),
    ("upperarm01.L", "lowerarm01.L", 0.436, 0.028), ("upperarm01.R", "lowerarm01.R", 0.436, 0.028),
    ("lowerarm01.L", "wrist.L", 0.43, 0.016), ("lowerarm01.R", "wrist.R", 0.43, 0.016),
    ("wrist.L", None, 0.5, 0.006), ("wrist.R", None, 0.5, 0.006),
    ("upperleg01.L", "lowerleg01.L", 0.433, 0.1), ("upperleg01.R", "lowerleg01.R", 0.433, 0.1),
    ("lowerleg01.L", "foot.L", 0.433, 0.0465), ("lowerleg01.R", "foot.R", 0.433, 0.0465),
    ("foot.L", "toe1-1.L", 0.5, 0.0145), ("foot.R", "toe1-1.R", 0.5, 0.0145),
]


def center_of_mass(rig):
    tot, s = 0.0, Vector()
    for a, b, f, m in _MASS:
        pa = kit.joint(rig, a)
        pb = kit.joint(rig, b) if b else kit.joint(rig, a, tail=True)
        s += pa.lerp(pb, f) * m
        tot += m
    return s / tot


def support_center(rig):
    """Middle of the two feet: halfway between each ankle and the ball of the foot."""
    pts = [kit.joint(rig, f"foot.{sd}").lerp(kit.joint(rig, f"toe1-1.{sd}"), 0.5) for sd in "LR"]
    return (pts[0] + pts[1]) / 2


def flatten_feet(rig, max_deg=25.0):
    """Turn each foot at the ankle so its sole is flat on the floor (world +Z). A foot tilted more than
    max_deg is left alone: that is a deliberate heel raise (calf raise, rear foot of a lunge)."""
    out = {}
    for sd in "LR":
        n = _foot_normal(rig, sd)
        ang = math.degrees(n.angle(Vector((0, 0, 1))))
        out[sd] = round(ang, 1)
        if 0.5 < ang <= max_deg:
            q = n.rotation_difference(Vector((0, 0, 1)))
            kit.rotate(rig, f"foot.{sd}", q.axis, math.degrees(q.angle))
    return out


def symmetrize_arms(rig, w=0.5):
    """Make the two arms mirror images (average of the right arm and the mirrored left arm), in the body's
    own frame (rest: X = his left). For two-handed symmetric lifts where the photo or the fit came out
    lopsided. w = weight of the right arm in the average."""
    mw3 = rig.matrix_world.to_3x3()
    rb, rp = rig.data.bones["root"], rig.pose.bones["root"]
    Droot = (mw3 @ rp.matrix.to_3x3()) @ (mw3 @ rb.matrix_local.to_3x3()).inverted()
    M = Matrix(((-1, 0, 0), (0, 1, 0), (0, 0, 1)))
    for b in ("clavicle", "upperarm01", "lowerarm01", "wrist"):
        L, Rr = f"{b}.L", f"{b}.R"
        wl = Droot.inverted() @ (mw3 @ rig.pose.bones[L].matrix.to_3x3())
        wr = Droot.inverted() @ (mw3 @ rig.pose.bones[Rr].matrix.to_3x3())
        ml = (M @ wl @ M).to_quaternion()
        qr = wr.to_quaternion()
        if ml.dot(qr) < 0:
            ml.negate()
        avg = ml.slerp(qr, w).to_matrix()
        _set_world_rot(rig, Rr, Droot @ avg)
        _set_world_rot(rig, L, Droot @ (M @ avg @ M))


def blend(m0, m1, t):
    """A pose part-way from m0 (start photo) to m1 (end photo): per-joint slerp of the world rotations.
    For an end frame that over-does the movement (the row pulled too far): t = 0.7 is 70% of the rep."""
    out = {}
    for j in m1:
        a, b = m0[j]["pose"].to_quaternion(), m1[j]["pose"].to_quaternion()
        if a.dot(b) < 0:
            a.negate()
        out[j] = dict(m1[j], pose=a.slerp(b, t).to_matrix())
    return out


def spread_shoulders(rig, share=0.4):
    """Move `share` of each upper arm's rotation (beyond its rest attachment to the clavicle chain) into
    shoulder01, then restore the arm's world directions. With shoulder01 left at rest the whole bend
    happens at one joint and the skinned deltoid collapses (arms overhead or far behind the trunk read as
    dislocated). The bone directions stay exactly as retargeted; only the skin blend changes."""
    mw3 = rig.matrix_world.to_3x3()
    world = lambda n: mw3 @ rig.pose.bones[n].matrix.to_3x3()
    rest = lambda n: mw3 @ rig.data.bones[n].matrix_local.to_3x3()
    for sd in "LR":
        arm = [f"upperarm01.{sd}", f"lowerarm01.{sd}", f"wrist.{sd}"]
        keep = {n: world(n).copy() for n in arm}
        sh = f"shoulder01.{sd}"
        # where the upper arm would point if it stayed at rest relative to shoulder01
        attached = world(sh) @ rest(sh).inverted() @ rest(arm[0])
        delta = (keep[arm[0]] @ attached.inverted()).to_quaternion()
        part = Quaternion().slerp(delta, share).to_matrix()
        _set_world_rot(rig, sh, part @ world(sh))
        for n in arm:
            _set_world_rot(rig, n, keep[n])


def level(rig, rule="none", extra_pitch=0.0):
    """Rotate the whole body (about the pelvis) so the support named by `rule` is level, i.e. its "up"
    becomes world +Z. extra_pitch tilts the support afterwards about the body's side axis (deg; e.g. an
    incline/decline bench). Returns the correction angle in degrees."""
    up = up_vector(rig, rule)
    q = up.rotation_difference(Vector((0, 0, 1)))
    ang = math.degrees(q.angle)
    if ang > 1e-3:
        kit.rotate(rig, "root", q.axis, ang)
    if extra_pitch:     # positive = head end up, negative = head end down (decline)
        side = kit.joint(rig, "upperleg01.L") - kit.joint(rig, "upperleg01.R")
        side.z = 0
        z0 = kit.joint(rig, "head").z
        kit.rotate(rig, "root", side.normalized(), abs(extra_pitch))
        if (kit.joint(rig, "head").z - z0) * extra_pitch < 0:
            kit.rotate(rig, "root", side.normalized(), -2 * abs(extra_pitch))
    kit.update()
    return ang


def report(rig, mhr):
    """Angle (deg) between each MPFB segment and the source segment, after removing the global rotation
    (measured in the frame of the pelvis), plus knee/elbow flexion on both rigs."""
    # best-fit global rotation (Kabsch on unit segment directions), then per-segment residuals
    import numpy as np
    U, V = [], []
    for seg, (a, b, ja, jb) in SEGMENTS.items():
        U.append(list((kit.joint(rig, b) - kit.joint(rig, a)).normalized()))
        V.append(list((mhr[jb]["pose_head"] - mhr[ja]["pose_head"]).normalized()))
    U, V = np.array(U), np.array(V)
    W, _, Zt = np.linalg.svd(V.T @ U)
    d = np.sign(np.linalg.det(W @ Zt))
    Rm = W @ np.diag([1, 1, d]) @ Zt            # rotates rig directions onto source directions
    out = {}
    for (seg, _), u, v in zip(SEGMENTS.items(), U, V):
        c = float(np.clip((Rm @ u) @ v, -1, 1))
        out[seg] = round(math.degrees(math.acos(c)), 1)

    def flex(p0, p1, p2):
        return round(math.degrees((p1 - p0).angle(p2 - p1)), 1)
    P = lambda i: mhr[i]["pose_head"]
    for sd, (h, k, a), (sh, el, wr) in (("L", (2, 3, 4), (75, 76, 78)), ("R", (18, 19, 20), (39, 40, 42))):
        out[f"knee_flex.{sd}"] = dict(source=flex(P(h), P(k), P(a)),
                                      rig=flex(*(kit.joint(rig, f"{x}.{sd}") for x in ("upperleg01", "lowerleg01", "foot"))))
        out[f"elbow_flex.{sd}"] = dict(source=flex(P(sh), P(el), P(wr)),
                                       rig=flex(*(kit.joint(rig, f"{x}.{sd}") for x in ("upperarm01", "lowerarm01", "wrist"))))
    return out