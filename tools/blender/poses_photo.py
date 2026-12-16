"""Exercises posed from photos (SAM 3D Body GLBs, see tools/photo_batch.py), with the equipment built
around the posed body.

Render one:  blender -b --python tools/blender/render.py -- photo:<slug>:<frame> [out.svg]

Every scene is: pose from build/poses/<slug>_<frame>.glb -> level (mapping.json "level") -> face -Y ->
lowest skin point on z = LIFT -> props. Props never move the body except the grips (kit.grip_bar seats
the bar in the fist with a small IK correction of the arm).

World: Z up, metres, body faces -Y (when upright), his left = +X.
"""
import json
import math
import pathlib

import bpy
from mathutils import Matrix, Vector

import body as B
import gear as G
import kit
import machines as M
import mhr_retarget as R

ROOT = kit.ROOT
MAPPING = json.loads((ROOT / "refs" / "photos" / "mapping.json").read_text())
SINK = 0.012          # skin pressed into pads

# ----------------------------------------------------------------------------- regions -----
REGIONS = {
    "torso": ["spine01", "spine02", "spine03", "spine04", "spine05", "clavicle.L", "clavicle.R",
              "shoulder01.L", "shoulder01.R", "breast.L", "breast.R"],
    "upper_back": ["spine01", "spine02", "spine03", "clavicle.L", "clavicle.R", "shoulder01.L", "shoulder01.R"],
    "seat": ["pelvis.L", "pelvis.R", "upperleg01.L", "upperleg01.R", "root"],
    "thighs": ["upperleg01.L", "upperleg01.R", "upperleg02.L", "upperleg02.R"],
    "knees": ["upperleg02.L", "upperleg02.R", "lowerleg01.L", "lowerleg01.R"],
    "shins": ["lowerleg01.L", "lowerleg01.R", "lowerleg02.L", "lowerleg02.R"],
    "lower_shins": ["lowerleg02.L", "lowerleg02.R"],
    "upperarms": ["upperarm01.L", "upperarm01.R", "upperarm02.L", "upperarm02.R"],
    "shoulders": ["shoulder01.L", "shoulder01.R", "clavicle.L", "clavicle.R"],
    "head": ["head", "neck01", "neck02", "neck03"],
    "hips_front": ["pelvis.L", "pelvis.R", "upperleg01.L", "upperleg01.R", "spine05"],
}
for sd in "LR":
    REGIONS[f"foot.{sd}"] = [f"foot.{sd}"] + [f"toe{i}-1.{sd}" for i in range(1, 6)]
    REGIONS[f"shin.{sd}"] = [f"lowerleg01.{sd}", f"lowerleg02.{sd}"]
    REGIONS[f"lower_shin.{sd}"] = [f"lowerleg02.{sd}"]
    REGIONS[f"knee.{sd}"] = [f"upperleg02.{sd}", f"lowerleg01.{sd}"]
    REGIONS[f"thigh.{sd}"] = [f"upperleg01.{sd}", f"upperleg02.{sd}"]
    REGIONS[f"upperarm.{sd}"] = [f"upperarm01.{sd}", f"upperarm02.{sd}"]
REGIONS["feet"] = REGIONS["foot.L"] + REGIONS["foot.R"]
REGIONS["hands"] = [f"{b}.{sd}" for sd in "LR" for b in
                    ["wrist"] + [f"metacarpal{i}" for i in range(1, 5)] + [f"finger{i}-{j}" for i in range(1, 6) for j in (1, 2, 3)]]
_IDX = {}


def region(body, name):
    """Posed skin points (world) of a body region (vertex groups, weight > 0.5)."""
    key = (body.name, name)
    if key not in _IDX:
        gi = {body.vertex_groups[n].index for n in REGIONS[name] if n in body.vertex_groups}
        bi = body.vertex_groups["body"].index
        _IDX[key] = {v.index for v in body.data.vertices
                     if any(g.group == bi and g.weight > 0.5 for g in v.groups)
                     and any(g.group in gi and g.weight > 0.5 for g in v.groups)}
    skin = B.posed_skin(body, every=1)
    return [p for i, p in skin.items() if i in _IDX[key]]


def contact(pts, n, band=0.02):
    """Where a flat pad with face normal n (pointing at the body) first touches these skin points:
    (patch centroid, depth along n)."""
    n = Vector(n).normalized()
    d0 = min(p.dot(n) for p in pts)
    patch = [p for p in pts if p.dot(n) < d0 + band]
    c = sum(patch, Vector()) / len(patch)
    return c - n * (c.dot(n) - d0), d0


# ------------------------------------------------------------------------------ helpers -----
J = lambda rig, b: kit.joint(rig, b)


def mid(rig, a, b):
    return (J(rig, a) + J(rig, b)) / 2


def _rot_from(x, y, z):
    return Matrix((x, y, z)).transposed()


def oriented_pad(center, n, along, length, width=0.3, thick=0.07, name="pad"):
    """Pad whose front face (normal n) is centred at `center`; length runs along `along`."""
    n = Vector(n).normalized()
    y = Vector(along)
    y = (y - n * y.dot(n))
    if y.length < 1e-6:
        y = Vector((0, 1, 0)) - n * n.y
    y.normalize()
    x = y.cross(n)
    c = Vector(center) - n * (thick / 2 - SINK)
    eul = _rot_from(x, y, n).to_euler()
    return G.box(c, (width, length, thick), rot=tuple(math.degrees(a) for a in eul), name=name,
                 bevel=min(0.03, thick * 0.45), segments=4)


def pad_on(body, reg, n, along, length, width=0.3, thick=0.07, name="pad", shift=None):
    c, _ = contact(region(body, reg), n)
    if shift is not None:
        c = c + Vector(shift)
    return oriented_pad(c, n, along, length, width, thick, name), c


def post_down(top, w=0.06, name="post"):
    t = Vector(top)
    if t.z > 0.06:
        return G.square_tube((t.x, t.y, 0.03), t, w=w, name=name)


def roller(body, reg, n, r=0.055, width=0.36, name="roller", shift=None):
    """Foam roller along X touching the region from the side n points from (n = roller -> body)."""
    c, _ = contact(region(body, reg), n)
    if shift is not None:
        c = c + Vector(shift)
    p = c - Vector(n).normalized() * (r - SINK)
    G.tube(p - Vector((width / 2, 0, 0)), p + Vector((width / 2, 0, 0)), r=r, name=name)
    return p


def shoulder_tops(rig, body, band=0.06):
    """Skin on top of the shoulders: torso points within `band` of the highest along the trunk axis.
    (The clavicle/shoulder01 groups are too thinly weighted on this rig to give a region.)"""
    td = trunk_dir(rig)
    pts = region(body, "torso") + region(body, "upperarms")
    top = max(p.dot(td) for p in pts)
    return [p for p in pts if p.dot(td) > top - band]


def trunk_dir(rig):
    return (J(rig, "neck01") - J(rig, "root")).normalized()


def chest_front(rig, bone="spine03"):
    """Direction the chest faces: the rest rig faces -Y, carried by the spine bone's rotation away from rest."""
    b, pb = rig.data.bones[bone], rig.pose.bones[bone]
    mw = rig.matrix_world.to_3x3()
    delta = (mw @ pb.matrix.to_3x3()) @ (mw @ b.matrix_local.to_3x3()).inverted()
    return (delta @ Vector((0, -1, 0))).normalized()


def back_normal(rig):
    """Unit normal of a backrest: perpendicular to the trunk, pointing from the back toward the chest."""
    td, f = trunk_dir(rig), chest_front(rig)
    n = f - td * f.dot(td)
    return n.normalized()


def horiz(v):
    v = Vector((v.x, v.y, 0))
    return v.normalized() if v.length > 1e-6 else Vector((0, 1, 0))


# ------------------------------------------------------------------------------- grips -----
def _arm_ik(rig, sd):
    """IK target at the current wrist with the pole where the elbow already points: no visible change."""
    sh, el, wr = J(rig, f"upperarm01.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"wrist.{sd}")
    m = (sh + wr) / 2
    out = el - m
    if out.length < 1e-4:
        out = Vector((1 if sd == "L" else -1, 0.3, 0))
    return B.arm(rig, sd, wr, el + out.normalized() * 0.5)


def hand_frame(rig, sd):
    K, f, p = kit._hand_frame(rig, sd)
    return K, f, p, f.cross(p).normalized()


def fist_guess(rig, sd):
    """Where a bar would sit if this (open, retargeted) hand closed on it, + the hand's palm/finger dirs."""
    K, f, p, k = hand_frame(rig, sd)
    return K + p * 0.03 + f * 0.012, f, p, k


def grip(rig, sd, point, axis, palm, finger):
    t = _arm_ik(rig, sd)
    info = kit.grip_bar(rig, sd, t, tuple(point), bar_axis=tuple(Vector(axis).normalized()),
                        palm_dir=tuple(palm), finger_dir=tuple(finger))
    print("GRIP", sd, info)


def two_hand_bar(rig):
    """Bar line through both fists: (centre, axis L->R... as +X-ish unit vector, per-hand data)."""
    (pl, fl, ql, _), (pr, fr, qr, _) = fist_guess(rig, "L"), fist_guess(rig, "R")
    ax = (pl - pr).normalized()
    c = (pl + pr) / 2
    return c, ax, dict(L=(pl, fl, ql), R=(pr, fr, qr))


def bar_grips(rig, c, ax, hands, sides="LR", width=None, underhand=False):
    """Grip the bar where each fist is, or at +-width/2 from the centre. grip_bar seats a hand on the
    nearest point of the bar line, so a forced width first moves the wrist along the bar (arm IK, elbow
    kept pointing where it did). underhand: palms turned toward the athlete (chin-up)."""
    for sd in sides:
        p, f, q = hands[sd]
        t = (p - c).dot(ax)
        if width:
            want = math.copysign(width / 2, t)
            if abs(want - t) > 0.01:
                w, el, sh = J(rig, f"wrist.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"upperarm01.{sd}")
                out = el - (sh + w) / 2
                pole = el + (out.normalized() if out.length > 1e-4 else Vector((0, 0, -1))) * 0.5
                B.arm(rig, sd, w + ax * (want - t), pole)
                p, f, q, _ = fist_guess(rig, sd)
            t = want
        if underhand:
            q = horiz(J(rig, "neck01") - c)          # palm faces him
            q = (q - ax * q.dot(ax)).normalized()
        t_ik = _arm_ik(rig, sd)
        info = kit.grip_bar(rig, sd, t_ik, tuple(c + ax * t), bar_axis=tuple(ax), palm_dir=tuple(q),
                            finger_dir=tuple(f), turn_range=180 if underhand else 60)
        print("GRIP", sd, "x", round(t, 3), info)


# --------------------------------------------------------------------------- equipment -----
EZ_PROF = [(-0.6, 0), (-0.31, 0), (-0.23, 1), (-0.13, 0.1), (-0.05, 0.75), (0.05, 0.75), (0.13, 0.1),
           (0.23, 1), (0.31, 0), (0.6, 0)]
EZ_AMP = 0.08


def ez_point(c, ax, k, t):
    """Point on the EZ bar at signed distance t from the centre, and the local bar direction there."""
    for (t0, o0), (t1, o1) in zip(EZ_PROF, EZ_PROF[1:]):
        if t0 <= t <= t1:
            u = (t - t0) / (t1 - t0)
            a, b = c + ax * t0 + k * (o0 * EZ_AMP), c + ax * t1 + k * (o1 * EZ_AMP)
            return a.lerp(b, u), (b - a).normalized()
    return c + ax * t, ax


def barbell_any(c, ax, plate_r=0.19, plates=True, length=1.32, name="Barbell", ez=False, kink=None):
    """Barbell (or EZ bar: ez=True, W-shaped middle bent toward `kink`) centred at c along ax."""
    c, ax = Vector(c), Vector(ax).normalized()
    parts = []
    if ez:
        k = Vector(kink or (0, -1, 0))
        k = (k - ax * k.dot(ax)).normalized() * EZ_AMP
        pts = [c + ax * t + k * o for t, o in EZ_PROF]
        for a, b in zip(pts, pts[1:]):
            parts.append(G.tube(a, b, r=0.014, name="bar", usage=G.GRIPPED))
        sleeve0 = 0.6
    else:
        parts.append(G.tube(c - ax * length / 2, c + ax * length / 2, r=0.014, name="bar", usage=G.GRIPPED))
        sleeve0 = 0.66
    if plates:
        for s_ in (-1, 1):
            parts.append(G.tube(c + ax * s_ * sleeve0, c + ax * s_ * (sleeve0 + 0.36), r=0.025, name="sleeve",
                                usage=G.GRIPPED))
            parts.append(G.disc(c + ax * s_ * (sleeve0 + 0.005), 0.04, 0.03, ax, name="collar", usage=G.GRIPPED))
            parts.append(G.disc(c + ax * s_ * (sleeve0 + 0.05), plate_r, 0.05, ax, name="plate", usage=G.GRIPPED))
            parts.append(G.disc(c + ax * s_ * (sleeve0 + 0.05), 0.07, 0.056, ax, name="hub", usage=G.GRIPPED))
    return G.group(name, parts, c)


def level_axis(ax):
    """A barbell is level: keep only its horizontal direction (falls back to X)."""
    h = Vector((ax.x, ax.y, 0))
    return h.normalized() if h.length > 0.2 else Vector((1, 0, 0))


_CLEAN_DONE = [False]
_OBJS_BEFORE_BAR = set()


def p_barbell_clean(rig, c, ax, f):
    for sd in "LR":
        t = (J(rig, f"upperarm01.{sd}") - c).dot(ax)
        gp = c + ax * (t + math.copysign(0.05, t))
        aim_arm(rig, sd, gp + f * 0.07 - Vector((0, 0, 0.04)), f + Vector((0, 0, -0.3)))
        grip(rig, sd, gp, ax, Vector((0, 0, 1)), -f)
        print("CLEANPT", sd, "t cm", round(t * 100, 1), "grip along bar cm", round((gp - c).dot(ax) * 100, 1),
              "wrist along bar cm", round((J(rig, f"wrist.{sd}") - c).dot(ax) * 100, 1),
              "fingers along bar cm", round((J(rig, f"finger3-1.{sd}") - c).dot(ax) * 100, 1))


FRONT_GRIP = "cross"          # "photo": keep the fitted arms (the source photo shows the grip)          # front squat: "clean" (hands under the bar) or "cross" (arms crossed)


def p_barbell(rig, body, plate_r=0.19, plates=True, length=1.32, ez=False, at=None, width=None):
    """Barbell through both fists, level. at='back' (back squat: on the upper traps) or 'front' (front
    squat: on the front delts) puts the bar on the body instead and the hands follow it."""
    c, ax, hands = two_hand_bar(rig)
    ax = level_axis(ax)
    if at:
        # the bar rests ON the shoulders: it presses down (and forward onto the upper back for a back squat,
        # backward onto the front delts under the chin for a front squat). Normal = bar -> body.
        ax = level_axis(J(rig, "upperarm01.L") - J(rig, "upperarm01.R"))   # along his shoulders
        f = horiz(chest_front(rig))
        nk = J(rig, "neck01")
        shz = (J(rig, "upperarm01.L").z + J(rig, "upperarm01.R").z) / 2
        h = shz + (0.0 if at == "back" else 0.04 if FRONT_GRIP == "clean" else 0.06)   # traps / front delts
        shj = (J(rig, "upperarm01.L"), J(rig, "upperarm01.R"))
        arm_ok = lambda p: at == "back" or min((p - s_).length for s_ in shj) < 0.10    # front: delts only
        pts = [p for p in region(body, "torso")] + [p for p in region(body, "upperarms") if arm_ok(p)]
        pts = [p for p in pts if abs(p.z - h) < 0.03 and abs((p - nk).dot(ax)) < 0.26]
        if at == "back":
            p = min(pts, key=lambda q: q.dot(f))                   # rearmost skin (shoulder blades / traps)
            c = p - f * 0.016                                      # bar radius + 2 mm: resting on the skin
        else:
            p = max(pts, key=lambda q: q.dot(f))                   # frontmost over the whole shoulder width
            c = p + f * 0.018
        c = Vector((c.x, c.y, h))
        c = c - ax * (c - nk).dot(ax)              # centred on the neck
        skin = region(body, "torso") + [p for p in region(body, "upperarms") if arm_ok(p)] + \
            (region(body, "head") if at == "back" else [])
        near = [q for q in skin if abs((q - c).dot(ax)) < 0.3]
        dist = lambda cc: min(((q - cc) - ax * (q - cc).dot(ax)).length for q in near) - 0.014
        toward = f if at == "back" else -f
        for _ in range(6):                          # slide the bar onto the skin: ~2 mm gap, never into it
            gap = dist(c)
            if abs(gap - 0.002) < 0.001:
                break
            c = c + toward * (gap - 0.002)
        gap = dist(c)
        print("SQUATBAR", at, "bar z - shoulder z", round(c.z - shz, 3), "gap to skin mm", round(gap * 1000, 1))
    _OBJS_BEFORE_BAR.clear()
    _OBJS_BEFORE_BAR.update(o.name for o in bpy.data.objects)
    barbell_any(c, ax, plate_r, plates, length, ez=ez, kink=(0, 0, 1))
    if at == "front" and FRONT_GRIP == "photo":
        for sd in "LR":
            ua = (J(rig, f"lowerarm01.{sd}") - J(rig, f"upperarm01.{sd}")).normalized()
            fa = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).normalized()
            hd = (J(rig, f"finger3-1.{sd}") - J(rig, f"wrist.{sd}")).normalized()
            print("PHOTOARMS", sd, "elbow flex", round(math.degrees(ua.angle(fa)), 1), "wrist bend", round(math.degrees(hd.angle(fa)), 1),
                  "elbow ahead of bar cm", round((J(rig, f"lowerarm01.{sd}") - c).dot(f) * 100, 1),
                  "hand side", "crossed" if (J(rig, f"finger3-1.{sd}") - c).dot(ax) * (J(rig, f"upperarm01.{sd}") - c).dot(ax) < 0 else "same")
        print("PHOTOARMS forearm gap cm", round(forearm_gap(rig) * 100, 1))
        return c
    if at == "front" and FRONT_GRIP == "clean" and not _CLEAN_DONE[0]:
        _CLEAN_DONE[0] = True
        pose0 = {b_.name: b_.matrix_basis.copy() for b_ in rig.pose.bones}
        objs0 = set(o.name for o in bpy.data.objects if o.name not in _OBJS_BEFORE_BAR)
        shift = 0.0
        try:
            for i in range(6):
                for o in [o for o in bpy.data.objects if o.name not in _OBJS_BEFORE_BAR]:
                    bpy.data.objects.remove(o, do_unlink=True)
                for pb in rig.pose.bones:
                    for c_ in list(pb.constraints):
                        pb.constraints.remove(c_)
                for n_, m_ in pose0.items():
                    rig.pose.bones[n_].matrix_basis = m_
                kit.update()
                cc = c + f * shift
                barbell_any(cc, ax, plate_r, plates, length, ez=ez, kink=(0, 0, 1))
                p_barbell_clean(rig, cc, ax, f)
                shj = (J(rig, "upperarm01.L"), J(rig, "upperarm01.R"))
                skin = [q for r_ in ("torso", "head") for q in region(body, r_)] + \
                    [q for q in region(body, "upperarms") if min((q - s_).length for s_ in shj) < 0.10]
                near = [q for q in skin if abs((q - cc).dot(ax)) < 0.3]
                gap = min(((q - cc) - ax * (q - cc).dot(ax)).length for q in near) - 0.014
                print("CLEANBAR try", i, "shift cm", round(shift * 100, 1), "gap mm", round(gap * 1000, 1))
                if gap >= 0.001:
                    break
                shift += 0.004 - gap
        finally:
            _CLEAN_DONE[0] = False
        return c + f * shift
    if at == "front" and FRONT_GRIP == "clean":
        # clean grip: hands just outside the shoulders, fingers under the bar (bar rests on the fingers),
        # elbows high and forward. Grip point on the bar at shoulder width + 5 cm; palms up, fingers back.
        for sd in "LR":
            t = (J(rig, f"upperarm01.{sd}") - c).dot(ax)
            gp = c + ax * (t + math.copysign(0.05, t))
            grip(rig, sd, gp, ax, Vector((0, 0, 1)), -f)
        for sd in "LR":
            print("CLEAN", sd, "elbow ahead of bar cm", round((J(rig, f"lowerarm01.{sd}") - c).dot(f) * 100, 1),
                  "elbow below bar cm", round((c.z - J(rig, f"lowerarm01.{sd}").z) * 100, 1),
                  "wrist to bar cm", round(((J(rig, f"wrist.{sd}") - c) - ax * (J(rig, f"wrist.{sd}") - c).dot(ax)).length * 100, 1))
        return c
    if at == "front":
        snap = {b.name: b.matrix_basis.copy() for b in rig.pose.bones}
        for extra in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
            for n_, m_ in snap.items():
                rig.pose.bones[n_].matrix_basis = m_
            kit.update()
            front_rack(rig, body, c, ax, extra)
            if forearm_gap(rig) >= 0.07:
                break
        print("RACK final forearm gap cm", round(forearm_gap(rig) * 100, 1), "extra lift", extra)
        return c
    if ez:
        k = Vector((0, 0, 1)) - ax * ax.z
        k.normalize()
        for sd in "LR":
            p, f, q = hands[sd]
            t = (p - c).dot(ax)
            t = math.copysign(min(max(abs(t), 0.15), 0.21), t)         # on the angled grip section
            gp, gd = ez_point(c, ax, k, t)
            grip(rig, sd, gp, gd, q, f)
        return c
    bar_grips(rig, c, ax, hands, width=width)
    return c


def p_ezbar(rig, body):
    return p_barbell(rig, body, plate_r=0.12, ez=True)


def p_dumbbells(rig, body, sides="LR", supinate=False, level=False):
    """Dumbbell in each listed hand, through the fist. supinate=True turns the palm toward the shoulder
    (a classic curl: handle across the body, not the neutral hammer grip)."""
    for sd in sides:
        p, f, q, k = fist_guess(rig, sd)
        turn = 60
        if supinate:
            out = Vector((1, 0, 0)) if sd == "L" else Vector((-1, 0, 0))
            fa = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).normalized()
            k = (out - fa * out.dot(fa)).normalized()        # handle across the body, perpendicular to forearm
            f = fa                                            # open fingers continue the forearm
            q = k.cross(f).normalized()                       # palm toward the shoulder
            if q.dot(J(rig, f"upperarm01.{sd}") - J(rig, f"wrist.{sd}")) < 0:
                q = -q
            turn = 150
        if level:                                              # handle horizontal (presses, shrugs)
            kh = Vector((k.x, k.y, 0))
            if kh.length > 0.2:
                k = kh.normalized()
        G.dumbbell(p, axis=tuple(k), name=f"Dumbbell_{sd}")
        t = _arm_ik(rig, sd)
        info = kit.grip_bar(rig, sd, t, tuple(p), bar_axis=tuple(k.normalized()), palm_dir=tuple(q),
                            finger_dir=tuple(f), turn_range=turn)
        print("GRIP", sd, info)


def p_dumbbell_vertical(rig, body):
    """One dumbbell held upright by both hands (goblet squat, two-hand overhead extension)."""
    (pl, *_), (pr, *_) = fist_guess(rig, "L"), fist_guess(rig, "R")
    c = (pl + pr) / 2
    G.dumbbell(c + Vector((0, 0, -0.15)), axis=(0, 0, 1), head_r=0.08, name="Dumbbell")   # hands cup the top head


def p_kettlebell(rig, body, sides="LR"):
    pts = [fist_guess(rig, sd) for sd in sides]
    c = sum((p for p, *_ in pts), Vector()) / len(pts)
    G.kettlebell(c)
    for sd, (p, f, q, k) in zip(sides, pts):
        grip(rig, sd, c + Vector((0.035 if sd == "L" else -0.035, 0, 0)) if len(sides) == 2 else c,
             (1, 0, 0), q, f)


def ring(c, r_out, r_in, depth, axis, name="plate"):
    """Weight plate with a real centre hole (boolean)."""
    o = G.disc(c, r_out, depth, axis=tuple(axis), name=name)
    h = G.disc(c, r_in, depth * 3, axis=tuple(axis), name=name + "_hole")
    m = o.modifiers.new("hole", "BOOLEAN")
    m.object, m.operation, m.solver = h, "DIFFERENCE", "EXACT"
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.data.objects.remove(h, do_unlink=True)
    return o


def p_plate(rig, body):
    """Plate held in both hands by its rim: a smaller plate (r 15 cm), centred between the fists; each grip's
    bar line runs 1.2 cm inside the rim edge so the fingers close over the edge."""
    (pl, fl, ql, _), (pr, fr, qr, _) = fist_guess(rig, "L"), fist_guess(rig, "R")
    c = (pl + pr) / 2
    n = horiz(chest_front(rig))
    r = 0.15
    ring(c, r, 0.025, 0.035, n)
    for sd, p, f, q in (("L", pl, fl, ql), ("R", pr, fr, qr)):
        u = (p - c) - n * (p - c).dot(n)
        u = u.normalized() if u.length > 1e-4 else Vector((1 if sd == "L" else -1, 0, 0))
        grip(rig, sd, c + u * (r - 0.012), n.cross(u).normalized(), q, f)


def p_pullup_bar(rig, body):
    c, ax, hands = two_hand_bar(rig)
    ax = Vector((ax.x, ax.y, 0)).normalized()
    G.pullup_bar(c, width=1.2)
    bar_grips(rig, c, Vector((1, 0, 0)), hands)


def p_dip_bars(rig, body):
    (pl, fl, ql, _), (pr, fr, qr, _) = fist_guess(rig, "L"), fist_guess(rig, "R")
    h = (pl.z + pr.z) / 2
    c = (pl + pr) / 2
    G.dip_bars((c.x, c.y, 0), gap=abs(pl.x - pr.x), height=h)
    for sd, p, f, q in (("L", pl, fl, ql), ("R", pr, fr, qr)):
        grip(rig, sd, Vector((p.x, p.y, h)), (0, 1, 0), q, f)


def p_ab_wheel(rig, body):
    (pl, *_), (pr, *_) = fist_guess(rig, "L"), fist_guess(rig, "R")
    c = (pl + pr) / 2
    G.disc(Vector((c.x, c.y, 0.1)), 0.1, 0.06, axis=(1, 0, 0), name="wheel")
    a, b = Vector((max(pl.x, pr.x) + 0.06, c.y, 0.1)), Vector((min(pl.x, pr.x) - 0.06, c.y, 0.1))
    G.tube(a, b, r=0.016, name="wheel_handle", usage=G.GRIPPED)
    hands = {sd: fist_guess(rig, sd)[:3] for sd in "LR"}
    bar_grips(rig, Vector((c.x, c.y, 0.1)), Vector((1, 0, 0)), hands)


# -------------------------------------------------------------------------------- cables -----
CABLE_LIFT = 0.0     # set per frame by build(): how far the selected plates are lifted


def column_for(pulley, toward):
    """Cable column whose pulley sits at `pulley` and faces `toward`. A nearly vertical cable has no
    usable horizontal direction: the column then stands in front of the athlete, facing him (+Y)."""
    t = Vector(toward)
    f = horiz(t) if Vector((t.x, t.y)).length > 0.25 * t.length else Vector((0, 1, 0))
    pz = min(max(pulley.z, 0.12), 2.2)
    base = Vector((pulley.x, pulley.y, 0)) - f * 0.22
    _, p = G.cable_column(base, pz, face=tuple(f), lift=CABLE_LIFT)
    return p


def _cable_to(handle, direction, dist):
    d = Vector(direction).normalized()
    pulley = handle + d * dist
    p = column_for(pulley, handle - pulley)
    G.cable(p, handle)
    return p


def lat_bar(c, ax, length=1.2, bend=0.2, drop=(0, 0, -1)):
    """Lat pulldown bar: straight middle, both ends bent down ~25 degrees."""
    c, ax = Vector(c), Vector(ax).normalized()
    d = Vector(drop).normalized()
    half = length / 2 - bend
    G.tube(c - ax * half, c + ax * half, r=0.014, name="lat_bar", usage=G.GRIPPED)
    for s_ in (-1, 1):
        a = c + ax * s_ * half
        G.tube(a, a + (ax * s_ * 0.9 + d * 0.42).normalized() * bend, r=0.014, name="lat_bar_end", usage=G.GRIPPED)


def p_cable_bar(rig, body, direction=(0, -1, 1), dist=1.0, length=0.5, lat=False, width=None):
    c, ax, hands = two_hand_bar(rig)
    if lat:
        ax = level_axis(ax)
        lat_bar(c, ax, length)
    else:
        G.straight_bar(c, length=length, axis=tuple(ax))
    _cable_to(c, direction, dist)
    bar_grips(rig, c, ax, hands, width=width)


def p_cable_rope(rig, body, direction=(0, -1, 1), dist=1.0):
    (pl, fl, ql, kl), (pr, fr, qr, kr) = fist_guess(rig, "L"), fist_guess(rig, "R")
    d = Vector(direction).normalized()
    top = (pl + pr) / 2 + d * 0.3
    for sd, p, f, q in (("L", pl, fl, ql), ("R", pr, fr, qr)):
        G.tube(top, p, r=0.014, name="rope_strand", usage=G.GRIPPED)
        G.disc(p + (p - top).normalized() * 0.07, 0.025, 0.04, axis=tuple(p - top), name="rope_knob",
               usage=G.GRIPPED)
        grip(rig, sd, p, (p - top).normalized(), q, f)
    _cable_to(top, direction, dist)


def p_cable_handles(rig, body, directions, dist=1.2):
    """D-handle in each listed hand, each with its own cable. directions: {side: dir}."""
    for sd, d in directions.items():
        p, f, q, k = fist_guess(rig, sd)
        G.straight_bar(p, length=0.14, axis=tuple(k), r=0.016)
        _cable_to(p, d, dist)
        grip(rig, sd, p, k, q, f)


def p_ankle_cable(rig, body, sd, direction=(0, -1, -0.2), dist=1.0):
    a = J(rig, f"foot.{sd}") + Vector((0, 0, 0.03))
    G.tube(a - Vector((0.06, 0, 0)), a + Vector((0.06, 0, 0)), r=0.05, name="ankle_cuff")
    _cable_to(a, direction, dist)


# ------------------------------------------------------------------------------- benches -----
def bench_under_back(rig, body, length=1.18, foot_end=0.3):
    """Flat bench under the torso, along the body, head end at the shoulders."""
    c, d0 = contact(region(body, "torso"), (0, 0, 1))
    ax = horiz(J(rig, "neck01") - J(rig, "root"))
    hip = J(rig, "root")
    centre = Vector((hip.x, hip.y, 0)) + ax * (length / 2 - foot_end)
    old = G.BENCH_TOP
    G.BENCH_TOP = d0 + SINK
    root, pads = G.bench(center=(centre.x, centre.y, 0), length=length)
    G.BENCH_TOP = old
    root.rotation_euler = (0, 0, math.atan2(-ax.x, ax.y))
    kit.update()
    return root


def flush_pad(body, regs, n, along, center, length, width=0.3, thick=0.07, name="pad"):
    """Flat pad with face normal n (pointing at the body) and its length along `along`, centred on `center`
    projected onto the pad plane. The plane is the deepest skin point over the pad's whole footprint, so no
    part of the body (buttocks, shoulder blades) pokes through. Returns (pad, face centre)."""
    n = Vector(n).normalized()
    a = Vector(along)
    a = (a - n * a.dot(n)).normalized()
    w = n.cross(a)
    center = Vector(center)
    pts = [p for r in regs for p in region(body, r)]
    sel = [p for p in pts if abs((p - center).dot(a)) < length / 2 and abs((p - center).dot(w)) < width / 2]
    d0 = min(p.dot(n) for p in (sel or pts))
    c = center - n * (center.dot(n) - d0)
    return oriented_pad(c, n, a, length, width, thick, name), c


def bench_seat_back(rig, body, back_len=0.8):
    """Adjustable bench: seat under the buttocks, back pad behind the back at the trunk's angle."""
    td = trunk_dir(rig)
    nback = back_normal(rig)
    seat = seat_only(rig, body, length=0.36, post=False, name="bench_seat")
    hip = J(rig, "root")
    up_back, _ = contact(region(body, "upper_back"), nback)
    mid_back = (up_back + seat) / 2 + td * 0.1
    back, bc = flush_pad(body, ["torso", "upper_back", "seat"], nback, td, mid_back, back_len, name="bench_back")
    post_down((seat.x, seat.y, seat.z - 0.07))
    strut = bc - nback * 0.07 - td * 0.1
    G.square_tube((strut.x, strut.y, 0.03), strut, w=0.05, name="bench_strut")
    y0 = min(seat.y - 0.25, strut.y)
    y1 = max(seat.y + 0.25, strut.y)
    G.square_tube((seat.x, y0, 0.05), (seat.x, y1, 0.05), w=0.07, name="bench_spine")
    for y in (y0, y1):
        G.square_tube((seat.x - 0.22, y, 0.03), (seat.x + 0.22, y, 0.03), w=0.06, name="bench_foot")
    return bc


def seat_only(rig, body, length=0.4, width=0.34, post=True, name="seat"):
    c, z = contact(region(body, "seat"), (0, 0, 1))
    hip = J(rig, "root")
    c = Vector((hip.x, c.y, c.z))
    _, c = flush_pad(body, ["seat", "thighs"], (0, 0, 1), (0, -1, 0), c, length, width=width, name=name)
    if post:
        post_down(c - Vector((0, 0, 0.07)))
    return c


def backrest(rig, body, reg="upper_back", length=0.6):
    td = trunk_dir(rig)
    n = back_normal(rig)
    c0, _ = contact(region(body, reg), n)
    p, c = flush_pad(body, ["torso", "upper_back", "seat"], n, td, c0 - td * 0.1, length, name="backrest")
    b = c - n * 0.1
    G.square_tube((b.x, b.y, 0.03), b, w=0.06, name="back_post")
    return c


def chest_pad(rig, body, length=0.45):
    td = trunk_dir(rig)
    n = -back_normal(rig)          # pad in front of the chest, its face pointing back at the chest
    c0, _ = contact(region(body, "torso"), n)
    p, c = flush_pad(body, ["torso"], n, td, c0, length, name="chest_pad")
    b = c - n * 0.1
    G.square_tube((b.x, b.y, 0.03), b, w=0.06, name="chest_post")
    return c


def base_rail(pts, z=0.04, name="rail"):
    ys = [p.y for p in pts]
    xs = sum(p.x for p in pts) / len(pts)
    G.square_tube((xs, min(ys) - 0.1, z), (xs, max(ys) + 0.1, z), w=0.08, name=name)


def stack_beside(rig, height=1.5, side=1):
    hip = J(rig, "root")
    M.weight_stack((side * 0.65, hip.y + 0.35, 0), face=(0, -1, 0), height=height)


def handles_lever(rig, pivot_fn, axis_fn=None, sides="LR"):
    """Machine handles at the fists, each on a lever arm to a pivot (pivot_fn(side, fist) -> point)."""
    pivs = []
    for sd in sides:
        p, f, q, k = fist_guess(rig, sd)
        a = Vector(axis_fn(sd, k) if axis_fn else k).normalized()
        G.tube(p - a * 0.07, p + a * 0.07, r=0.016, name="handle", usage=G.GRIPPED)
        pv = Vector(pivot_fn(sd, p))
        end = p + a * 0.08 * (1 if (pv - p).dot(a) > 0 else -1)
        G.square_tube(end, pv, w=0.05, name="lever")
        G.disc(pv, 0.06, 0.05, axis=(1, 0, 0), name="pivot")
        grip(rig, sd, p, a, q, f)
        pivs.append(pv)
    return pivs


# --------------------------------------------------------------------------- exercises -----
# Each builder: (rig, body) -> camera spec overrides (or None). Defaults: yaw -60, pitch 6.
def yaw_from(d):
    """Camera yaw (kit.camera convention) that puts the camera in horizontal direction d from the target."""
    return math.degrees(math.atan2(d.x, -d.y))


def bench_cam(rig, toward_feet=0.55, pitch=28):
    """3/4 view from the foot end and his right side, from above: the near plate stays off the head."""
    ax = horiz(J(rig, "neck01") - J(rig, "root"))
    side = Vector((-1, 0, 0))
    d = (-ax * toward_feet + side * (1 - toward_feet)).normalized()
    return dict(yaw=yaw_from(d), pitch=pitch)


def shin_front(rig, sd):
    """Unit vector out of the front of the shin (the kneecap side), perpendicular to the shin."""
    hip, knee, ank = (J(rig, f"{b}.{sd}") for b in ("upperleg01", "lowerleg01", "foot"))
    shin = (ank - knee).normalized()
    a = knee - (hip + ank) / 2
    a = a - shin * a.dot(shin)
    if a.length < 1e-3:           # straight leg: the toes point to the front
        a = J(rig, f"toe1-1.{sd}") - ank
        a = a - shin * a.dot(shin)
    return a.normalized()


def ankle_roller(body, rig, n, name="roller", r=0.055, width=0.36):
    """Roller touching the strip of lower-shin skin nearest the ankles, from the side n points from
    (n = roller -> body). Lower on the leg than roller(..., "lower_shins")."""
    ank = mid(rig, "foot.L", "foot.R")
    pts = sorted(region(body, "lower_shins"), key=lambda p: (p - ank).length)
    cpt, _ = contact(pts[:max(20, len(pts) // 6)], n)
    p = cpt - Vector(n).normalized() * (r - SINK)
    G.tube(p - Vector((width / 2, 0, 0)), p + Vector((width / 2, 0, 0)), r=r, name=name)
    return p


def decline_bench(rig, body, two_point=False):
    """Decline bench: a long pad under the back sloping down to the head, legs hooked under rollers in
    front of the ankles (just above the feet), frame to the floor."""
    a = (J(rig, "neck01") - J(rig, "root")).normalized()
    n = Vector((0, 0, 1)) - a * a.z
    n.normalize()
    hint = (mid(rig, "upperleg01.L", "upperleg01.R") + J(rig, "neck01")) / 2      # buttocks -> shoulders
    if two_point:
        # tilt the pad so it touches both the shoulder blades and the buttocks (the body stays as posed)
        side = Vector((1, 0, 0))
        for _ in range(4):
            sc, _ = contact(region(body, "seat"), n)
            bc_, _ = contact(region(body, "upper_back"), n)
            a = (bc_ - sc).normalized()
            n = a.cross(side) if a.cross(side).z > 0 else side.cross(a)
            n.normalize()
        hint = (sc + bc_) / 2
    _, c = flush_pad(body, ["torso", "upper_back", "seat"], n, a, hint, 1.25, name="decline_pad")
    if two_point:
        sc, sd_ = contact(region(body, "seat"), n)
        print("DECLINE seat gap mm", round((sd_ - c.dot(n)) * 1000, 1))
    hip_end = c - a * 0.55
    head_end = c + a * 0.55
    for p in (hip_end, head_end):
        q = p - n * 0.07
        G.square_tube((q.x, q.y, 0.03), q, w=0.06, name="decline_post")
    G.square_tube((hip_end.x, hip_end.y, 0.04), (head_end.x, head_end.y, 0.04), w=0.08, name="decline_rail")
    sf = (shin_front(rig, "L") + shin_front(rig, "R")).normalized()
    ank = mid(rig, "foot.L", "foot.R")
    shin_pts = region(body, "lower_shins")
    shin_pts.sort(key=lambda p: (p - ank).length)
    low_shin = shin_pts[:max(20, len(shin_pts) // 6)]          # the strip of shin skin nearest the ankles
    cpt, _ = contact(low_shin, -sf)
    rp = cpt + sf * (0.055 - SINK)
    G.tube(rp - Vector((0.18, 0, 0)), rp + Vector((0.18, 0, 0)), r=0.055, name="ankle_roller")
    G.square_tube(hip_end - n * 0.07, rp, w=0.05, name="leg_frame")
    return c


def _barbell_standing(rig, body):
    p_barbell(rig, body)


def _squat(rig, body):
    p_barbell(rig, body, at="back")


def _front_squat(rig, body):
    p_barbell(rig, body, at="front")


def _ez(rig, body):
    p_ezbar(rig, body)


def _db(rig, body):
    p_dumbbells(rig, body)


def _bench_barbell(rig, body, width=None):
    bench_under_back(rig, body)
    p_barbell(rig, body, width=width)
    return bench_cam(rig)


def _bench_db(rig, body, length=1.18, foot_end=0.3):
    bench_under_back(rig, body, length=length, foot_end=foot_end)
    p_dumbbells(rig, body)
    return bench_cam(rig, toward_feet=0.3, pitch=18)


def _incline_barbell(rig, body):
    bench_seat_back(rig, body)
    p_barbell(rig, body)
    return dict(yaw=-75, pitch=8)


def _incline_db(rig, body, **db):
    bench_seat_back(rig, body)
    p_dumbbells(rig, body, **db)
    return dict(yaw=-70, pitch=8)


def _decline_barbell(rig, body):
    decline_bench(rig, body, two_point=True)
    p_barbell(rig, body)
    return dict(yaw=-78, pitch=14)


def _skull(rig, body):
    bench_under_back(rig, body)
    p_ezbar(rig, body)
    return dict(yaw=-75, pitch=14)


def _lying_leg_raise(rig, body):
    return dict(yaw=-80, pitch=14)              # on the floor


def _seated_db(rig, body, **db):
    bench_seat_back(rig, body)
    p_dumbbells(rig, body, **db)


def _seat_db(rig, body):
    seat_only(rig, body)
    p_dumbbells(rig, body)


def _concentration(rig, body):
    seat_only(rig, body, length=0.5)
    # the curling arm is the one braced on the thigh: the hand nearer the knees' height
    sd = "L" if J(rig, "lowerarm01.L").z < J(rig, "lowerarm01.R").z else "R"
    p_dumbbells(rig, body, sides=sd, supinate=True)


def _curl(rig, body):
    p_dumbbells(rig, body, supinate=True)


def _preacher(rig, body):
    seat_only(rig, body)
    # wide pad under the backs of both upper arms, sloping down away from the body, centred between them
    ua = (J(rig, "lowerarm01.L") - J(rig, "upperarm01.L") + J(rig, "lowerarm01.R") - J(rig, "upperarm01.R")) / 2
    n = Vector((1, 0, 0)).cross(ua).normalized()
    if n.z < 0:
        n = -n
    c0 = (J(rig, "upperarm01.L") + J(rig, "lowerarm01.L") + J(rig, "upperarm01.R") + J(rig, "lowerarm01.R")) / 4
    pad, c = flush_pad(body, ["upperarms"], n, ua, c0, 0.32, width=0.72, name="preacher_pad")
    post_down(c - n * 0.07)
    p_barbell(rig, body, plate_r=0.13)


def _pullup(rig, body, underhand=False):
    """Pull-up bar on two posts (taller via LIFT, which raises him and the bar together)."""
    c, ax, hands = two_hand_bar(rig)
    G.pullup_bar(c, width=1.2)
    bar_grips(rig, c, Vector((1, 0, 0)), hands, underhand=underhand)
    return dict(yaw=-50, pitch=4)


def _dip(rig, body):
    p_dip_bars(rig, body)
    return dict(yaw=-55, pitch=4)


def cross_bench(x, y, top, length=1.1, name="Bench"):
    """Flat bench across the body (its length along X), pad top at `top`."""
    old = G.BENCH_TOP
    G.BENCH_TOP = top
    root, _ = G.bench(center=(x, y, 0), length=length, name=name)
    G.BENCH_TOP = old
    root.rotation_euler = (0, 0, math.radians(90))
    kit.update()
    return root


def _bench_dip(rig, body):
    # hands on a bench behind the body, heels on a second bench in front (SUPPORT lifts the heels to it)
    h = (J(rig, "wrist.L") + J(rig, "wrist.R")) / 2
    hand_low = min(p.z for p in region(body, "hands")) if "hands" in REGIONS else h.z - 0.03
    cross_bench(h.x, h.y + 0.08, hand_low + SINK, name="Bench_hands")
    heel, z = contact(region(body, "feet"), (0, 0, 1))
    cross_bench(heel.x, heel.y - 0.05, z + SINK, name="Bench_feet")
    return dict(yaw=-70, pitch=8)


def _push_up(rig, body):
    return dict(yaw=-80, pitch=6)


def _floor(rig, body):
    return dict(yaw=-75, pitch=8)


def _ab_wheel(rig, body):
    p_ab_wheel(rig, body)
    return dict(yaw=-70, pitch=22)


def _goblet(rig, body):
    p_dumbbell_vertical(rig, body)


def _kb_swing(rig, body):
    sd = "R" if J(rig, "wrist.L").z > J(rig, "wrist.R").z else "L"
    p_kettlebell(rig, body, sides=sd)


def _russian_twist(rig, body):
    p_plate(rig, body)
    return dict(yaw=-35, pitch=22)


def _hip_thrust(rig, body):
    # bench edge under the shoulder blades (the top of the upper back), bar across the hips
    ax = horiz(J(rig, "neck01") - J(rig, "root"))
    root, neck = J(rig, "root"), J(rig, "neck01")
    span = (neck - root).dot(ax)
    scap = [p for p in region(body, "upper_back") if (p - root).dot(ax) > 0.7 * span]
    c, z = contact(scap, (0, 0, 1))
    edge = c + ax * 0.04                     # pad edge just past the shoulder-blade contact
    cross_bench(edge.x, edge.y + ax.y * 0.14, z + SINK)
    hipf, _ = contact(region(body, "hips_front"), (0, 0, -1))
    barbell_any(hipf + Vector((0, 0, 0.03)), (1, 0, 0))
    return dict(yaw=-80, pitch=8)


def _cable(direction, kind="bar", dist=1.0):
    def f(rig, body):
        {"bar": p_cable_bar, "rope": p_cable_rope}[kind](rig, body, direction=direction, dist=dist)
        return dict(yaw=-62, pitch=6)
    return f


def _ote(rig, body):
    """Overhead cable extension, facing away from the column: the pulley is at the very bottom of the
    column behind him; the cable runs from there up to the rope in his hands overhead."""
    (pl, fl, ql, _), (pr, fr, qr, _) = fist_guess(rig, "L"), fist_guess(rig, "R")
    hm = (pl + pr) / 2
    back = -horiz(chest_front(rig))
    heel = max((p for p in region(body, "feet")), key=lambda p: p.dot(back))
    base = Vector((hm.x, 0, 0)) + back * (heel.dot(back) + 0.45)
    base.z = 0
    _, pulley = G.cable_column(base, 0.12, face=tuple(-back), lift=CABLE_LIFT)
    top = hm + (pulley - hm).normalized() * 0.25           # rope knot, toward the pulley
    for sd, p, f, q in (("L", pl, fl, ql), ("R", pr, fr, qr)):
        G.tube(top, p, r=0.014, name="rope_strand", usage=G.GRIPPED)
        G.disc(p + (p - top).normalized() * 0.07, 0.025, 0.04, axis=tuple(p - top), name="rope_knob",
               usage=G.GRIPPED)
        grip(rig, sd, p, (p - top).normalized(), q, f)
    G.cable(pulley, top)
    return dict(yaw=-75, pitch=6)


def _cable_fly(rig, body):
    p_cable_handles(rig, body, {"L": (1, 0.3, 0.8), "R": (-1, 0.3, 0.8)}, dist=1.0)
    return dict(yaw=-30, pitch=6)


def _cable_lateral(rig, body):
    """One-arm standing cable lateral raise: the column stands at his free-hand side with a low pulley; the
    cable crosses in front of his body to the D-handle in the working (raised) hand; the free hand holds
    the column's upright."""
    work = "L" if J(rig, "wrist.L").z > J(rig, "wrist.R").z else "R"
    free = "R" if work == "L" else "L"
    s_ = 1 if free == "L" else -1                    # column side (+X = his left)
    pf, ff, qf, kf = fist_guess(rig, free)
    face = Vector((-s_, 0, 0))                       # column faces him
    side = Vector((0, 0, 1)).cross(face)             # cable_column's uprights stand at base +- side * 0.24
    base = Vector((pf.x + s_ * 0.035, pf.y, 0)) + side * 0.24      # one upright through the free fist
    _, pulley = G.cable_column(base, 0.15, face=tuple(face), lift=CABLE_LIFT)
    pw, fw, qw, kw = fist_guess(rig, work)
    G.straight_bar(pw, length=0.14, axis=tuple(kw), r=0.016)
    G.cable(pulley, pw)
    grip(rig, work, pw, kw, qw, fw)
    grip(rig, free, Vector((base.x - side.x * 0.24, pf.y, pf.z)), (0, 0, 1), qf, ff)
    return dict(yaw=-5, pitch=6)                    # from the front: the cable crosses his body


def lever(pivot, end, w=0.05, name="lever"):
    G.disc(pivot, 0.065, 0.06, axis=(1, 0, 0), name="pivot_cam")
    G.square_tube(pivot, end, w=w, name=name)


def plate_horn(at, side, n_plates=2, r=0.19, name="horn"):
    """Plate-loading horn sticking out sideways (side = +-1 along X) with plates on it."""
    a = Vector(at)
    tip = a + Vector((side * 0.3, 0, 0))
    G.tube(a, tip, r=0.025, name=name)
    for i in range(n_plates):
        G.disc(a + Vector((side * (0.08 + i * 0.055), 0, 0)), r, 0.045, axis=(1, 0, 0), name="plate")


def _leg_curl_seated(rig, body):
    """Seated leg curl: seat + backrest, thigh pad clamped on top of the thighs, roller behind the lower
    calves on a lever that pivots beside the knee, tower with the stack behind the backrest."""
    seat = seat_only(rig, body, length=0.45)
    bc = backrest(rig, body, length=0.65)
    kp, _ = contact(region(body, "thighs"), (0, 0, -1))
    knee = mid(rig, "lowerleg01.L", "lowerleg01.R")
    tp = Vector((kp.x, (kp.y + knee.y) / 2 + 0.04, kp.z))
    oriented_pad(tp, (0, 0, -1), (1, 0, 0), 0.42, width=0.13, thick=0.1, name="thigh_pad")
    sf = (shin_front(rig, "L") + shin_front(rig, "R")).normalized()
    rp = ankle_roller(body, rig, sf, name="calf_roller")              # low behind the calves, pushing forward
    piv = Vector((0.3, knee.y, knee.z))
    lever(piv, Vector((0.3, rp.y, rp.z)) + Vector((0, 0, 0)))
    G.tube(Vector((0.3, rp.y, rp.z)), rp + Vector((0.18, 0, 0)), r=0.02, name="roller_axle")
    G.square_tube(piv, Vector((0.3, tp.y, tp.z + 0.12)), w=0.05, name="thigh_arm")
    G.square_tube(Vector((0.3, tp.y, tp.z + 0.12)), tp + Vector((0.21, 0, 0.12)), w=0.04, name="thigh_arm")
    G.square_tube((0.3, knee.y, 0.05), piv - Vector((0, 0, 0.07)), w=0.08, name="pivot_post")
    ty = bc.y + 0.35
    tower(ty, 1.75, -1, x=0.15)
    G.square_tube((0.3, knee.y, 0.05), (0.3, ty, 0.05), w=0.08, name="base_rail")
    seat_handles(rig)
    return dict(yaw=-75, pitch=8)


def _leg_curl_lying(rig, body):
    """Lying leg curl: angled bench (hips up), torso pad + thigh pad, roller on the backs of the ankles on a
    lever pivoting beside the knee, handles under the front of the pad, stack at the foot end."""
    n_t = -chest_front(rig)
    td = (J(rig, "neck01") - J(rig, "root")).normalized()
    n_t = (n_t - td * n_t.dot(td)).normalized()
    _, tc = flush_pad(body, ["torso"], n_t, td, (J(rig, "root") + J(rig, "neck01")) / 2, 0.6, name="torso_pad")
    th = (mid(rig, "lowerleg01.L", "lowerleg01.R") - mid(rig, "upperleg01.L", "upperleg01.R")).normalized()
    n_h = Vector((0, 0, 1)) - th * th.z
    n_h.normalize()
    mt = (mid(rig, "lowerleg01.L", "lowerleg01.R") + mid(rig, "upperleg01.L", "upperleg01.R")) / 2
    _, hc = flush_pad(body, ["thighs", "seat"], n_h, th, mt - th * 0.05, 0.5, name="thigh_pad")
    for p, n in ((tc, n_t), (hc, n_h)):
        q = p - n * 0.08
        G.square_tube((q.x, q.y, 0.04), q, w=0.07, name="bench_post")
    G.square_tube((0, tc.y, 0.04), (0, hc.y, 0.04), w=0.08, name="bench_rail")
    sf = (shin_front(rig, "L") + shin_front(rig, "R")).normalized()
    rp = roller(body, "lower_shins", sf, name="ankle_roller")           # on the backs of the ankles
    knee = mid(rig, "lowerleg01.L", "lowerleg01.R")
    piv = Vector((0.3, knee.y, knee.z - 0.02))
    lever(piv, Vector((0.3, rp.y, rp.z)))
    G.tube(Vector((0.3, rp.y, rp.z)), rp + Vector((0.18, 0, 0)), r=0.02, name="roller_axle")
    G.square_tube((0.3, knee.y, 0.04), piv - Vector((0, 0, 0.07)), w=0.07, name="pivot_post")
    feet_end = max(p.y for p in region(body, "feet")) if hc.y > tc.y else min(p.y for p in region(body, "feet"))
    sy = feet_end + (0.45 if hc.y > tc.y else -0.45)
    tower(sy, 1.5, -1 if hc.y > tc.y else 1, x=0.1)
    G.square_tube((0.3, knee.y, 0.04), (0.3, sy, 0.04), w=0.08, name="base_rail")
    for sd in "LR":
        w, el = J(rig, f"wrist.{sd}"), J(rig, f"lowerarm01.{sd}")
        out = el - (J(rig, f"upperarm01.{sd}") + w) / 2
        B.arm(rig, sd, w - Vector((0, 0, 0.09)), el + (out.normalized() if out.length > 1e-4 else Vector((0, 0, -1))) * 0.5)
        p, f, q, k = fist_guess(rig, sd)
        G.tube(p - Vector((0.08, 0, 0)), p + Vector((0.08, 0, 0)), r=0.017, name="handle", usage=G.GRIPPED)
        G.square_tube(p, Vector((p.x, p.y, 0.04)), w=0.04, name="handle_post")
        grip(rig, sd, p, (1, 0, 0), q, f)
    return dict(yaw=-72, pitch=12)


def _calf_seated(rig, body):
    """Seated calf machine (as in the photo): seat, balls of the feet on a toe block (heels free), knee pad on
    top of the lower thighs; from the pad a horizontal beam runs forward to a vertical peg at its front end
    with the plates stacked flat on it (in front of the knees, about knee height); pivot post under the
    beam near the pad; handles on the knee pad that he holds."""
    seat = seat_only(rig, body)
    toes = [p for sd in "LR" for p in region(body, f"foot.{sd}")
            if (p - J(rig, f"foot.{sd}")).dot(J(rig, f"toe1-1.{sd}") - J(rig, f"foot.{sd}")) > 0.6 *
            (J(rig, f"toe1-1.{sd}") - J(rig, f"foot.{sd}")).length_squared]
    tc, tz = contact(toes, (0, 0, 1))
    G.box((tc.x, tc.y, (tz + SINK) / 2), (0.5, 0.12, tz + SINK), name="toe_block", bevel=0.01, segments=1)
    kp, _ = contact(region(body, "thighs"), (0, 0, -1))
    knee = mid(rig, "lowerleg01.L", "lowerleg01.R")
    fwd = horiz(knee - J(rig, "root"))
    pad_c = Vector((kp.x, (kp.y + knee.y) / 2, kp.z))
    oriented_pad(pad_c, (0, 0, -1), (1, 0, 0), 0.42, width=0.13, thick=0.09, name="knee_pad")
    beam_z = pad_c.z + 0.11
    front = Vector((0, knee.y, 0.32)) + fwd * 0.6                       # beam slopes down to the plate peg
    G.square_tube(Vector((0, seat.y, beam_z)), Vector((0, knee.y, beam_z)), w=0.06, name="calf_beam")
    G.square_tube(Vector((0, knee.y, beam_z)), front, w=0.06, name="calf_beam")
    G.square_tube(Vector((0, pad_c.y, beam_z)), pad_c + Vector((0, 0, 0.05)), w=0.05, name="pad_bracket")
    peg_lo, peg_hi = front, front + Vector((0, 0, 0.32))
    G.tube(peg_lo, peg_hi, r=0.025, name="plate_peg")
    # rest stop: a post from the floor that the beam end lies on when the weight is down
    G.square_tube((front.x, front.y + fwd.y * 0.06, 0.03), Vector((front.x, front.y + fwd.y * 0.06, front.z - 0.03)),
                  w=0.07, name="rest_post")
    G.box((front.x, front.y + fwd.y * 0.06, 0.025), (0.3, 0.3, 0.05), name="rest_foot")
    for i in range(2):
        G.disc(front + Vector((0, 0, 0.04 + i * 0.05)), 0.21, 0.045, axis=(0, 0, 1), name="plate")
    piv = Vector((0, knee.y + fwd.y * 0.05, beam_z - 0.06))
    G.disc(piv, 0.05, 0.1, axis=(1, 0, 0), name="pivot_cam")
    G.square_tube((0, piv.y, 0.04), piv, w=0.08, name="pivot_post")
    G.square_tube((0, seat.y + 0.2, 0.04), (0, front.y + fwd.y * 0.1, 0.04), w=0.09, name="base_rail")
    for sd in "LR":
        p, f, q, k = fist_guess(rig, sd)
        a = Vector((0, 0, 1))
        G.tube(p - a * 0.06, p + a * 0.06, r=0.016, name="handle", usage=G.GRIPPED)
        G.square_tube(p - a * 0.06, Vector((p.x, p.y, pad_c.z + 0.05)), w=0.03, name="handle_post")
        grip(rig, sd, p, a, q, f)
    return dict(yaw=-70, pitch=8)


def _leg_press(rig, body):
    """45-degree leg press: reclined seat and back pad, feet on a sled plate that rides on two rails at 45
    degrees, plate horns on the sled, frame down to the floor."""
    seat = seat_only(rig, body)
    bc = backrest(rig, body, reg="torso", length=0.8)
    hip = J(rig, "root")
    fm = mid(rig, "foot.L", "foot.R")
    fwd = horiz(fm - hip)
    s_ = (fwd + Vector((0, 0, 1))).normalized()                       # sled direction, 45 degrees up
    pc, _ = contact(region(body, "feet"), -s_)
    # both feet on the platform: a foot short of the plate plane is pushed onto it (small leg IK)
    plate_x = Vector((1, 0, 0))
    for sd in "LR":
        pts = region(body, f"foot.{sd}")
        gap = min((p - pc).dot(-s_) for p in pts)
        lat = sum((p - pc).dot(plate_x) for p in pts) / len(pts)
        print("LEGPRESS foot", sd, "gap_cm", round(gap * 100, 1), "lateral_cm", round(lat * 100, 1))
        if gap > 0.015:
            ank, kn = J(rig, f"foot.{sd}"), J(rig, f"lowerleg01.{sd}")
            hp = J(rig, f"upperleg01.{sd}")
            pole = kn + (kn - (hp + ank) / 2).normalized() * 0.5
            B.leg(rig, sd, ank + s_ * gap, pole)
            print("LEGPRESS foot", sd, "moved", round(gap * 100, 1), "cm onto the platform")
    oriented_pad(pc - plate_x * pc.x, -s_, (1, 0, 0), 0.8, width=0.6, thick=0.05, name="foot_plate")
    down = s_.cross(Vector((1, 0, 0)))
    if down.z > 0:
        down = -down
    sled = pc + s_ * 0.12
    G.box(sled, (0.8, 0.2, 0.12), rot=(math.degrees(math.atan2(s_.z, s_.dot(fwd))) * (1 if fwd.y > 0 else -1), 0, 0),
          name="sled")
    for sx in (-1, 1):
        plate_horn(sled + s_ * 0.45 + Vector((sx * 0.4, 0, 0)), sx, n_plates=3, r=0.21)   # up the sled, off the legs
        a = sled + down * 0.22 + Vector((sx * 0.3, 0, 0))
        lo, hi = a - s_ * 1.0, a + s_ * 0.7
        G.square_tube(lo, hi, w=0.08, name="sled_rail")
        G.square_tube(Vector((hi.x, hi.y, 0.04)), hi, w=0.08, name="rail_post")
        if lo.z > 0.08:
            G.square_tube(Vector((lo.x, lo.y, 0.04)), lo, w=0.08, name="rail_post")
    G.square_tube((0, seat.y - fwd.y * 0.3, 0.04), (0, sled.y + fwd.y * 1.0, 0.04), w=0.1, name="base_rail")
    return dict(yaw=-80, pitch=10)


def _cable_crunch(rig, body):
    p_cable_rope(rig, body, direction=(0, -0.5, 1), dist=1.0)
    return dict(yaw=-80, pitch=6)


def _cable_kickback(rig, body):
    """Ankle cuff on the kicking leg, cable from a low pulley in front of him; he holds the column's
    uprights with both hands (the column stands where his hands are)."""
    sd = "L" if J(rig, "foot.L").y > J(rig, "foot.R").y else "R"     # the leg kicked back (toward +Y)
    (pl, fl, ql, _), (pr, fr, qr, _) = fist_guess(rig, "L"), fist_guess(rig, "R")
    hm = (pl + pr) / 2
    face = Vector((0, 1, 0))                                          # column faces him
    base = Vector((hm.x, hm.y - 0.04, 0))
    _, pulley = G.cable_column(base, 0.12, face=tuple(face), lift=CABLE_LIFT)
    a = J(rig, f"foot.{sd}") + Vector((0, 0, 0.03))
    G.tube(a - Vector((0.06, 0, 0)), a + Vector((0.06, 0, 0)), r=0.05, name="ankle_cuff")
    G.cable(pulley, a)
    for s_, (p, f, q) in ((1, (pl, fl, ql)), (-1, (pr, fr, qr))):
        side = "L" if s_ == 1 else "R"
        x = base.x + (0.24 if s_ == 1 else -0.24)                   # the upright on that side
        grip(rig, side, Vector((x, base.y, p.z)), (0, 0, 1), q, f)
    return dict(yaw=-85, pitch=6)


def _cable_crunch_old(rig, body):
    p_cable_rope(rig, body, direction=(0, -0.5, 1), dist=1.0)
    return dict(yaw=-80, pitch=6)


def _seated_row(rig, body):
    """Seated cable row: everything lines up with the body's own axis (hips -> feet): foot plate square to
    the legs' push direction, the cable straight forward along that axis to a low column past the feet."""
    seat_only(rig, body, length=0.5)
    hip = J(rig, "root")
    fm = mid(rig, "foot.L", "foot.R")
    fwd = horiz(fm - hip)
    n = horiz(hip - fm)                                 # plate faces back at the soles
    fc, _ = contact(region(body, "feet"), n)
    oriented_pad(fc, n, (0, 0, 1), 0.32, width=0.45, thick=0.04, name="foot_plate")
    G.square_tube((fc.x, fc.y, 0.04), fc - n * 0.03, w=0.05, name="plate_post")
    c, ax, hands = two_hand_bar(rig)
    G.straight_bar(c, length=0.3, axis=tuple(level_axis(ax)))
    pulley = Vector((c.x, fc.y, 0)) + fwd * 0.35
    pulley.z = max(0.15, fc.z - 0.05)
    p = column_for(pulley, -fwd)
    G.cable(p, c)
    G.square_tube((0, hip.y, 0.04), (0, pulley.y, 0.04), w=0.09, name="base_rail")
    bar_grips(rig, c, level_axis(ax), hands)
    return dict(yaw=-85, pitch=6)


def _lat_pulldown(rig, body, length=1.2, width=None):
    c = seat_only(rig, body)
    kp, _ = contact(region(body, "thighs"), (0, 0, -1))
    oriented_pad(kp + Vector((0, -0.05, 0)), (0, 0, -1), (1, 0, 0), 0.4, width=0.12, thick=0.1, name="knee_pad")
    p_cable_bar(rig, body, direction=(0, -0.15, 1), dist=0.9, length=length, lat=True, width=width)
    return dict(yaw=-115, pitch=6)          # from behind his right shoulder: machine beyond him


def _straight_arm(rig, body):
    p_cable_bar(rig, body, direction=(0, -1, 1.2), dist=1.0, length=0.6)
    return dict(yaw=-80, pitch=6)


def _row_one_arm(rig, body, flip_cam=False):
    """Knee and hand of one side on a flat bench, dumbbell in the other hand. The bench (standard height
    after SUPPORT placement, long enough for knee and hand) runs from the knee to the planted hand; the
    hand is set down flat on the pad with a small arm IK."""
    kl, kr = (J(rig, f"lowerleg01.{s}") for s in "LR")
    sup = "L" if kl.z > kr.z else "R"                    # the knee up on the bench
    other = "R" if sup == "L" else "L"
    sh, z = contact(region(body, f"shin.{sup}"), (0, 0, 1))
    hand = J(rig, f"wrist.{sup}")
    ax = horiz(hand - sh)
    length = max(1.3, (Vector((hand.x, hand.y, 0)) - Vector((sh.x, sh.y, 0))).length + 0.5)
    centre = (sh + hand) / 2
    old = G.BENCH_TOP
    G.BENCH_TOP = z + SINK
    root, _ = G.bench(center=(centre.x, centre.y, 0), length=length)
    G.BENCH_TOP = old
    root.rotation_euler = (0, 0, math.atan2(-ax.x, ax.y))
    kit.update()
    # planted hand: wrist straight above a point on the pad, palm flat
    top = z + SINK
    K, fd, pd, kd = hand_frame(rig, sup)
    drop = (K.z - top) - 0.03
    if abs(drop) > 0.01:
        el = J(rig, f"lowerarm01.{sup}")
        B.arm(rig, sup, hand - Vector((0, 0, drop)), el + (el - J(rig, f"upperarm01.{sup}")).normalized() * 0.4)
    palms_flat(rig, sides=sup)
    p_dumbbells(rig, body, sides=other)
    return dict(yaw=-80 if flip_cam else 80, pitch=8)


def _rear_delt(rig, body):
    """Chest-supported reverse fly: chest on an incline bench pad, dumbbells hanging / raised to the sides."""
    td = trunk_dir(rig)
    n = -back_normal(rig)
    c0, _ = contact(region(body, "torso"), n)
    _, c = flush_pad(body, ["torso"], n, td, c0 - td * 0.15, 0.85, name="incline_pad")
    low = c - td * 0.42 - n * 0.07
    high = c + td * 0.3 - n * 0.07
    G.square_tube((low.x, low.y, 0.03), low, w=0.06, name="bench_post")
    G.square_tube((high.x, high.y, 0.03), high, w=0.05, name="bench_strut")
    G.square_tube((low.x, low.y, 0.04), (high.x, high.y, 0.04), w=0.07, name="bench_spine")
    p_dumbbells(rig, body)
    return dict(yaw=-55, pitch=12)


def _leg_extension(rig, body):
    seat_top = contact(region(body, "seat"), (0, 0, 1))[1] + SINK
    knees = [J(rig, f"lowerleg01.{s}") for s in "LR"]
    ankles = [J(rig, f"foot.{s}") for s in "LR"]
    km, am = (knees[0] + knees[1]) / 2, (ankles[0] + ankles[1]) / 2
    sd = (am - km).normalized()
    front = sd.cross(Vector((1, 0, 0))).normalized()
    if front.dot(Vector((0, -1, 0))) < 0:
        front = -front
    rp = roller(body, "lower_shins", -front, shift=None)
    bpy.data.objects.remove(bpy.data.objects["roller"], do_unlink=True)
    td = trunk_dir(rig)
    back_deg = math.degrees(math.atan2(abs(td.y), td.z))
    a = math.radians(back_deg)
    nf = Vector((0, -math.cos(a), math.sin(a)))
    contact_pt = min(region(body, "upper_back"), key=lambda p: p.dot(nf))
    M.leg_extension(km, rp, seat_top, J(rig, "root"), back_deg=back_deg, back_contact=contact_pt)
    seat_handles(rig)
    return dict(yaw=-82, pitch=4)


def seat_handles(rig):
    """Side handles beside the seat where the hands are, gripped: a bar along the seat at the fist,
    long enough to show past the hand, on a frame post down to the floor."""
    for sd in "LR":
        p, f, q, k = fist_guess(rig, sd)
        a = Vector((0, 1, 0))
        G.tube(p - a * 0.14, p + a * 0.14, r=0.018, name="seat_handle", usage=G.GRIPPED)
        G.square_tube(p + a * 0.14, Vector((p.x, p.y + 0.14, 0.03)), w=0.045, name="handle_post")
        G.square_tube(p - a * 0.14, Vector((p.x, p.y - 0.14, 0.03)), w=0.045, name="handle_post")
        grip(rig, sd, p, a, q, f)


def _hip_ab_ad(outer):
    def f(rig, body):
        seat_only(rig, body, length=0.45, width=0.5)
        backrest(rig, body)
        for sd, s in (("L", 1), ("R", -1)):
            n = Vector((-s, 0, 0)) if outer else Vector((s, 0, 0))   # pad face normal, toward the knee
            pad_on(body, f"knee.{sd}", n, (0, -1, 0), 0.3, width=0.12, thick=0.06, name="knee_pad")
        stack_beside(rig)
        if not outer:                     # adduction: he holds the side grab bars (abduction kept as rated ok)
            seat_handles(rig)
        return dict(yaw=-25, pitch=8)
    return f


def _calf_standing(rig, body):
    """Standing calf machine (as in the photo): he stands on a step block on the balls of his feet, FACING
    the weight stack and upright frame; a lever reaches back from the top of the frame over his shoulders
    to a yoke with two shoulder pads; handles on the yoke where his hands are."""
    sp, _ = contact(shoulder_tops(rig, body), (0, 0, -1))
    fwd = horiz(chest_front(rig))
    skin = region(body, "torso") + region(body, "upperarms") + region(body, "head")
    pads = []
    for s in (1, -1):
        pad_c = Vector((sp.x + s * 0.13, sp.y, sp.z))
        under = [p for p in skin if abs(p.x - pad_c.x) < 0.06 and abs(p.y - pad_c.y) < 0.11]
        pad_c.z = max(p.z for p in under) - SINK if under else pad_c.z
        oriented_pad(pad_c, (0, 0, -1), (0, 1, 0), 0.24, width=0.12, thick=0.08, name="shoulder_pad")
        pads.append(pad_c)
    yz = max(p.z for p in pads) + 0.1
    G.square_tube(Vector((0.16, sp.y, yz)), Vector((-0.16, sp.y, yz)), w=0.05, name="yoke")
    for p in pads:
        G.square_tube(Vector((p.x, p.y, yz)), p + Vector((0, 0, 0.08)), w=0.04, name="yoke_post")
    # frame + stack in front of him, facing him
    by = sp.y + fwd.y * 0.6
    tower(by, yz + 0.15, -1 if fwd.y < 0 else 1, width=0.6)
    piv = Vector((0, by + fwd.y * 0.05, yz + 0.05))
    G.disc(piv, 0.06, 0.12, axis=(1, 0, 0), name="pivot_cam")
    G.square_tube(piv, Vector((0, sp.y, yz)), w=0.06, name="calf_lever")
    # step block under the balls of the feet, base frame joining it to the tower
    toes = [p for sd in "LR" for p in region(body, f"foot.{sd}")
            if (p - J(rig, f"foot.{sd}")).dot(J(rig, f"toe1-1.{sd}") - J(rig, f"foot.{sd}")) > 0.6 *
            (J(rig, f"toe1-1.{sd}") - J(rig, f"foot.{sd}")).length_squared]
    tc, tz = contact(toes, (0, 0, 1))
    G.box((tc.x, tc.y, (tz + SINK) / 2), (0.55, 0.16, tz + SINK), name="step_block", bevel=0.01, segments=1)
    G.square_tube((0, tc.y, 0.03), (0, by, 0.03), w=0.08, name="base_rail")
    for sd in "LR":
        p, f, q, k = fist_guess(rig, sd)
        a = Vector((0, 1, 0))
        G.tube(p - a * 0.07, p + a * 0.07, r=0.016, name="handle", usage=G.GRIPPED)
        G.square_tube(p, Vector((p.x, p.y, yz)), w=0.03, name="handle_post")
        grip(rig, sd, p, a, q, f)
    return dict(yaw=-80, pitch=6)


def _hack_squat(rig, body):
    """Hack squat machine: back pad and shoulder pads on a carriage that rides up two rails behind him
    (rails parallel to the back pad, down to a base frame), angled foot platform under the feet, grab
    handles beside the shoulder pads that he holds."""
    td = trunk_dir(rig)
    nb = back_normal(rig)
    bc = backrest(rig, body, reg="torso", length=0.8)
    sp, _ = contact(shoulder_tops(rig, body), (0, 0, -1))
    for sx in (1, -1):
        oriented_pad(sp + Vector((sx * 0.13, 0, 0)), (0, 0, -1), (0, 1, 0), 0.2, width=0.12, thick=0.08,
                     name="shoulder_pad")
    fc, fz = contact(region(body, "feet"), (0, 0, 1))
    plat_n = (Vector((0, 0, 1)) + horiz(-nb) * 0.35).normalized()      # platform tilted up toward the toes
    oriented_pad(fc, plat_n, (1, 0, 0), 0.5, width=0.75, thick=0.05, name="foot_platform")
    # rails: behind the back pad, parallel to it, from the floor up past the shoulders
    rail_dir = td if td.z > 0 else -td
    for sx in (1, -1):
        base = bc - nb * 0.16 + Vector((sx * 0.3, 0, 0))
        lo = base - rail_dir * ((base.z - 0.06) / max(rail_dir.z, 0.3))
        hi = base + rail_dir * 0.75
        G.square_tube(lo, hi, w=0.08, name="hack_rail")
        G.square_tube(bc - nb * 0.07 + Vector((sx * 0.14, 0, 0)), base, w=0.05, name="carriage_arm")
        G.square_tube(sp + Vector((sx * 0.13, 0, 0.08)), Vector((sx * 0.3, base.y, sp.z + 0.08)), w=0.05,
                      name="pad_arm")
    G.square_tube((0, fc.y, 0.04), (0, bc.y - nb.y * 0.5, 0.04), w=0.1, name="base_rail")
    G.square_tube((0.4, fc.y, 0.04), (-0.4, fc.y, 0.04), w=0.08, name="base_cross")
    G.square_tube((0, fc.y, 0.04), fc - plat_n * 0.05, w=0.07, name="platform_post")
    # grab handles where his hands are, on arms from the shoulder-pad frame
    for sd in "LR":
        p, f, q, k = fist_guess(rig, sd)
        a = Vector((0, 0, 1))
        G.tube(p - a * 0.07, p + a * 0.07, r=0.016, name="handle", usage=G.GRIPPED)
        G.square_tube(p + a * 0.07, Vector((p.x, p.y, sp.z + 0.08)), w=0.035, name="handle_arm")
        grip(rig, sd, p, a, q, f)
    return dict(yaw=-75, pitch=6)


def _machine_press(kind):
    """Press machines modelled on the Everkinetic drawings.
    chest: seat + tall backrest; two long press arms rise from pivots low at the front of the machine (in
    front of / below the knees, on a U-shaped base frame) up to horizontal handles that point inward
    toward each other at chest height; the frame runs back under the seat to the backrest post.
    shoulder: seat + backrest, tower with the stack behind, arms swinging from the top of the tower down to
    horizontal handles above the shoulders."""
    def f(rig, body):
        seat = seat_only(rig, body)
        bc = backrest(rig, body, reg="torso", length=0.85)
        nb = back_normal(rig)
        if kind == "chest":
            knee = mid(rig, "lowerleg01.L", "lowerleg01.R")
            fwd = horiz(knee - J(rig, "root"))
            for sd, sx in (("L", 1), ("R", -1)):
                p, fd, q, k = fist_guess(rig, sd)
                inward = Vector((-sx, 0, 0))
                end = p - inward * 0.08                       # the arm's top, just outside the hand
                piv = Vector((sx * 0.36, knee.y + fwd.y * 0.25, 0.18))
                G.disc(piv, 0.06, 0.07, axis=(1, 0, 0), name="pivot_cam")
                G.square_tube(piv, Vector((end.x, end.y, end.z + 0.03)), w=0.055, name="press_arm")
                G.tube(end, p + inward * 0.07, r=0.017, name="handle", usage=G.GRIPPED)
                grip(rig, sd, p, inward, q, fd)
                G.square_tube((piv.x, piv.y, 0.04), piv - Vector((0, 0, 0.06)), w=0.07, name="pivot_post")
            front_y = knee.y + fwd.y * 0.25
            G.square_tube((0.36, front_y, 0.04), (-0.36, front_y, 0.04), w=0.08, name="base_front")
            back_y = bc.y - nb.y * 0.25
            for sx in (0.36, -0.36):
                G.square_tube((sx, front_y, 0.04), (sx, back_y, 0.04), w=0.08, name="base_side")
            G.square_tube((0.36, back_y, 0.04), (-0.36, back_y, 0.04), w=0.08, name="base_back")
            post = bc - nb * 0.09
            G.square_tube((post.x, back_y, 0.04), post, w=0.07, name="back_post")
            ty = back_y - nb.y * 0.25 if abs(nb.y) > 0.2 else back_y + 0.25
            tower(ty, max(bc.z + 0.6, 1.6), 1 if ty < seat.y else -1, width=0.6)
            G.square_tube((0, back_y, 0.04), (0, ty, 0.04), w=0.08, name="frame_rail")
            return dict(yaw=-55, pitch=10)
        ty = bc.y - nb.y * 0.32 if abs(nb.y) > 0.2 else bc.y + 0.32
        sh = mid(rig, "upperarm01.L", "upperarm01.R")
        top = max(sh.z + 0.55, 1.75)
        tower(ty, top, 1 if ty < seat.y else -1, width=0.7)
        G.square_tube((0, seat.y, 0.05), (0, ty, 0.05), w=0.08, name="frame_rail")
        for sd, sx in (("L", 1), ("R", -1)):
            p, fd, q, k = fist_guess(rig, sd)
            a = Vector((0, 1, 0))
            G.tube(p - a * 0.07, p + a * 0.07, r=0.016, name="handle", usage=G.GRIPPED)
            piv = Vector((sx * 0.4, ty, top - 0.12))
            G.disc(piv, 0.06, 0.06, axis=(1, 0, 0), name="pivot_cam")
            bend = Vector((sx * 0.4, p.y, p.z))
            G.square_tube(piv, bend, w=0.05, name="press_arm")
            G.square_tube(bend, p + Vector((sx * 0.02, 0, 0)), w=0.04, name="press_arm")
            grip(rig, sd, p, a, q, fd)
        return dict(yaw=-62, pitch=8)
    return f


def _machine_row(rig, body):
    """Seated row machine (as in the photo): flat seat, footplates against the soles, handles on two lever
    arms that pivot low at the front of the machine; plate horns on the levers; frame rail to the floor."""
    seat = seat_only(rig, body, length=0.9)
    fm = mid(rig, "foot.L", "foot.R")
    hip = J(rig, "root")
    fwd = horiz(fm - hip)
    n = (hip - fm).normalized()
    pc, _ = contact(region(body, "feet"), n)
    for sd in "LR":
        fc, _ = contact(region(body, f"foot.{sd}"), n)
        oriented_pad(fc, n, (0, 0, 1), 0.26, width=0.16, thick=0.03, name="footplate")
    front = pc + fwd * 0.45
    for sd, sx in (("L", 1), ("R", -1)):
        p, f, q, k = fist_guess(rig, sd)
        piv = Vector((sx * 0.3, front.y, 0.25))
        G.disc(piv, 0.06, 0.06, axis=(1, 0, 0), name="pivot_cam")
        G.square_tube((piv.x, piv.y, 0.04), piv - Vector((0, 0, 0.06)), w=0.08, name="pivot_post")
        elbow = Vector((sx * 0.3, p.y - fwd.y * 0.05, p.z))
        G.square_tube(piv, elbow, w=0.05, name="row_lever")
        G.square_tube(elbow, p + Vector((sx * 0.07, 0, 0)), w=0.04, name="row_lever")
        G.tube(p - Vector((0, 0, 0.07)), p + Vector((0, 0, 0.07)), r=0.016, name="handle", usage=G.GRIPPED)
        plate_horn(piv + Vector((0, fwd.y * 0.12, 0.05)), sx, n_plates=2, r=0.2)   # low at the front, clear of the legs
        grip(rig, sd, p, (0, 0, 1), q, f)
    G.square_tube((0, seat.y - fwd.y * 0.5, 0.04), (0, front.y, 0.04), w=0.09, name="base_rail")
    G.square_tube((0.3, front.y, 0.04), (-0.3, front.y, 0.04), w=0.08, name="front_crossbar")
    G.square_tube((0, pc.y, 0.04), pc - n * 0.04, w=0.06, name="footplate_post")
    return dict(yaw=-80, pitch=8)


def tower(y, top, face, x=0.0, width=0.62, name="tower"):
    """Machine tower: base plate, two uprights, top beam, weight stack between the uprights, at depth y,
    `face` = +-Y direction toward the athlete."""
    for s_ in (-1, 1):
        G.square_tube((x + s_ * width / 2, y, 0.05), (x + s_ * width / 2, y, top), w=0.08, name=f"{name}_upright")
    G.square_tube((x - width / 2 - 0.04, y, top), (x + width / 2 + 0.04, y, top), w=0.08, name=f"{name}_beam")
    G.box((x, y, 0.025), (width + 0.2, 0.55, 0.05), name=f"{name}_base")
    M.weight_stack((x, y, 0.05), face=(0, face, 0), height=top - 0.3)


def _pec_deck(reverse):
    """Pec deck: back to the tower, arms close in front. Reverse: chest on the pad, facing the tower."""
    def f(rig, body):
        seat = seat_only(rig, body)
        if reverse:
            c = chest_pad(rig, body)
            ty, face = c.y - 0.35, 1
        else:
            c = backrest(rig, body, reg="torso", length=0.7)
            ty, face = c.y + 0.3, -1
        sh = mid(rig, "upperarm01.L", "upperarm01.R")
        top = sh.z + 0.45
        tower(ty, top, face)
        G.square_tube(Vector((seat.x, seat.y, 0.05)), Vector((0, ty, 0.05)), w=0.08, name="frame_rail")
        handles_lever(rig, lambda sd, p: Vector((0.16 if sd == "L" else -0.16, ty - face * 0.06, top - 0.05)),
                      axis_fn=lambda sd, k: (0, 0, 1))
        return dict(yaw=-40, pitch=10)
    return f


def _hyper(rig, body):
    """Back extension bench: a pad under the front of the hips / upper thighs (the hinge point), an ankle
    roller behind the calves, both on one frame. The hip pad is anchored on the upper thighs right below
    the hip joints: contact with the front-of-thigh skin there, flush over its footprint."""
    hipj = mid(rig, "upperleg01.L", "upperleg01.R")
    kneej = mid(rig, "lowerleg01.L", "lowerleg01.R")
    th = (kneej - hipj).normalized()
    n = th.cross(Vector((1, 0, 0))).normalized()
    if n.dot(-chest_front(rig)) < 0:                 # pad normal points from the pad into the body's front
        n = -n
    # only the upper third of the thighs, plus the lower belly
    pts = [p for p in region(body, "thighs") + region(body, "hips_front")
           if -0.12 < (p - hipj).dot(th) < 0.18]
    c0, _ = contact(pts, n)
    _, hc = flush_pad(body, ["thighs", "hips_front"], n, th, c0 + th * 0.04, 0.32, width=0.4, name="hip_pad")
    print("HYPER hip pad", tuple(round(v, 3) for v in hc), "normal", tuple(round(v, 2) for v in n))
    sf = (shin_front(rig, "L") + shin_front(rig, "R")).normalized()
    rp = roller(body, "lower_shins", sf)             # behind the calves: pushes toward the shin front
    G.square_tube((hc.x, hc.y, 0.03), hc - n * 0.08, w=0.07, name="hyper_post")
    G.square_tube((hc.x, hc.y, 0.04), (rp.x, rp.y, 0.04), w=0.08, name="hyper_rail")
    G.square_tube((rp.x, rp.y, 0.03), rp, w=0.06, name="roller_post")
    return dict(yaw=-82, pitch=6)


def _decline_crunch(rig, body):
    decline_bench(rig, body)
    return dict(yaw=-80, pitch=12)


def _crunch(rig, body):
    return dict(yaw=-80, pitch=8)


def _step_up(rig, body):
    hi = "L" if J(rig, "foot.L").z > J(rig, "foot.R").z else "R"
    fc, _ = contact(region(body, f"foot.{hi}"), (0, 0, 1))
    if fc.z > 0.08:
        G.box((fc.x * 0.5, fc.y, fc.z / 2), (0.6, 0.45, fc.z), name="box", bevel=0.01, segments=1)
    p_dumbbells(rig, body)
    return dict(yaw=-80, pitch=6)


def _t_bar(rig, body):
    """T-bar (landmine) row: the bar end sits just below his hands; two short handles rise from the bar end
    up to the fists (simple silhouette that still reads at icon size); plates on the bar past the end."""
    (pl, fl, ql, _), (pr, fr, qr, _) = fist_guess(rig, "L"), fist_guess(rig, "R")
    c = (pl + pr) / 2
    fm = mid(rig, "foot.L", "foot.R")
    pivot = Vector((fm.x, fm.y + 1.1, 0.05))     # landmine behind the athlete
    end = c - Vector((0, 0, 0.12))               # bar end below the hands
    d = (end - pivot).normalized()
    G.tube(pivot, end + d * 0.05, r=0.025, name="tbar", usage=G.GRIPPED)
    # plate on the bar, at the spot closest to the bar end that is clear of his body (>= 4 cm from skin)
    skin = [p for r_ in ("torso", "thighs", "knees", "shins", "upperarms") for p in region(body, r_)]
    best = None
    hz = (pl.z + pr.z) / 2
    for k in range(0, 13):
        for sgn in (1,):
            pc = end + d * sgn * (0.05 + 0.05 * k)
            if pc.z < hz - 0.04:
                continue
            clear = min(((q - pc) - d * (q - pc).dot(d)).length - 0.16 if abs((q - pc).dot(d)) < 0.04
                        else (q - pc).length for q in skin)
            if clear >= 0.04:
                best = (pc, clear, sgn * (0.05 + 0.05 * k))
                break
        if best:
            break
    pc, clear, off = best or (end - d * 0.4, 0, -0.4)
    G.disc(pc, 0.16, 0.05, d, name="plate")
    G.tube(end, pc + d * 0.1, r=0.025, name="tbar_sleeve", usage=G.GRIPPED)
    print("TBAR plate at", round(off, 2), "m from the bar end, clearance cm", round(clear * 100, 1))
    G.box(pivot, (0.2, 0.2, 0.08), name="landmine")
    for sd, p, f, q in (("L", pl, fl, ql), ("R", pr, fr, qr)):
        h = (p - end).normalized()
        G.tube(end, p + h * 0.06, r=0.017, name="tbar_handle", usage=G.GRIPPED)
        grip(rig, sd, p, h, q, f)
    return dict(yaw=-75, pitch=8)


def rack(c, width=1.4, height=2.1, depth=0.6, hooks=True):
    """Power rack around a bar at c (bar along X): four tall uprights, top frame, the bar on J-hooks."""
    for sx in (-1, 1):
        x = c.x + sx * (width / 2 + 0.05)
        for y in (c.y - depth / 2, c.y + depth / 2):
            G.square_tube((x, y, 0.03), (x, y, height), w=0.07, name="rack_upright")
        G.square_tube((x, c.y - depth / 2, height), (x, c.y + depth / 2, height), w=0.07, name="rack_top")
        G.square_tube((x, c.y - depth / 2, 0.04), (x, c.y + depth / 2, 0.04), w=0.07, name="rack_foot")
        if hooks:
            G.box((x - sx * 0.03, c.y - depth / 2, c.z - 0.03), (0.06, 0.08, 0.06), name="j_hook")
    for y in (c.y - depth / 2, c.y + depth / 2):
        G.square_tube((c.x - width / 2 - 0.05, y, height), (c.x + width / 2 + 0.05, y, height), w=0.07, name="rack_top")


def _inverted_row(rig, body):
    c, ax, hands = two_hand_bar(rig)
    G.pullup_bar(c, width=1.4)                  # two posts and the bar
    bar_grips(rig, c, Vector((1, 0, 0)), hands)
    return dict(yaw=-80, pitch=6)


def _bodyweight(rig, body):
    return dict(yaw=-70, pitch=6)


BUILD = {
    "barbell-row": _barbell_standing, "deadlift": _barbell_standing, "romanian-deadlift": _barbell_standing,
    "sumo-deadlift": lambda r, b: _barbell_standing(r, b) or dict(yaw=-25, pitch=8), "squat": _squat, "front-squat": _front_squat,
    "overhead-press": _barbell_standing, "shrug": _barbell_standing, "upright-row": _barbell_standing,
    "ez-bar-curl": _ez,
    "bicep-curl": _curl, "hammer-curl": _db, "lateral-raise": _db, "front-raise": _db, "dumbbell-shrug": lambda r, b: p_dumbbells(r, b, level=True),
    "bulgarian-split-squat": _db, "walking-lunge": _db, "tricep-kickback": _row_one_arm,
    "dumbbell-overhead-tricep-extension": _goblet, "goblet-squat": _goblet,
    "bench-press": _bench_barbell, "close-grip-bench-press": lambda r, b: _bench_barbell(r, b, width=0.28), "dumbbell-bench-press": _bench_db,
    "dumbbell-fly": lambda r, b: _bench_db(r, b, length=1.4, foot_end=0.55), "skull-crusher": _skull, "lying-leg-raise": _lying_leg_raise,
    "incline-bench-press": _incline_barbell, "incline-dumbbell-press": lambda r, b: _incline_db(r, b, level=True),
    "incline-dumbbell-curl": lambda r, b: _incline_db(r, b, supinate=True), "decline-bench-press": _decline_barbell,
    "seated-dumbbell-press": lambda r, b: _seated_db(r, b, level=True), "arnold-press": lambda r, b: _seated_db(r, b, level=True), "concentration-curl": _concentration,
    "rear-delt-fly": _rear_delt, "preacher-curl": _preacher,
    "pull-up": _pullup, "chin-up": lambda r, b: _pullup(r, b, underhand=True),
    "hanging-leg-raise": _pullup, "chest-dip": _dip,
    "bench-dip": _bench_dip, "inverted-row": _inverted_row,
    "push-up": _push_up, "crunch": _crunch, "glute-bridge": _floor, "russian-twist": _russian_twist,
    "ab-wheel": _ab_wheel, "burpee": _bodyweight, "decline-sit-up": _decline_crunch,
    "back-extension": _hyper, "hip-thrust": _hip_thrust, "kettlebell-swing": _kb_swing,
    "step-up": _step_up, "one-arm-dumbbell-row": _row_one_arm, "t-bar-row": _t_bar,
    "tricep-pushdown": _cable((0, -0.5, 1), "bar", 1.1), "rope-tricep-pushdown": _cable((0, -0.6, 1), "rope", 1.1),
    "cable-curl": _cable((0, -0.6, -1), "bar", 0.9), "face-pull": _cable((0, -1, 0.05), "rope", 1.0),
    "overhead-tricep-extension": _ote, "straight-arm-pulldown": _straight_arm,
    "cable-crunch": _cable_crunch, "cable-fly": _cable_fly, "cable-lateral-raise": _cable_lateral,
    "cable-kickback": _cable_kickback, "seated-row": _seated_row,
    "lat-pulldown": _lat_pulldown, "close-grip-lat-pulldown": lambda r, b: _lat_pulldown(r, b, 1.2, width=0.3),
    "leg-extension": _leg_extension, "seated-leg-curl": _leg_curl_seated, "lying-leg-curl": _leg_curl_lying,
    "hip-abduction-machine": _hip_ab_ad(True), "hip-adduction-machine": _hip_ab_ad(False),
    "seated-calf-raise": _calf_seated, "standing-calf-raise": _calf_standing,
    "leg-press": _leg_press, "hack-squat": _hack_squat,
    "machine-chest-press": _machine_press("chest"), "machine-shoulder-press": _machine_press("shoulder"),
    "machine-row": _seated_row, "pec-deck": _pec_deck(False), "reverse-pec-deck": _pec_deck(True),
}
# where the lowest skin point goes (m above the floor); default 0 (standing / lying on the floor)
LIFT = {"standing-calf-raise": 0.12, "pull-up": 0.45, "chin-up": 0.25, "hanging-leg-raise": 0.4, "chest-dip": 0.3,
        "leg-extension": 0.12, "seated-leg-curl": 0.12}
# or: put the lowest point of a body region at a set height (a bench / seat top). Nothing goes below the floor.
BENCH = G.BENCH_TOP + SINK
SUPPORT = {s: ("torso", BENCH) for s in ("bench-press", "close-grip-bench-press", "dumbbell-bench-press",
                                         "dumbbell-fly", "skull-crusher")}
SUPPORT.update({"leg-extension": ("seat", 0.56), "seated-leg-curl": ("seat", 0.52), "seated-row": ("seat", 0.42),
                "bench-dip": ("feet", BENCH), "lying-leg-curl": ("thighs", 0.66), "machine-row": ("seat", 0.42),
                "machine-shoulder-press": ("seat", 0.45), "machine-chest-press": ("seat", 0.45),
                "decline-bench-press": ("torso", 0.42), "decline-sit-up": ("torso", 0.42)})
# lying on a bench: the head rests on the pad, in line with the trunk (not hanging back over the edge)
HEAD_ON_PAD = set(SUPPORT) - {"dumbbell-fly", "leg-extension", "seated-leg-curl", "seated-row", "bench-dip", "lying-leg-curl",
                              "machine-row", "machine-shoulder-press", "machine-chest-press"}
# extra whole-body turn (world axis, degrees) after levelling, for the view
TILT = {"back-extension": ((1, 0, 0), 8),
        "pull-up": ((1, 0, 0), 10),          # lean forward from the bar (feet go back)
        "rear-delt-fly": ((1, 0, 0), 45)}    # chest lower onto a flatter incline pad
PALMS_FLAT = {"push-up", "glute-bridge"}
FEET_FLAT = {"glute-bridge", "skull-crusher", "dumbbell-fly"}
# camera overrides from the reviews (kit.camera yaw: 0 = in front of him, +-90 = his left/right side, 180 = behind)
CAM = {"front-squat": dict(yaw=-25, pitch=20), "dumbbell-fly": dict(yaw=-140, pitch=30), "bicep-curl": dict(yaw=-30, pitch=6), "ez-bar-curl": dict(yaw=-30, pitch=6), "incline-bench-press": dict(yaw=-40, pitch=10),
       "kettlebell-swing": dict(yaw=-30, pitch=6), "lateral-raise": dict(yaw=-15, pitch=6),
       "reverse-pec-deck": dict(yaw=150, pitch=10), "tricep-kickback": dict(yaw=-80, pitch=8)}


def straight_body(rig):
    """Thighs in line with the trunk (hips neither piked nor sagging): for planks / inverted rows where the
    source view hides the depth."""
    down = (J(rig, "root") - J(rig, "neck01")).normalized()
    for sd in "LR":
        th = (J(rig, f"lowerleg01.{sd}") - J(rig, f"upperleg01.{sd}")).normalized()
        q = th.rotation_difference(down)
        kit.rotate(rig, f"upperleg01.{sd}", q.axis, math.degrees(q.angle))


def hands_to_head(rig, body):
    """Crunch: fingertips on the back of the head (elbows out). Arm IK, wrist just behind the ear."""
    head = J(rig, "head")
    back = -horiz(chest_front(rig)) if abs(chest_front(rig).z) < 0.9 else -chest_front(rig)
    fwd = chest_front(rig)
    up = (J(rig, "head") - J(rig, "neck01")).normalized()
    for sd, sx in (("L", 1), ("R", -1)):
        side = (J(rig, "upperarm01.L") - J(rig, "upperarm01.R")).normalized() * sx
        target = head + up * 0.06 - fwd * 0.07 + side * 0.09
        el = J(rig, f"upperarm01.{sd}") + side * 0.35 + up * 0.2
        B.arm(rig, sd, target, el)


def spread_forearm_twist(rig, share=0.6):
    """Move part of each wrist's twist (about the forearm axis) into the forearm twist bone lowerarm02, and
    keep the hand where it is. A large twist at the wrist alone pinches the skinned wrist thin."""
    mw3 = rig.matrix_world.to_3x3()
    for sd in "LR":
        w, fa = rig.pose.bones[f"wrist.{sd}"], f"lowerarm02.{sd}"
        if fa not in rig.pose.bones:
            continue
        keep = mw3 @ w.matrix.to_3x3()
        q = w.matrix_basis.to_quaternion()
        twist = 2 * math.atan2(q.y, q.w)             # bone Y = along the forearm
        axis = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).normalized()
        kit.rotate(rig, fa, axis, math.degrees(twist) * share)
        R._set_world_rot(rig, f"wrist.{sd}", keep)
        print("TWIST", sd, round(math.degrees(twist), 1), "deg ->", round(math.degrees(twist) * share, 1), "to the forearm")


def palm_up_dot(rig, sd):
    return kit._palm_dir(rig, f"metacarpal3.{sd}").z * -1      # palm faces away from the curl side? see below


def palms_up(rig, sd):
    """Turn the forearm (twist bone, about the forearm axis) so the palm faces the ceiling. The palm
    normal is measured as the direction the middle metacarpal curls toward; tries both signs."""
    ax = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).normalized()
    bone = f"lowerarm02.{sd}" if f"lowerarm02.{sd}" in rig.pose.bones else f"lowerarm01.{sd}"
    best = None
    for step in range(0, 360, 10):
        z = kit._palm_dir(rig, f"metacarpal3.{sd}").z
        if best is None or z > best[0]:
            best = (z, step)
        kit.rotate(rig, bone, ax, 10)
    # now back at the start (360 deg); go to the best
    kit.rotate(rig, bone, ax, best[1])
    print("PALM", sd, "palm normal z", round(kit._palm_dir(rig, f"metacarpal3.{sd}").z, 2), "turned", best[1])


def fly_open(rig, below_deg=10, elbow=20):
    """Dumbbell fly, bottom of the rep: upper arms straight out to the sides (perpendicular to the trunk),
    `below_deg` below horizontal, elbows bent `elbow` degrees with the elbow pointing DOWN (the natural
    hinge): arm IK to the computed wrist point, pole below the elbow, then baked."""
    trunk = (J(rig, "neck01") - J(rig, "root")).normalized()
    for sd, sx in (("L", 1), ("R", -1)):
        sh = J(rig, f"upperarm01.{sd}")
        l1 = (J(rig, f"lowerarm01.{sd}") - sh).length
        l2 = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).length
        side = (J(rig, "upperarm01.L") - J(rig, "upperarm01.R")).normalized() * sx
        side = (side - trunk * side.dot(trunk)).normalized()
        b = math.radians(below_deg)
        ua = (side * math.cos(b) - Vector((0, 0, 1)) * math.sin(b)).normalized()
        el = sh + ua * l1
        fa = (ua * math.cos(math.radians(elbow)) + Vector((0, 0, 1)) * math.sin(math.radians(elbow))).normalized()
        B.arm(rig, sd, el + fa * l2, el - Vector((0, 0, 0.5)) - trunk * 0.1)
        bake_ik(rig, sd, "arm")
        palms_up(rig, sd)
        ua_ = (J(rig, f"lowerarm01.{sd}") - J(rig, f"upperarm01.{sd}")).normalized()
        fa_ = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).normalized()
        hinge = ua_.cross(fa_)
        print("FLY", sd, "upper arm below horizontal", round(math.degrees(math.asin(-ua_.z)), 1),
              "elbow", round(math.degrees(ua_.angle(fa_)), 1), "forearm rises", fa_.z > ua_.z,
              "hinge along trunk", round(abs(hinge.normalized().dot(trunk)), 2) if hinge.length > 1e-4 else None)


def aim_arm(rig, sd, w, pref):
    """Two-bone arm placed by geometry: elbow on the reachable circle, on the side `pref` points to; then
    upper arm and forearm turned to point at the elbow / wrist target."""
    S = J(rig, f"upperarm01.{sd}")
    l1 = (J(rig, f"lowerarm01.{sd}") - S).length
    l2 = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).length
    v = w - S
    dd = min(v.length, l1 + l2 - 1e-3)
    u = v.normalized()
    a = (l1 * l1 - l2 * l2 + dd * dd) / (2 * dd)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    p = (pref - u * pref.dot(u)).normalized()
    E = S + u * a + p * h
    for b, nxt, tgt in ((f"upperarm01.{sd}", f"lowerarm01.{sd}", E), (f"lowerarm01.{sd}", f"wrist.{sd}", None)):
        start = J(rig, b)
        tgt = tgt if tgt is not None else S + u * dd
        d0 = (J(rig, nxt) - start).normalized()
        q = d0.rotation_difference((tgt - start).normalized())
        kit.rotate(rig, b, q.axis, math.degrees(q.angle))
    print("AIM", sd, "elbow err cm", round((J(rig, f"lowerarm01.{sd}") - E).length * 100, 1),
          "wrist err cm", round((J(rig, f"wrist.{sd}") - w).length * 100, 1), "h cm", round(h * 100, 1),
          "pref.f", round(p.dot(pref.normalized()), 2))


def forearm_gap(rig):
    a0, a1, b0, b1 = J(rig, "lowerarm01.L"), J(rig, "wrist.L"), J(rig, "lowerarm01.R"), J(rig, "wrist.R")
    return min((a0.lerp(a1, i / 20) - b0.lerp(b1, j / 20)).length for i in range(21) for j in range(21))


def front_rack(rig, body, bar_c, ax, extra_lift=0.0):
    """Front squat, cross-arm grip: upper arms forward at shoulder height, elbows bent sharply so the
    forearms come back in toward the throat and cross where the hands start (at the wrists); each hand,
    straight off its forearm line, reaches over the bar onto the opposite delt. Left wrist stacked on top."""
    f = horiz(chest_front(rig))
    up = Vector((0, 0, 1))
    mid_ = bar_c.copy()
    for sd, other, dz in (("R", "L", -0.035), ("L", "R", 0.025 + extra_lift * 0.1)):
        S, osh = J(rig, f"upperarm01.{sd}"), J(rig, f"upperarm01.{other}")
        inward = horiz(osh - S).normalized()
        l1 = (J(rig, f"lowerarm01.{sd}") - S).length
        l2 = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).length
        T = Vector((osh.x, osh.y, bar_c.z + 0.005)) + f * 0.03 + up * dz     # hand lands on the opposite delt
        Eh = bar_c.z - 0.05 + dz                                            # elbow just under bar height
        dirE = f * 1.0 + up * ((Eh - S.z) / l1)
        E = S + dirE.normalized() * l1
        W = E + (T - E).normalized() * l2                                   # forearm aims at the hand's goal
        aim_arm(rig, sd, W, (E - (S + W) / 2))
        # hand straight on toward the opposite delt over the bar
        rig.pose.bones[f"wrist.{sd}"].matrix_basis.identity()
        kit.update()
        hand = (J(rig, f"finger3-1.{sd}") - J(rig, f"wrist.{sd}")).normalized()
        goal = (T - J(rig, f"wrist.{sd}")).normalized()
        q = hand.rotation_difference(goal)
        kit.rotate(rig, f"wrist.{sd}", q.axis, math.degrees(q.angle))
        kit.close_hand(rig, sd, curl=(40, 50, 40))
    fl = lambda s_: (J(rig, f"wrist.{s_}") - J(rig, f"lowerarm01.{s_}")).normalized()
    for s_ in "LR":
        ua = (J(rig, f"lowerarm01.{s_}") - J(rig, f"upperarm01.{s_}")).normalized()
        hd = (J(rig, f"finger3-1.{s_}") - J(rig, f"wrist.{s_}")).normalized()
        print("RACK", s_, "elbow flex", round(math.degrees(ua.angle(fl(s_))), 1),
              "wrist bend", round(math.degrees(hd.angle(fl(s_))), 1),
              "elbow ahead of bar cm", round((J(rig, f"lowerarm01.{s_}") - bar_c).dot(f) * 100, 1))
    print("RACK wrists apart cm", round((J(rig, "wrist.L") - J(rig, "wrist.R")).length * 100, 1),
          "hands crossed", (J(rig, "finger3-1.L") - bar_c).dot(ax) * (J(rig, "upperarm01.L") - bar_c).dot(ax) < 0)


def shoulders_forward(rig, cm):
    """Round the shoulders forward (protraction): turn each clavicle about the vertical so the shoulder
    joint moves `cm` toward the front; the arms follow."""
    trunk = (J(rig, "neck01") - J(rig, "root")).normalized()
    fwd = chest_front(rig)
    fwd = (fwd - trunk * fwd.dot(trunk)).normalized()
    for sd in "LR":
        b = f"clavicle.{sd}"
        p0 = J(rig, f"upperarm01.{sd}").dot(fwd)
        for _ in range(40):
            if J(rig, f"upperarm01.{sd}").dot(fwd) - p0 >= cm / 100:
                break
            before = J(rig, f"upperarm01.{sd}").dot(fwd)
            kit.rotate(rig, b, trunk, 1)
            if J(rig, f"upperarm01.{sd}").dot(fwd) < before:
                kit.rotate(rig, b, trunk, -2)
        print("SHFWD", sd, "shoulder moved forward cm", round((J(rig, f"upperarm01.{sd}").dot(fwd) - p0) * 100, 1))


def shoulders_down(rig, cm):
    """Lower the shoulders (depression): turn each clavicle about the body's forward axis so the shoulder
    joint drops `cm`; the arms follow."""
    trunk = (J(rig, "neck01") - J(rig, "root")).normalized()
    fwd = chest_front(rig)
    fwd = (fwd - trunk * fwd.dot(trunk)).normalized()
    for sd in "LR":
        b = f"clavicle.{sd}"
        z0 = J(rig, f"upperarm01.{sd}").dot(trunk)
        for _ in range(40):
            if z0 - J(rig, f"upperarm01.{sd}").dot(trunk) >= cm / 100:
                break
            before = J(rig, f"upperarm01.{sd}").dot(trunk)
            kit.rotate(rig, b, fwd, 1)
            if J(rig, f"upperarm01.{sd}").dot(trunk) > before:
                kit.rotate(rig, b, fwd, -2)
        print("SHDOWN", sd, "shoulder lowered cm", round((z0 - J(rig, f"upperarm01.{sd}").dot(trunk)) * 100, 1))


def arms_forward(rig, deg):
    """Swing both whole arms forward about the shoulder (axis = body's side line) by `deg`."""
    trunk = (J(rig, "neck01") - J(rig, "root")).normalized()
    fwd = chest_front(rig)
    fwd = (fwd - trunk * fwd.dot(trunk)).normalized()
    for sd in "LR":
        ua0 = (J(rig, f"lowerarm01.{sd}") - J(rig, f"upperarm01.{sd}")).normalized()
        a0 = math.degrees(math.asin(max(-1, min(1, ua0.dot(fwd)))))
        ax = trunk.cross(fwd).normalized()
        kit.rotate(rig, f"upperarm01.{sd}", ax, deg)
        ua = (J(rig, f"lowerarm01.{sd}") - J(rig, f"upperarm01.{sd}")).normalized()
        if ua.dot(fwd) < ua0.dot(fwd):
            kit.rotate(rig, f"upperarm01.{sd}", ax, -2 * deg)
            ua = (J(rig, f"lowerarm01.{sd}") - J(rig, f"upperarm01.{sd}")).normalized()
        print("ARMSFWD", sd, "upper arm forward deg", round(a0, 1), "->", round(math.degrees(math.asin(ua.dot(fwd))), 1))


def press_vertical(rig, max_elbow=15, forward=0, out=None):
    """Overhead dumbbell press finish: each arm (upper arm and forearm as one line) set in the body's
    frontal plane at `out` degrees from the trunk axis (None = keep the photo's spread), then tilted
    `forward` degrees toward the front; then the elbow straightened to `max_elbow`."""
    trunk = (J(rig, "neck01") - J(rig, "root")).normalized()
    fwd = chest_front(rig)
    fwd = (fwd - trunk * fwd.dot(trunk)).normalized()
    for sd in "LR":
        side = trunk.cross(fwd).normalized()                 # body's left (+) / right
        side = side if (J(rig, "upperarm01.L") - J(rig, "upperarm01.R")).dot(side) > 0 else -side
        side = side if sd == "L" else -side
        for b in (f"upperarm01.{sd}", f"lowerarm01.{sd}"):
            nxt = f"lowerarm01.{sd}" if b.startswith("upper") else f"wrist.{sd}"
            d = (J(rig, nxt) - J(rig, b)).normalized()
            if out is None:
                want = (d - fwd * d.dot(fwd)).normalized()
            else:
                want = (trunk * math.cos(math.radians(out)) + side * math.sin(math.radians(out))).normalized()
            want = (want * math.cos(math.radians(forward)) + fwd * math.sin(math.radians(forward))).normalized()
            q = d.rotation_difference(want)
            kit.rotate(rig, b, q.axis, math.degrees(q.angle))
        ua = (J(rig, f"lowerarm01.{sd}") - J(rig, f"upperarm01.{sd}")).normalized()
        print("PRESS", sd, "upper arm forward deg", round(math.degrees(math.asin(max(-1, min(1, ua.dot(fwd))))), 1),
              "out from trunk deg", round(math.degrees(math.atan2(ua.dot(side), ua.dot(trunk))), 1),
              "wrist gap cm", round((J(rig, "wrist.L") - J(rig, "wrist.R")).length * 100, 1))
    straighten_elbows(rig, max_elbow)


def untwist_spine(rig):
    """Turn the upper spine about the trunk axis so the shoulder line is parallel to the hip line (no
    twist): symmetric exercises where the fit came out twisted."""
    trunk = (J(rig, "neck01") - J(rig, "root")).normalized()
    flat = lambda v: (v - trunk * v.dot(trunk)).normalized()
    hips = flat(J(rig, "upperleg01.L") - J(rig, "upperleg01.R"))
    shs = flat(J(rig, "upperarm01.L") - J(rig, "upperarm01.R"))
    ang = math.degrees(math.atan2(shs.cross(hips).dot(trunk), shs.dot(hips)))
    for b in ("spine03", "spine02", "spine01"):
        kit.rotate(rig, b, trunk, ang / 3)
    shs2 = flat(J(rig, "upperarm01.L") - J(rig, "upperarm01.R"))
    print("UNTWIST", round(ang, 1), "deg ->", round(math.degrees(shs2.angle(hips)), 1))


def set_elbows(rig, deg, quiet=False):
    """Set both elbows to exactly `deg` degrees of flexion, bending in each arm's own hinge plane (the plane
    of upper arm + forearm; for a straight arm the plane facing the trunk front)."""
    for sd in "LR":
        tgt = deg[sd] if isinstance(deg, dict) else deg
        S, E, W = J(rig, f"upperarm01.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"wrist.{sd}")
        ua, fa = (E - S).normalized(), (W - E).normalized()
        ax = ua.cross(fa)
        if ax.length < 0.05:
            ax = ua.cross(chest_front(rig))
        ax.normalize()
        cur = math.degrees(ua.angle(fa))
        kit.rotate(rig, f"lowerarm01.{sd}", ax, tgt - cur)
        got = math.degrees(ua.angle((J(rig, f"wrist.{sd}") - E).normalized()))
        if abs(got - tgt) > 2:                                   # rotated the wrong way: flip
            kit.rotate(rig, f"lowerarm01.{sd}", ax, -2 * (tgt - cur))
            got = math.degrees(ua.angle((J(rig, f"wrist.{sd}") - E).normalized()))
        if not quiet:
            print("ELBOW", sd, round(cur, 1), "->", round(got, 1))


def elbow_flex(rig, sd):
    S, E, W = J(rig, f"upperarm01.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"wrist.{sd}")
    return math.degrees((E - S).angle(W - E))


def _rigid(objs, pivot, rot3):
    M = Matrix.Translation(pivot) @ rot3.to_4x4() @ Matrix.Translation(-pivot)
    for o in objs:
        o.matrix_world = M @ o.matrix_world


def _handle_dir(o):
    """World direction of a dumbbell's handle: the longest local bounding-box extent."""
    bb = [Vector(c) for c in o.bound_box]
    ext = [max(c[i] for c in bb) - min(c[i] for c in bb) for i in range(3)]
    i = ext.index(max(ext))
    return (o.matrix_world.to_3x3() @ Vector([1 if j == i else 0 for j in range(3)])).normalized()


def bend_after_grip(rig, deg):
    """After the dumbbells are gripped: bake the arm IK, bend each elbow to `deg` (forearm turns about the
    elbow; the dumbbell moves rigidly with the hand), then turn hand + dumbbell about the wrist so the
    handle is level with the floor."""
    for sd in "LR":
        mats = {pb.name: pb.matrix.copy() for pb in rig.pose.bones if pb.name.endswith("." + sd)}
        for pb in rig.pose.bones:
            if pb.name.endswith("." + sd):
                for c in list(pb.constraints):
                    if c.type == "IK":
                        for o in (c.target, c.pole_target):
                            if o and o.name in bpy.data.objects:
                                bpy.data.objects.remove(o, do_unlink=True)
                        pb.constraints.remove(c)
        kit.update()
        for n_ in sorted(mats, key=lambda n: len(rig.pose.bones[n].parent_recursive)):
            rig.pose.bones[n_].matrix = mats[n_]
            kit.update()
        db = [o for o in bpy.data.objects if o.name.startswith(f"Dumbbell_{sd}")]
        S, E, W = J(rig, f"upperarm01.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"wrist.{sd}")
        ua, fa = (E - S).normalized(), (W - E).normalized()
        ax = ua.cross(fa)
        if ax.length < 0.05:
            ax = ua.cross(chest_front(rig))
        ax.normalize()
        cur = math.degrees(ua.angle(fa))
        for sign in (1, -1):
            a = sign * (deg - cur)
            kit.rotate(rig, f"lowerarm01.{sd}", ax, a)
            got = elbow_flex(rig, sd)
            if abs(got - deg) <= 2:
                _rigid(db, E, Matrix.Rotation(math.radians(a), 3, ax))
                break
            kit.rotate(rig, f"lowerarm01.{sd}", ax, -a)
        if db:
            # straighten the wrist (hand in line with the forearm), dumbbell carried along
            mw = rig.matrix_world
            w_old = mw @ rig.pose.bones[f"wrist.{sd}"].matrix
            rig.pose.bones[f"wrist.{sd}"].matrix_basis = Matrix.Identity(4)
            kit.update()
            w_new = mw @ rig.pose.bones[f"wrist.{sd}"].matrix
            D = w_new @ w_old.inverted()
            for o in db:
                o.matrix_world = D @ o.matrix_world
            # level the handle by twisting the forearm (twist bone) about its own axis
            fax = (J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}")).normalized()
            tb = f"lowerarm02.{sd}" if f"lowerarm02.{sd}" in rig.pose.bones else f"lowerarm01.{sd}"
            best = (9, 0)
            for a in range(-90, 91, 2):
                Rm = Matrix.Rotation(math.radians(a), 3, fax)
                hz = abs((Rm @ _handle_dir(db[0])).z)
                best = min(best, (hz, a))
            Wp = J(rig, f"lowerarm01.{sd}")
            kit.rotate(rig, tb, fax, best[1])
            _rigid(db, Wp, Matrix.Rotation(math.radians(best[1]), 3, fax))
            hd = J(rig, f"finger3-1.{sd}") - J(rig, f"wrist.{sd}")
            print("BEND", sd, "wrist bend deg", round(math.degrees(hd.angle(fax)), 1))
            h2 = _handle_dir(db[0])
            print("BEND", sd, "elbow", round(cur, 1), "->", round(elbow_flex(rig, sd), 1),
                  "handle tilt deg", round(math.degrees(math.asin(min(1, abs(h2.z)))), 1))


def build_with_elbows(rig, body, builder, want, tries=7):
    """Run the builder (its grips re-solve the arms with IK), measure the elbows, and if they missed the
    wanted flexion, undo the builder (props, IK constraints, pose) and pre-bend by the measured error."""
    pose0 = {b.name: b.matrix_basis.copy() for b in rig.pose.bones}
    objs0 = set(o.name for o in bpy.data.objects)
    pre = {sd: want for sd in "LR"}
    lo, hi = {sd: 0.0 for sd in "LR"}, {sd: 150.0 for sd in "LR"}
    out = None
    for i in range(tries):
        set_elbows(rig, pre, quiet=True)
        out = builder(rig, body) or {}
        got = {sd: elbow_flex(rig, sd) for sd in "LR"}
        print("ELBOWLOOP", i, {sd: round(got[sd], 1) for sd in "LR"}, "want", want)
        if all(abs(got[sd] - want) <= 4 for sd in "LR") or i == tries - 1:
            break
        for o in [o for o in bpy.data.objects if o.name not in objs0]:
            bpy.data.objects.remove(o, do_unlink=True)
        for pb in rig.pose.bones:
            for c in list(pb.constraints):
                pb.constraints.remove(c)
        for n_, m_ in pose0.items():
            rig.pose.bones[n_].matrix_basis = m_
        kit.update()
        for sd in "LR":                     # result grows with the pre-bend: bracket and bisect
            if got[sd] < want:
                lo[sd] = max(lo[sd], pre[sd])
            else:
                hi[sd] = min(hi[sd], pre[sd])
            step = pre[sd] + (want - got[sd])
            pre[sd] = step if lo[sd] < step < hi[sd] else (lo[sd] + hi[sd]) / 2
    return out


def straighten_elbows(rig, max_flex):
    """Open each elbow until its flexion is at most max_flex degrees (measured, both directions checked)."""
    for sd in "LR":
        for _ in range(60):
            sh, el, w = J(rig, f"upperarm01.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"wrist.{sd}")
            fl = math.degrees((el - sh).angle(w - el))
            if fl <= max_flex:
                break
            ax = (el - sh).cross(w - el).normalized()
            kit.rotate(rig, f"lowerarm01.{sd}", ax, -3)
            if math.degrees((J(rig, f"lowerarm01.{sd}") - sh).angle(J(rig, f"wrist.{sd}") - J(rig, f"lowerarm01.{sd}"))) > fl:
                kit.rotate(rig, f"lowerarm01.{sd}", ax, 6)


def knees_until_feet_below(rig, dz, max_deg=70):
    """Bend the knees (lower legs fold toward the back of the thighs) until both ankles are no higher than
    the hips + dz."""
    for sd in "LR":
        for _ in range(int(max_deg / 3)):
            if J(rig, f"foot.{sd}").z <= J(rig, "root").z + dz:
                break
            hip, kn, an = (J(rig, f"{b}.{sd}") for b in ("upperleg01", "lowerleg01", "foot"))
            ax = (kn - hip).cross(an - kn)
            ax = ax.normalized() if ax.length > 1e-4 else Vector((1, 0, 0))
            z0 = an.z
            kit.rotate(rig, f"lowerleg01.{sd}", ax, 3)
            if J(rig, f"foot.{sd}").z > z0:
                kit.rotate(rig, f"lowerleg01.{sd}", ax, -6)


def head_level(rig, up_deg=0):
    """Turn the neck so the head's up axis is vertical (looking straight ahead), +up_deg chin up."""
    hb = rig.pose.bones["head"]
    hu = (J(rig, "head", ) * 0 + (kit.joint(rig, "head", tail=True) - J(rig, "head"))).normalized()
    side = hu.cross(Vector((0, 0, 1)))
    if side.length < 1e-3:
        return
    side.normalize()
    ang = math.degrees(hu.angle(Vector((0, 0, 1))))
    for sgn in (1, -1):
        kit.rotate(rig, "neck01", side, sgn * ang)
        h2 = (kit.joint(rig, "head", tail=True) - J(rig, "head")).normalized()
        if h2.z > hu.z:
            break
        kit.rotate(rig, "neck01", side, -sgn * ang)
    h2 = (kit.joint(rig, "head", tail=True) - J(rig, "head")).normalized()
    print("HEADLEVEL from", round(ang, 1), "deg off vertical ->", round(math.degrees(h2.angle(Vector((0, 0, 1)))), 1))


def neutral_head(rig):
    """Neck and head back in line with the upper spine (rest pose relative to it)."""
    for b in ("neck01", "neck02", "neck03", "head"):
        if b in rig.pose.bones:
            rig.pose.bones[b].matrix_basis.identity()
    kit.update()


def bend_knees(rig, deg):
    """Bend both knees further by `deg` (lower legs turn at the knee, toward the back of the thigh)."""
    for sd in "LR":
        hip, kn, an = (J(rig, f"{b}.{sd}") for b in ("upperleg01", "lowerleg01", "foot"))
        ax = (kn - hip).cross(an - kn)
        if ax.length < 1e-4:
            ax = Vector((1, 0, 0))
        kit.rotate(rig, f"lowerleg01.{sd}", ax.normalized(), deg)


def feet_to_floor(rig, body, max_deg=60):
    """Seated: open each knee (lower leg swings down/forward) until the foot reaches the floor."""
    for sd in "LR":
        for _ in range(int(max_deg / 3)):
            if min(p.z for p in region(body, f"foot.{sd}")) <= 0.01:
                break
            hip, kn, an = (J(rig, f"{b}.{sd}") for b in ("upperleg01", "lowerleg01", "foot"))
            ax = (kn - hip).cross(an - kn)
            ax = ax.normalized() if ax.length > 1e-4 else Vector((1, 0, 0))
            z0 = J(rig, f"foot.{sd}").z
            kit.rotate(rig, f"lowerleg01.{sd}", ax, -3)
            if J(rig, f"foot.{sd}").z > z0:
                kit.rotate(rig, f"lowerleg01.{sd}", ax, 6)


def roll_upright(rig):
    """Remove sideways lean: turn about the forward axis so the neck is straight above the pelvis."""
    f = horiz(chest_front(rig))
    t = J(rig, "neck01") - J(rig, "root")
    side = f.cross(Vector((0, 0, 1)))
    ang = math.degrees(math.atan2(t.dot(side), t.z))
    kit.rotate(rig, "root", f, ang)
    if abs(math.degrees(math.atan2((J(rig, "neck01") - J(rig, "root")).dot(side), (J(rig, "neck01") - J(rig, "root")).z))) > abs(ang):
        kit.rotate(rig, "root", f, -2 * ang)


def legs_down(rig, body, max_deg=70):
    """Lying on a bench with the feet in the air: swing each thigh down at the hip (knee angle kept) until
    the foot reaches the floor."""
    side = Vector((1, 0, 0))
    for sd in "LR":
        for _ in range(int(max_deg / 3)):
            low = min(p.z for p in region(body, f"foot.{sd}"))
            if low <= 0.01:
                break
            z0 = J(rig, f"foot.{sd}").z
            kit.rotate(rig, f"upperleg01.{sd}", side, 3)
            if J(rig, f"foot.{sd}").z > z0:
                kit.rotate(rig, f"upperleg01.{sd}", side, -6)


def bake_ik(rig, side, kind="arm"):
    """Freeze an IK result: copy the solved bone matrices into the pose, drop the constraint and its
    target/pole empties. Needed before the body is moved (place()), or the hand stays pinned in space."""
    chain = ([f"upperarm01.{side}", f"upperarm02.{side}", f"lowerarm01.{side}", f"lowerarm02.{side}", f"wrist.{side}"]
             if kind == "arm" else
             [f"upperleg01.{side}", f"upperleg02.{side}", f"lowerleg01.{side}", f"lowerleg02.{side}", f"foot.{side}"])
    mats = {b: rig.pose.bones[b].matrix.copy() for b in chain if b in rig.pose.bones}
    end = rig.pose.bones[f"lowerarm02.{side}" if kind == "arm" else f"lowerleg02.{side}"]
    for c in list(end.constraints):
        if c.type == "IK":
            for o in (c.target, c.pole_target):
                if o:
                    bpy.data.objects.remove(o, do_unlink=True)
            end.constraints.remove(c)
    kit.update()
    for b, m in mats.items():
        rig.pose.bones[b].matrix = m
        kit.update()


def hands_back(rig, cm):
    """Push-up: slide each hand along the floor toward the hips until the wrist is `cm` further toward the
    hips than the shoulder joints (measured along the shoulders -> hips line). Arm IK with the elbow kept
    pointing where it did; the wrist keeps its height, so the hands stay planted."""
    sh = (J(rig, "upperarm01.L") + J(rig, "upperarm01.R")) / 2
    ax_b = horiz(J(rig, "root") - sh)
    for sd in "LR":
        w, el, s0 = J(rig, f"wrist.{sd}"), J(rig, f"lowerarm01.{sd}"), J(rig, f"upperarm01.{sd}")
        d = (w - sh).dot(ax_b)
        if d >= cm / 100:
            continue
        out = el - (s0 + w) / 2
        pole = el + (out.normalized() if out.length > 1e-4 else Vector((0, 0, 1))) * 0.5
        B.arm(rig, sd, w + ax_b * (cm / 100 - d), pole)
        bake_ik(rig, sd, "arm")
    print("HANDS_BACK", {sd: dict(toward_hips_cm=round((J(rig, f"wrist.{sd}") - sh).dot(ax_b) * 100, 1),
                                  wrist_z=round(J(rig, f"wrist.{sd}").z, 3)) for sd in "LR"})


def curl_spine(rig, deg_each):
    """Round the back forward (crunch toward the floor) by flexing the spine bones."""
    side = Vector((1, 0, 0))
    for b in ("spine04", "spine03", "spine02", "spine01"):
        f0 = chest_front(rig)
        kit.rotate(rig, b, side, deg_each)
        if chest_front(rig).z > f0.z + 1e-4:      # went the wrong way (chest turning up): flip
            kit.rotate(rig, b, side, -2 * deg_each)


def head_on_pad(rig, body, top, lower=False):
    """Head resting on the bench pad: bend at the neck (3 degree steps) until the lowest head skin is within
    ~1 cm of the pad top, lifting a sinking head or lowering a floating one."""
    side = Vector((1, 0, 0))
    low = min(p.z for p in region(body, "head"))
    for _ in range(30):
        low = min(p.z for p in region(body, "head"))
        err = low - (top - SINK)
        if -0.004 <= err <= 0.012 or (err > 0 and not lower):
            break
        step = 3 if err < 0 else -3                 # + lifts the head (checked below), - lowers it
        z0 = J(rig, "head").z
        kit.rotate(rig, "neck01", side, step)
        moved_up = J(rig, "head").z > z0
        if moved_up != (err < 0):                   # wrong way: undo and turn the other way
            kit.rotate(rig, "neck01", side, -2 * step)
    return round(low, 3)


def palms_flat(rig, sides="LR"):
    """Bend each wrist so the palm faces the floor (hands planted for a push-up)."""
    for sd in sides:
        K, f, p, k = hand_frame(rig, sd)
        down = Vector((0, 0, -1))
        if p.dot(down) < 0.999:
            q = p.rotation_difference(down)
            kit.rotate(rig, f"wrist.{sd}", q.axis, math.degrees(q.angle))


def place(rig, body, slug):
    """Move the body up so the support region sits at its height (or the lowest point at LIFT)."""
    skin = list(B.posed_skin(body, every=4).values())
    low = min(p.z for p in skin)
    if slug in SUPPORT:
        reg, z = SUPPORT[slug]
        dz = z - min(p.z for p in region(body, reg))
        dz = max(dz, -low)
    else:
        dz = LIFT.get(slug, 0.0) - low
    kit.move_root(rig, Vector((0, 0, dz)))


def build(rig, slug, frame):
    body = bpy.data.objects["Athlete"]
    e = MAPPING[slug]
    global CABLE_LIFT
    CABLE_LIFT = 0.28 if frame == 1 else 0.05      # end of the rep: the selected plates are up
    mhr = R.load(ROOT / "build" / "poses" / f"{slug}_{frame}.glb")
    if e.get("blend") and frame == 1:                  # part of the way from the start photo to the end photo
        mhr = R.blend(R.load(ROOT / "build" / "poses" / f"{slug}_0.glb"), mhr, e["blend"])
    R.apply(rig, mhr)
    if e.get("spread"):
        R.spread_shoulders(rig, e["spread"])
    if e.get("straight_body"):
        straight_body(rig)
    R.LOAD = e.get("load", 0.0)
    if e.get("untwist"):
        untwist_spine(rig)
    if e.get("sym"):
        w = 0.5
        if e["sym"] == "high":           # copy the arm raised higher (along the trunk) onto the other side
            up = J(rig, "neck01") - J(rig, "root")
            w = 1.0 if (J(rig, "wrist.R") - J(rig, "root")).dot(up) > (J(rig, "wrist.L") - J(rig, "root")).dot(up) else 0.0
        R.symmetrize_arms(rig, w)
    R.level(rig, e.get("level", "none"), e.get("pitch", 0))
    R.face(rig)
    if e.get("level") in ("stand", "stand_one", "lunge") or slug in FEET_FLAT:
        print("FEET", R.flatten_feet(rig))
    if e.get("hands_back"):
        hands_back(rig, e["hands_back"])
    if e.get("curl"):
        curl_spine(rig, e["curl"])
    if e.get("neutral_head"):
        neutral_head(rig)
    if e.get("bend_knees"):
        bend_knees(rig, e["bend_knees"])
    if e.get("feet_below_hips") is not None:
        knees_until_feet_below(rig, e["feet_below_hips"])
    if e.get("shoulders_down"):
        shoulders_down(rig, e["shoulders_down"])
    if e.get("shoulders_forward"):
        shoulders_forward(rig, e["shoulders_forward"])
    if e.get("arms_forward"):
        arms_forward(rig, e["arms_forward"])
    if e.get("press_vertical"):
        press_vertical(rig, forward=e.get("press_forward", 0), out=e.get("press_out"))
    elif e.get("max_elbow"):
        straighten_elbows(rig, e["max_elbow"])
    if e.get("relevel"):
        R.level(rig, e.get("level", "none"), e.get("pitch", 0))
        R.face(rig)
    if e.get("roll_upright"):
        roll_upright(rig)
    if e.get("flat_trunk"):                     # lying on a flat bench: hips -> neck line horizontal
        t = J(rig, "neck01") - J(rig, "root")
        side = horiz(t).cross(Vector((0, 0, 1)))
        ang = math.degrees(math.atan2(t.z, horiz(t).dot(t)))
        kit.rotate(rig, "root", side, ang)
        if abs((J(rig, "neck01") - J(rig, "root")).z) > abs(t.z):
            kit.rotate(rig, "root", side, -2 * ang)
    if slug in TILT:
        ax, deg = TILT[slug]
        kit.rotate(rig, "root", ax, deg)
    if slug in PALMS_FLAT:
        palms_flat(rig)
    place(rig, body, slug)
    if slug in HEAD_ON_PAD:
        top = min(p.z for p in region(body, "torso"))
        print("HEAD", head_on_pad(rig, body, top + 0.01, lower=bool(e.get("head_down"))))
    if e.get("fly_open"):
        fly_open(rig)
    if e.get("head_level"):
        head_level(rig)
        if e.get("chin_up"):
            side = Vector((1, 0, 0))
            hu0 = (kit.joint(rig, "head", tail=True) - J(rig, "head")).normalized()
            kit.rotate(rig, "neck01", side, -e["chin_up"])
            hu1 = (kit.joint(rig, "head", tail=True) - J(rig, "head")).normalized()
            if horiz(hu1).dot(chest_front(rig)) > horiz(hu0).dot(chest_front(rig)):   # went chin-down: flip
                kit.rotate(rig, "neck01", side, 2 * e["chin_up"])
    if e.get("hands_to_head"):
        hands_to_head(rig, body)
    if e.get("feet_to_floor"):
        feet_to_floor(rig, body)
        R.flatten_feet(rig)
    if e.get("close_fingers"):
        for sd in "LR":
            kit.close_hand(rig, sd, curl=tuple(c * e["close_fingers"] for c in kit.GRIP["curl"]))
    if e.get("legs_down"):
        legs_down(rig, body)
        if slug in FEET_FLAT:
            R.flatten_feet(rig)
    hip = J(rig, "root")
    kit.move_root(rig, Vector((-hip.x, -hip.y, 0)))      # centre the hips over the origin
    spec = dict(yaw=-60, pitch=6)
    if e.get("elbows") is not None:
        spec.update(build_with_elbows(rig, body, BUILD.get(slug, _bodyweight), e["elbows"]))
    else:
        spec.update(BUILD.get(slug, _bodyweight)(rig, body) or {})
    if e.get("bend_after_grip") is not None:
        bend_after_grip(rig, e["bend_after_grip"])
    if e.get("forearm_twist"):
        spread_forearm_twist(rig, e["forearm_twist"])
    spec.update(CAM.get(slug, {}))
    # camera target: middle of everything in the scene
    pts = list(B.posed_skin(body, every=8).values())
    for o in bpy.data.objects:
        if o.type == "MESH" and o.name != "Athlete" and not o.name.startswith("Grooves"):
            pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    spec.setdefault("target", tuple((lo + hi) / 2))
    return spec
