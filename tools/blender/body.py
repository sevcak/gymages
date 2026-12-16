"""Whole-body posing on top of kit: place the hips, pin feet and hands, level the feet, settle on pads.

World: Z up, metres, athlete faces -Y, his left = +X. The rig's root bone sits at the hips
(rest head ~ (0, 0.058, 1.01)), so rotating it turns the whole body about the hips.
Rest: ankle (foot bone head) ~ (+-0.21, -0.01, 0.077); the sole is on z = 0.

Typical use in a pose function:
    body.orient(rig, rot=[("X", 40)], hip=(0, 0.1, 0.95))   # lean forward 40 deg, hips here
    body.leg(rig, "L", ankle=(0.2, -0.01, 0.077), knee=(0.3, -1, 0.5))
    body.feet_flat(rig)
"""
import math

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

import kit

ANKLE_Z = 0.077          # ankle height above the sole when the foot is flat
CONTACTS = []            # registered body-on-support contacts, checked by the audit
HANDS_FLAT = {}          # side -> (point, normal) of an open-hand contact, checked by the audit


# ----------------------------------------------------------------- hips -----
def orient(rig, rot=(), hip=None):
    """rot: [(world axis, deg), ...] applied in order about the hips. hip: where the hips go (root head).
    Leaning forward (top toward -Y) = ("X", +deg). Lying on the back, head toward +Y: ("X", -90)."""
    for axis, deg in rot:
        kit.rotate(rig, "root", axis, deg)
    if hip is not None:
        kit.move_root(rig, Vector(hip) - kit.joint(rig, "root"))


def hips(rig):
    return kit.joint(rig, "root")


# ---------------------------------------------------------- limbs (IK) -----
def _aim_pole(rig, side, kind, mid_bone, root_bone, end_bone):
    """The IK pole angle that makes the middle joint really point at the pole (the rig's bone rolls
    make the stock -90 deg miss by ~20 deg): coarse-to-fine search on the measured miss."""
    con = next(c for c in rig.pose.bones[f"lowerleg02.{side}" if kind == "leg" else f"lowerarm02.{side}"].constraints
               if c.type == "IK")

    def miss(ang):
        con.pole_angle = math.radians(ang)
        kit.update()
        h, a = kit.joint(rig, f"{root_bone}.{side}"), kit.joint(rig, f"{end_bone}.{side}")
        k = kit.joint(rig, f"{mid_bone}.{side}")
        p = con.pole_target.location
        ax = (a - h).normalized()
        kd = (k - h) - ax * (k - h).dot(ax)
        pd = (p - h) - ax * (p - h).dot(ax)
        return kd.angle(pd) if kd.length > 1e-5 and pd.length > 1e-5 else 0.0
    best = min(range(-180, 180, 15), key=miss)
    for step in (5, 1):
        best = min((best + i * step for i in range(-3, 4)), key=miss)
    miss(best)
    return best


def leg(rig, side, ankle, knee):
    """Ankle (foot bone head) at `ankle`; the knee points toward world point `knee`."""
    t = kit.ik(rig, side, "leg", ankle, knee)
    _aim_pole(rig, side, "leg", "lowerleg01", "upperleg01", "foot")
    return t


def arm(rig, side, wrist, elbow):
    """Wrist at `wrist`; the elbow points toward world point `elbow`."""
    t = kit.ik(rig, side, "arm", wrist, elbow)
    _aim_pole(rig, side, "arm", "lowerarm01", "upperarm01", "wrist")
    return t


def _rest_world(rig, bone):
    return rig.matrix_world @ rig.data.bones[bone].matrix_local


def set_world_rot(rig, bone, rot_world):
    """Give a pose bone this world rotation (3x3), keeping its head where it is."""
    pb = rig.pose.bones[bone]
    head = pb.matrix.translation.copy()
    inv = rig.matrix_world.inverted().to_3x3()
    m = (inv @ rot_world @ rig.matrix_world.to_3x3()).to_4x4()
    m.translation = head
    pb.matrix = m
    kit.update()


def foot(rig, side, pitch=0.0, yaw=0.0, roll=0.0):
    """Foot in its rest (flat, toes forward) world orientation, then turned:
    pitch > 0 lifts the toes (dorsiflexion), yaw > 0 turns the toes outward, roll > 0 lifts the outer edge."""
    s = 1 if side == "L" else -1
    R = _rest_world(rig, f"foot.{side}").to_3x3()
    turn = (Matrix.Rotation(math.radians(s * yaw), 3, "Z") @
            Matrix.Rotation(math.radians(-pitch), 3, "X") @
            Matrix.Rotation(math.radians(-s * roll), 3, "Y"))
    for _ in range(2):   # the IK parent re-evaluates once after the first set
        set_world_rot(rig, f"foot.{side}", turn @ R)


def foot_flex(rig, side, deg):
    """Keep the foot's natural (rest) angle to the shin, then point it: deg > 0 points the toes
    (plantar flexion, e.g. hanging or on tiptoe), deg < 0 pulls them toward the shin.
    Use this for every foot that is NOT standing flat on the floor."""
    if deg:
        kit.rotate(rig, f"foot.{side}", _bone_side_axis(rig, f"foot.{side}"), FOOT_FLEX_SIGN * deg)


FOOT_FLEX_SIGN = 1


def feet_flat(rig, yaw=0.0):
    for sd in "LR":
        foot(rig, sd, yaw=yaw)


def look(rig, pitch=0.0, yaw=0.0):
    """Head relative to the torso: pitch > 0 = chin down, yaw > 0 = toward his left."""
    ax = (kit.joint(rig, "neck01") - kit.joint(rig, "head")).cross(Vector((0, 0, 1)))
    for b in ("neck01", "neck02", "head"):
        if pitch:
            side_ax = _bone_side_axis(rig, "neck01")
            kit.rotate(rig, b, side_ax, pitch / 3)
        if yaw:
            kit.rotate(rig, b, (kit.joint(rig, "head") - kit.joint(rig, "neck01")).normalized(), yaw / 3)


def _bone_side_axis(rig, bone):
    """World axis pointing to his left through this bone's frame (for flexing the chain forward)."""
    m = (rig.matrix_world @ rig.pose.bones[bone].matrix).to_3x3()
    return (m @ Vector((1, 0, 0))).normalized()


def bend_torso(rig, deg, twist=0.0, side_bend=0.0):
    """Flex the spine forward (deg > 0, rounding) or back (deg < 0) about his own left axis."""
    bones = ("spine05", "spine04", "spine03", "spine02", "spine01")
    for b in bones:
        if deg:
            kit.rotate(rig, b, _bone_side_axis(rig, "spine05"), deg / len(bones))
        if twist:
            up = (kit.joint(rig, "spine01") - kit.joint(rig, "spine05")).normalized()
            kit.rotate(rig, b, up, twist / len(bones))
        if side_bend:
            fwd = _bone_side_axis(rig, "spine05").cross((kit.joint(rig, "spine01") - kit.joint(rig, "spine05")).normalized())
            kit.rotate(rig, b, fwd, side_bend / len(bones))


# ------------------------------------------------------- posed skin -----
def posed_skin(body, every=1):
    """World positions of the visible skin (body group), posed, without subdivision."""
    mods = [(m, m.show_viewport) for m in body.modifiers if m.type in ("SUBSURF", "MASK")]
    for m, _ in mods:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    bi = body.vertex_groups["body"].index
    pts = {}
    for v in list(body.data.vertices)[::every]:
        if any(g.group == bi and g.weight > 0.5 for g in v.groups):
            pts[v.index] = body.matrix_world @ me.vertices[v.index].co
    ev.to_mesh_clear()
    for m, sv in mods:
        m.show_viewport = sv
    kit.update()
    return pts


def _bvh(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    return BVHTree.FromObject(obj.evaluated_get(dg), dg, epsilon=0.0), obj.matrix_world.copy()


def _inside(tree, p, dirs=((0, 0, 1), (0.577, 0.577, 0.577), (-0.7, 0.1, -0.7))):
    """Ray parity in three directions: inside a closed mesh only if every ray crosses it an odd number of times."""
    for d in dirs:
        d = Vector(d).normalized()
        o, n = p.copy(), 0
        for _ in range(16):
            loc, _nrm, _i, _dist = tree.ray_cast(o, d)
            if loc is None:
                break
            n += 1
            o = loc + d * 1e-5
        if n % 2 == 0:
            return False
    return True


def penetration(pts, objs):
    """Deepest skin point inside any of objs (m, > 0 means inside) and how many points are inside >2 mm."""
    worst, n_in = 0.0, 0
    for o in objs:
        tree, mw = _bvh(o)
        inv = mw.inverted()
        bb = [inv @ Vector(c) for c in []]
        corners = [Vector(c) for c in o.bound_box]
        lo = Vector([min(c[i] for c in corners) for i in range(3)])
        hi = Vector([max(c[i] for c in corners) for i in range(3)])
        for p in pts:
            lp = inv @ p
            if not all(lo[i] - 1e-4 <= lp[i] <= hi[i] + 1e-4 for i in range(3)):
                continue
            if not _inside(tree, lp):
                continue
            loc = tree.find_nearest(lp)[0]
            depth = (mw.to_3x3() @ (loc - lp)).length
            worst = max(worst, depth)
            n_in += depth > 0.002
    return worst, n_in


def settle(rig, body, supports, direction=(0, 0, -1), sink=0.010, step=0.004, max_move=0.4):
    """Move the hips along `direction` until the body rests on `supports` (pads, floor blocks),
    sinking `sink` metres into them (padding compresses). Moves away if already too deep.
    Pinned IK targets (feet, hands) stay where they are. Records the contact for the audit."""
    d = Vector(direction).normalized()
    moved = 0.0
    sk = lambda: penetration(list(posed_skin(body, every=3).values()), supports)[0]
    pen = sk()
    while pen > sink + 0.002 and moved > -max_move:   # too deep: back out
        kit.move_root(rig, -d * step)
        moved -= step
        pen = sk()
    while pen < sink and moved < max_move:              # not touching yet: come down
        kit.move_root(rig, d * step)
        moved += step
        pen = sk()
    CONTACTS.append(dict(supports=[o.name for o in supports], sink=sink))
    return dict(moved=round(moved, 3), sink_mm=round(pen * 1000, 1))


# --------------------------------------------------------- open hands -----
def hand_flat(rig, side, point, normal=(0, 0, 1), finger_dir=(0, -1, 0), elbow=None, spread=True):
    """Open hand pressed on a surface: palm faces -normal at `point` (under the palm centre),
    fingers along finger_dir. The arm IK puts the wrist where that palm needs it."""
    n = Vector(normal).normalized()
    f = (Vector(finger_dir) - n * Vector(finger_dir).dot(n)).normalized()
    s = 1 if side == "L" else -1
    # fingers straight, thumb relaxed alongside
    kit._reset_hand(rig, side)
    w = kit.joint(rig, f"wrist.{side}")
    elbow = elbow or (w + Vector((s * 0.3, 0.2, 0.3)))
    t = kit.ik(rig, side, "arm", w, elbow)
    kit.orient_hand(rig, side, -n, f)
    for _ in range(4):
        kit.orient_hand(rig, side, -n, f)
        palm = _palm_centre(rig, side)
        err = Vector(point) - palm
        # keep the palm a skin thickness above the surface
        err += n * 0.012
        if err.length < 0.002:
            break
        t.location = t.location + err
        kit.update()
    kit.orient_hand(rig, side, -n, f)
    _flatten_fingers(rig, side, n)
    HANDS_FLAT[side] = (Vector(point), n)
    return t


def _flatten_fingers(rig, side, n, lift_deg=4.0):
    """Lay every finger (thumb included) along the surface: remove each segment's dip toward the
    surface (keep a few degrees of natural lift), proximal to distal."""
    n = Vector(n).normalized()
    mw = rig.matrix_world
    for f in range(1, 6):
        for k in (1, 2, 3):
            pb = rig.pose.bones.get(f"finger{f}-{k}.{side}")
            if pb is None:
                continue
            kit.update()
            M = mw @ pb.matrix
            head = M.translation.copy()
            d = (M.to_3x3() @ Vector((0, 1, 0))).normalized()
            flat = d - n * d.dot(n)
            if flat.length < 1e-4:
                continue
            flat.normalize()
            want = (flat * math.cos(math.radians(lift_deg)) + n * math.sin(math.radians(lift_deg))).normalized()
            if d.dot(n) >= want.dot(n):
                continue   # already level or lifted
            R = d.rotation_difference(want).to_matrix().to_4x4()
            newM = Matrix.Translation(head) @ R @ Matrix.Translation(-head) @ M
            pb.matrix = mw.inverted() @ newM
    kit.update()


def _palm_centre(rig, side):
    """Middle of the palm (between the wrist and the knuckles)."""
    a = kit.joint(rig, f"wrist.{side}")
    b = kit.joint(rig, f"finger3-1.{side}")
    return a.lerp(b, 0.55)


def thigh_gap(body, rig, sd, surface_z, bins=6):
    """Thigh underside vs a horizontal seat at surface_z: lowest skin point per slice from hip to knee,
    in mm (negative = sinking into the pad)."""
    gi = {body.vertex_groups[n].index for n in (f"upperleg01.{sd}", f"upperleg02.{sd}") if n in body.vertex_groups}
    h, k = kit.joint(rig, f"upperleg01.{sd}"), kit.joint(rig, f"lowerleg01.{sd}")
    ax = k - h
    L = ax.length
    ax.normalize()
    lows = [None] * bins
    for i, p in posed_skin(body, every=1).items():
        if not any(g.group in gi and g.weight > 0.5 for g in body.data.vertices[i].groups):
            continue
        t = (p - h).dot(ax) / L
        if 0 <= t < 1:
            j = int(t * bins)
            if lows[j] is None or p.z < lows[j]:
                lows[j] = p.z
    return [None if z is None else round((z - surface_z) * 1000) for z in lows]
