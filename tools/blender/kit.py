"""Scene kit for exercise line art: posing, equipment, line art, SVG export.

Conventions (Blender world): Z up, metres. The athlete faces -Y; his left is +X.
"""
import math
import os
import pathlib

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

ROOT = pathlib.Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"


# ---------------------------------------------------------------- scene -----
def load():
    import os
    bpy.ops.wm.open_mainfile(filepath=str(BUILD / f"athlete_prepped{os.environ.get('ATHLETE', '')}.blend"))
    body = bpy.data.objects["Athlete"]
    rig = bpy.data.objects["AthleteRig"]
    # a live-preview session saved over this file brings its helpers along: drop them
    for o in list(bpy.data.objects):
        if o.name.split(".")[0].split("_")[0] in {"MarkEditor", "GrooveCurves", "Grooves", "LineArt", "Cam"}:
            bpy.data.objects.remove(o, do_unlink=True)
    for m in list(body.modifiers):
        if m.type == "SUBSURF":
            body.modifiers.remove(m)
    sub = body.modifiers.new("Subd", "SUBSURF")
    sub.levels = sub.render_levels = 1
    add_groove_strips(body, rig)  # drawn groove curves (groove_curves.json), built in rest pose
    return body, rig


def joint(rig, bone, tail=False):
    pb = rig.pose.bones[bone]
    return rig.matrix_world @ (pb.tail if tail else pb.head)


def update():
    bpy.context.view_layer.update()


# --------------------------------------------------------------- posing -----
def rotate(rig, bone, axis, deg):
    """Rotate a pose bone about its head, around a WORLD axis ('X','Y','Z' or vector)."""
    pb = rig.pose.bones[bone]
    ax = Vector({"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}[axis]) if isinstance(axis, str) else Vector(axis)
    ax = (rig.matrix_world.inverted().to_3x3() @ ax).normalized()
    m = pb.matrix.copy()
    h = m.translation.copy()
    R = Matrix.Rotation(math.radians(deg), 4, ax)
    pb.matrix = Matrix.Translation(h) @ R @ Matrix.Translation(-h) @ m
    update()


def move_root(rig, offset):
    pb = rig.pose.bones["root"]
    m = pb.matrix.copy()
    m.translation += rig.matrix_world.inverted().to_3x3() @ Vector(offset)
    pb.matrix = m
    update()


def empty(name, loc):
    e = bpy.data.objects.new(name, None)
    e.location = Vector(loc)
    bpy.context.scene.collection.objects.link(e)
    return e


def ik(rig, side, kind, target, pole, pole_angle=-90, stretch=False):
    """kind 'arm' -> hand at target; 'leg' -> ankle at target. pole: world point the elbow/knee points to."""
    end = f"lowerarm02.{side}" if kind == "arm" else f"lowerleg02.{side}"
    t = empty(f"IK_{kind}_{side}", target)
    p = empty(f"Pole_{kind}_{side}", pole)
    c = rig.pose.bones[end].constraints.new("IK")
    c.target, c.pole_target = t, p
    c.pole_angle = math.radians(pole_angle)
    c.chain_count = 4
    c.use_stretch = stretch
    update()
    return t


def bend_spine(rig, axis, total_deg, bones=("spine05", "spine04", "spine03", "spine02", "spine01")):
    for b in bones:
        rotate(rig, b, axis, total_deg / len(bones))


# ------------------------------------------------------------- equipment ----
def _cyl(name, r, depth, loc, axis="X", verts=64):
    """Smooth-shaded cylinder built with bmesh (no operator/context needed: works headless and live)."""
    import bmesh
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r, radius2=r, depth=depth)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    if axis == "X":
        o.rotation_euler = (0, math.radians(90), 0)
    elif axis == "Y":
        o.rotation_euler = (math.radians(90), 0, 0)
    return o


def barbell(center, plate_r=0.19, rot_z=0.0):
    """Olympic bar along X through `center`. Returns the parent empty."""
    root = empty("Barbell", center)
    parts = [_cyl("bar", 0.014, 1.32, (0, 0, 0))]
    for s in (-1, 1):
        parts.append(_cyl("sleeve", 0.025, 0.42, (s * 0.87, 0, 0)))
        parts.append(_cyl("collar", 0.04, 0.03, (s * 0.665, 0, 0)))
        parts.append(_cyl("plate", plate_r, 0.05, (s * 0.71, 0, 0)))
        parts.append(_cyl("hub", 0.07, 0.056, (s * 0.71, 0, 0), verts=40))
    for p in parts:
        p.parent = root
        mark_sharp(p, 50)
        p.lineart.usage = "NO_INTERSECTION"   # a squeezing hand dips into the bar; don't draw that
    root.rotation_euler = (0, 0, math.radians(rot_z))
    update()
    return root


def mark_sharp(obj, deg):
    """Equipment hard edges -> 'sharp' (drawn by the Contour pass at outline weight)."""
    import bmesh
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    for e in bm.edges:
        e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(deg))
    bm.to_mesh(me)
    bm.free()


# --------------------------------------------------------------- camera -----
def camera(yaw_deg, pitch_deg=4, dist=10.0, target=(0, 0, 0.95), lens=100):
    """yaw 0 = straight in front of the athlete; positive yaw = toward his left (+X)."""
    cd = bpy.data.cameras.new("Cam")
    cd.lens = lens
    cam = bpy.data.objects.new("Cam", cd)
    bpy.context.scene.collection.objects.link(cam)
    y, p = math.radians(yaw_deg), math.radians(pitch_deg)
    tgt = Vector(target)
    cam.location = tgt + Vector((math.sin(y) * math.cos(p), -math.cos(y) * math.cos(p), math.sin(p))) * dist
    cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = cam
    sc = bpy.context.scene
    sc.render.resolution_x = sc.render.resolution_y = 2048
    update()
    return cam


# ------------------------------------------------------------- line art -----
# Hand pass: its own Line Art modifier with creases (knuckles, finger folds,
# finger-to-finger separations) and intersections (fingers on the bar).
HAND_LA = dict(crease_deg=145, radius=0.04)


def lineart():
    gd = bpy.data.grease_pencils.new("LineArt")
    gp = bpy.data.objects.new("LineArt", gd)
    bpy.context.scene.collection.objects.link(gp)
    mat = bpy.data.materials.new("Line")
    bpy.data.materials.create_gpencil_data(mat)
    gd.materials.append(mat)
    passes = (
        ("Contour", dict(use_contour=True, use_intersection=True, use_crease=True, use_crease_on_smooth=False,
                         use_crease_on_sharp=True, crease_threshold=math.radians(179))),
        ("Detail", dict(use_edge_mark=True)),
        ("HandOutline", dict(use_contour=True, use_intersection=True)),
        ("HandDetail", dict(use_crease=True, use_crease_on_smooth=True, use_edge_mark=False,
                            crease_threshold=math.radians(HAND_LA["crease_deg"]))),
    )
    for name, opts in passes:
        gd.layers.new(name)
        m = gp.modifiers.new(name, "LINEART")
        m.source_type = "SCENE"
        m.target_layer = name
        m.target_material = mat
        for k in ("use_contour", "use_intersection", "use_crease", "use_edge_mark", "use_material", "use_loose",
                  "use_crease_on_sharp"):
            setattr(m, k, False)
        for k, v in opts.items():
            setattr(m, k, v)
        m.radius = 0.0012 if name.startswith("Hand") else 0.003  # viewport stroke size only
        m.chaining_image_threshold = 0.004
        m.smooth_tolerance = 0.0
    update()
    return gp


def strokes(gp, cam, step=0.01):
    """{layer: [ [((x,y) camera 0..1 y-down, Vector world), ...], ... ]}"""
    sc = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    ev = gp.evaluated_get(dg)
    # headless Line Art pulls strokes toward the camera by stroke_depth_offset (the GUI does not):
    # push them back so world positions sit on the surfaces they came from
    off = next((m.stroke_depth_offset for m in gp.modifiers if m.type == "LINEART"), 0.0) if bpy.app.background else 0.0
    eye = cam.matrix_world.translation
    out = {}
    for layer in ev.data.layers:
        d = layer.current_frame().drawing
        ss = []
        for s in d.strokes:
            if len(s.points) < 2:
                continue
            ws = [gp.matrix_world @ p.position for p in s.points]
            if off:
                ws = [w + (w - eye).normalized() * off for w in ws]
            dense = [ws[0]]
            for a, b in zip(ws, ws[1:]):
                n = max(1, int((b - a).length / step))
                dense += [a.lerp(b, i / n) for i in range(1, n + 1)]
            pts = []
            for w in dense:
                c = world_to_camera_view(sc, cam, w)
                pts.append(((c.x, 1 - c.y), w))
            ss.append(pts)
        out[layer.name] = ss
    return out


# ----------------------------------------------------------- face filter -----
def face_lookup(body, group="face_smooth", thresh=0.25):
    """KD-tree over the posed body; returns fn(world point) -> True if on the face."""
    from mathutils.kdtree import KDTree
    mods = [(m, m.show_viewport) for m in body.modifiers if m.type in ("SUBSURF", "MASK")]
    for m, _ in mods:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    gi = body.vertex_groups[group].index
    face = set()
    for v in body.data.vertices:
        if any(g.group == gi and g.weight > thresh for g in v.groups):
            face.add(v.index)
    bi = body.vertex_groups["body"].index  # visible skin only, not hidden helper meshes
    visible = [v.index for v in body.data.vertices if any(g.group == bi and g.weight > 0.5 for g in v.groups)]
    kd = KDTree(len(visible))
    for i in visible:
        kd.insert(body.matrix_world @ me.vertices[i].co, i)
    kd.balance()
    ev.to_mesh_clear()
    for m, sv in mods:
        m.show_viewport = sv
    update()
    return lambda w: kd.find(w)[1] in face


RAY_IGNORE = {"MarkEditor"}   # editing copies that share the body's place in the live preview


def drop_face_specks(raw, body, cam, rig=None, size=512, face_len=75, head_len=32, head_r=0.18, sil_px=1.5, sil_jump=0.15,
                     on_face=None):
    """Faceless head: drop short outline pieces that are on the face, or anywhere near the head.
    The head silhouette is one long stroke, so it survives. Lengths in camera px at `size`."""
    on_face = on_face or face_lookup(body)   # view-independent: callers with many cameras pass it in
    head = joint(rig, "head") if rig else None
    out = dict(raw)
    keep = []
    # A real silhouette has a depth jump across it (body on one side, background or something farther
    # back on the other). Face marks lie on one smooth surface. Test before dropping anything.
    strokes_ = raw["Contour"]
    sc = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    eye = cam.matrix_world.translation
    fr = [cam.matrix_world @ v for v in cam.data.view_frame(scene=sc)]  # TR, BR, BL, TL

    def ray_depth(x, y):  # x,y camera coords 0..1, y down
        top = fr[3].lerp(fr[0], x)
        bot = fr[2].lerp(fr[1], x)
        target = top.lerp(bot, y)
        d = (target - eye).normalized()
        o = eye
        for _ in range(4):
            hit, loc, _n, _i, ob, _m = sc.ray_cast(dg, o, d)
            if not (hit and ob and ob.name in RAY_IGNORE):
                break
            o = loc + d * 1e-4   # the live preview's MarkEditor body copy: look through it
        return (loc - eye).length if hit else 1e9

    def silhouette(st, k=sil_px / size, n=6):
        votes = 0
        idx = [round(i * (len(st) - 1) / max(1, n - 1)) for i in range(n)]
        for i in idx:
            a = st[max(0, i - 1)][0]
            b = st[min(len(st) - 1, i + 1)][0]
            tx, ty = b[0] - a[0], b[1] - a[1]
            tl = math.hypot(tx, ty) or 1.0
            nx, ny = -ty / tl * k, tx / tl * k
            x, y = st[i][0]
            d1, d2 = ray_depth(x + nx, y + ny), ray_depth(x - nx, y - ny)
            votes += abs(d1 - d2) > sil_jump
        return votes >= n / 2

    for st in strokes_:
        L = sum(math.dist(a[0], b[0]) for a, b in zip(st, st[1:])) * size
        c = sum((w for _, w in st), Vector()) / len(st)
        near_head = head is None or (c - head).length < head_r
        # face_smooth also covers the toes; only the head's marks are face marks
        drop = near_head and L < face_len and sum(on_face(w) for _, w in st) >= 0.6 * len(st)
        if not drop and head is not None and L < head_len:
            drop = near_head
        if drop and not silhouette(st):
            continue
        keep.append(st)
    out["Contour"] = keep
    return out


# ----------------------------------------------------------- hand region -----
def hand_segments(rig):
    """World-space bone segments covering both hands (wrist to fingertips)."""
    segs = []
    for side in "LR":
        for pb in rig.pose.bones:
            n = pb.name
            if n.endswith("." + side) and n.startswith(("wrist", "finger", "metacarpal")):
                segs.append((rig.matrix_world @ pb.head, rig.matrix_world @ pb.tail))
    return segs


def _dist_seg(p, a, b):
    ab = b - a
    t = max(0.0, min(1.0, (p - a).dot(ab) / (ab.length_squared or 1e-9)))
    return (a + ab * t - p).length


def in_hand(p, segs, r):
    return any(_dist_seg(p, a, b) < r for a, b in segs)


def _in_hands_fn(segs, r):
    """in_hand with a cheap per-hand bounding-box reject first (most points are nowhere near a hand)."""
    groups = []
    for side_segs in (segs[: len(segs) // 2], segs[len(segs) // 2:]) if segs else ():
        if not side_segs:
            continue
        pts = [q for ab in side_segs for q in ab]
        lo = [min(q[i] for q in pts) - r for i in range(3)]
        hi = [max(q[i] for q in pts) + r for i in range(3)]
        groups.append((lo, hi, side_segs))

    def fn(p):
        for lo, hi, ss in groups:
            if lo[0] <= p[0] <= hi[0] and lo[1] <= p[1] <= hi[1] and lo[2] <= p[2] <= hi[2] and in_hand(p, ss, r):
                return True
        return False
    return fn


OCCLUDE_M = 0.008   # depth jump that makes an edge between two hand parts visible


def mitten_hands(raw, body, cam, rig, gaps=2, k_px=1.0, size=512):
    """Draw hands the way small illustrations do: one outline around the whole hand (hand-outline
    lines that separate the hand from something else: bar, background, clothes, other body parts)
    plus the `gaps` longest finger-to-finger lines per hand. Hand crease lines are dropped."""
    from mathutils.kdtree import KDTree
    r = HAND_LA["radius"]
    segs = {sd: [sg for sg in hand_segments_side(rig, sd)] for sd in "LR"}
    # which posed skin verts belong to the hands
    hand_v, thumb_v = set(), set()
    for sd in "LR":
        f, t = _skin_indices(body, sd)
        hand_v |= set(f) | set(t)
        thumb_v |= set(t)
    toggled = [m for m in body.modifiers if m.type in {"MASK", "SUBSURF"} and m.show_viewport]
    for m in toggled:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    bi = body.vertex_groups["body"].index
    vis = [v.index for v in body.data.vertices if any(g.group == bi and g.weight > 0.5 for g in v.groups)]
    kd = KDTree(len(vis))
    for i in vis:
        kd.insert(body.matrix_world @ me.vertices[i].co, i)
    kd.balance()
    ev.to_mesh_clear()
    for m in toggled:
        m.show_viewport = True
    update()
    sc = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    eye = cam.matrix_world.translation
    fr = [cam.matrix_world @ v for v in cam.data.view_frame(scene=sc)]  # TR, BR, BL, TL

    def label(x, y):
        top = fr[3].lerp(fr[0], x)
        bot = fr[2].lerp(fr[1], x)
        hit, loc, _, _, ob, _ = sc.ray_cast(dg, eye, (top.lerp(bot, y) - eye).normalized())
        if not hit:
            return "bg", 0.0
        if ob.original.name == body.name:
            vi = kd.find(loc)[1]
            if vi in hand_v:
                return ("thumb" if vi in thumb_v else "hand"), (loc - eye).length
            return "body", 0.0
        return ob.original.name, 0.0

    k = k_px / size
    outline, inner = [], {"L": [], "R": []}
    for st in raw.get("HandOutline", []):
        lab = []
        for i, (xy, w) in enumerate(st):
            if not any(in_hand(w, segs[sd], r) for sd in "LR"):
                lab.append(True)
                continue
            a_, b_ = st[max(i - 1, 0)][0], st[min(i + 1, len(st) - 1)][0]
            dx, dy = b_[0] - a_[0], b_[1] - a_[1]
            dl = math.hypot(dx, dy) or 1
            nx, ny = -dy / dl * k, dx / dl * k
            (l1, d1), (l2, d2) = label(xy[0] + nx, xy[1] + ny), label(xy[0] - nx, xy[1] - ny)
            handish = {"hand", "thumb"}
            if l1 in handish and l2 in handish:
                # inside the hand: keep only where one part lies in front of another (thumb over the
                # fingers, a finger over the palm) - that edge shows; touching skin does not
                lab.append(l1 != l2 or abs(d1 - d2) > OCCLUDE_M)
            else:
                lab.append(l1 != l2)
        # smooth labels (no flicker), then split into runs
        sm = [sum(lab[max(0, i - 2):i + 3]) * 2 > len(lab[max(0, i - 2):i + 3]) for i in range(len(lab))]
        cur, keep = [], None
        for pt, v in zip(st, sm + [None]):
            if v is None:
                break
            if keep is None or v == keep:
                cur.append(pt)
            else:
                (outline if keep else inner_append(inner, segs, r)).append(cur + [pt])
                cur = [pt]
            keep = v
        if cur:
            (outline if keep else inner_append(inner, segs, r)).append(cur)
    out = dict(raw)
    out["HandOutline"] = [c for c in outline if len(c) > 1]
    gap_lines = []
    for sd, cands in inner.items():
        # a finger gap lies along the outer finger segments, not on the palm
        fseg = [(joint(rig, f"finger{f}-{k_}.{sd}"), joint(rig, f"finger{f}-{k_}.{sd}", tail=True))
                for f in (2, 3, 4, 5) for k_ in (2, 3)]
        cands = [c for c in cands if len(c) > 1 and
                 sum(min(_dist_seg(w, a, b) for a, b in fseg) < 0.012 for _, w in c) >= 0.7 * len(c)]
        cands.sort(key=lambda c: -sum(math.dist(a[0], b[0]) for a, b in zip(c, c[1:])))
        gap_lines += cands[:gaps]
    out["HandDetail"] = gap_lines
    return out


class inner_append:
    """Routes an inner (finger-to-finger) run to the hand it belongs to."""
    def __init__(self, inner, segs, r):
        self.inner, self.segs, self.r = inner, segs, r

    def append(self, run):
        mid = run[len(run) // 2][1]
        sd = min("LR", key=lambda s_: min(_dist_seg(mid, a, b) for a, b in self.segs[s_]))
        self.inner[sd].append(run)


def hand_segments_side(rig, side):
    return [(rig.matrix_world @ pb.head, rig.matrix_world @ pb.tail) for pb in rig.pose.bones
            if pb.name.endswith("." + side) and pb.name.startswith(("wrist", "finger", "metacarpal"))]


def split_hands(layers, rig, r=None):
    """Hand layer keeps only hand-region pieces; other layers lose them."""
    r = r or HAND_LA["radius"]
    segs = hand_segments(rig)
    inside_fn = _in_hands_fn(segs, r)
    out = {}
    for name, ss in layers.items():
        want_inside = name.startswith("Hand")
        pieces = []
        for s in ss:
            raw = [inside_fn(pt[1]) for pt in s]
            # majority filter: no flicker along the region boundary
            k = 4
            lab = [sum(raw[max(0, i - k):i + k + 1]) * 2 > len(raw[max(0, i - k):i + k + 1]) for i in range(len(raw))]
            cur = []
            for pt, inside in zip(s, lab):
                if inside == want_inside:
                    cur.append(pt[0])
                elif cur:
                    cur.append(pt[0])  # overlap one point so the line stays continuous
                    pieces.append(cur)
                    cur = []
            if cur:
                pieces.append(cur)
        out[name] = [p for p in pieces if len(p) > 1]
    return out


def hand_windows(rig, cam, margin=0.09):
    """Camera-space square windows around each hand, for close-up previews."""
    sc = bpy.context.scene
    wins = {}
    for side in "LR":
        c = fist_center(rig, side)
        cc = world_to_camera_view(sc, cam, c)
        e = world_to_camera_view(sc, cam, c + cam.matrix_world.to_3x3() @ Vector((margin, 0, 0)))
        h = abs(e.x - cc.x)
        wins[side] = (cc.x - h, 1 - cc.y - h, cc.x + h, 1 - cc.y + h)
    return wins


# ------------------------------------------------------------ SVG export ----
# Widths in px at the 512 output. Only FREE stroke ends taper; ends that meet
# another line keep full width and get a round cap, so the art has no gaps.
STYLE = {
    # min_len: free specks shorter than this are dropped; min_loop: closed loops shorter
    # than this are dropped (eye/mouth remnants); strict: drop short pieces even if connected.
    "Contour": dict(w=2.2, taper=0.3, min_len=6, min_loop=40, strict=False),
    "Detail": dict(w=1.7, taper=0.5, min_len=14, min_loop=40, strict=True),
    # hands: same weight as the body; the only interior lines are a couple of finger gaps
    "HandOutline": dict(w=2.2, taper=0.3, min_len=2, min_loop=0, strict=False),
    "HandDetail": dict(w=1.5, taper=0.5, min_len=3, min_loop=0, strict=False),
    # equipment outlines: a little lighter than the body so the figure stays the focus
    "Gear": dict(w=1.7, taper=0.3, min_len=6, min_loop=0, strict=False),
}
JOIN_PX = 4.0   # endpoints closer than this (same layer) are merged into one stroke
CONN_PX = 5.0   # an end this close to any other line counts as connected (no taper)


def _chaikin(pts, n=2):
    for _ in range(n):
        if len(pts) < 3:
            return pts
        q = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            q += [(0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]),
                  (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1])]
        q.append(pts[-1])
        pts = q
    return pts


def _length(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _dedupe(pts, eps=0.05):
    out = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, out[-1]) > eps:
            out.append(p)
    return out


def _join(strokes, eps):
    """Greedily merge strokes whose endpoints touch."""
    ss = [list(s) for s in strokes if len(s) > 1]
    merged = True
    while merged:
        merged = False
        i = 0
        while i < len(ss):
            a = ss[i]
            j = i + 1
            while j < len(ss):
                b = ss[j]
                if math.dist(a[-1], b[0]) < eps:
                    a = a + b[1:]
                elif math.dist(a[-1], b[-1]) < eps:
                    a = a + b[::-1][1:]
                elif math.dist(a[0], b[-1]) < eps:
                    a = b + a[1:]
                elif math.dist(a[0], b[0]) < eps:
                    a = b[::-1] + a[1:]
                else:
                    j += 1
                    continue
                ss[i] = a
                del ss[j]
                merged = True
            i += 1
    return ss


class _Grid:
    def __init__(self, cell):
        self.c, self.g = cell, {}

    def add(self, p, sid):
        k = (int(p[0] // self.c), int(p[1] // self.c))
        self.g.setdefault(k, []).append((p, sid))

    def near(self, p, r, exclude):
        kx, ky = int(p[0] // self.c), int(p[1] // self.c)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for q, sid in self.g.get((kx + dx, ky + dy), ()):
                    if sid != exclude and math.dist(p, q) < r:
                        return True
        return False


def _ribbon(pts, w, taper, free_start, free_end):
    """Filled outline of a polyline: full width, tapering only toward free ends, round caps."""
    # Near-duplicate or back-tracking points flip the side direction for one vertex; the outline then
    # folds over itself and the fold cancels the fill (thin dark notches). Thin them out first.
    keep_ = [pts[0]]
    for q in pts[1:-1]:
        if math.dist(q, keep_[-1]) >= max(0.35, w * 0.3):
            keep_.append(q)
    if len(pts) > 1:
        if len(keep_) > 1 and math.dist(pts[-1], keep_[-1]) < max(0.35, w * 0.3):
            keep_[-1] = pts[-1]
        else:
            keep_.append(pts[-1])
    pts = keep_
    n = len(pts)
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    L = cum[-1] or 1e-6
    ramp = min(L * 0.35, 14.0) or 1e-6
    lo = 1 - taper

    def prof(d):
        v = 1.0
        if free_start:
            v = min(v, lo + (1 - lo) * min(1, d / ramp) ** 0.7)
        if free_end:
            v = min(v, lo + (1 - lo) * min(1, (L - d) / ramp) ** 0.7)
        return v

    left, right, normals = [], [], []
    prev = None
    for i, p in enumerate(pts):
        a, b = pts[max(i - 2, 0)], pts[min(i + 2, n - 1)]  # wider window: steadier direction
        dx, dy = b[0] - a[0], b[1] - a[1]
        dl = math.hypot(dx, dy)
        if dl < 1e-9 and prev:
            nx, ny = prev
        else:
            dl = dl or 1
            nx, ny = -dy / dl, dx / dl
        prev = (nx, ny)
        hw = w * prof(cum[i]) / 2
        normals.append((nx, ny, hw))
        left.append((p[0] + nx * hw, p[1] + ny * hw))
        right.append((p[0] - nx * hw, p[1] - ny * hw))

    def cap(p, nx, ny, hw, sgn):
        # semicircle from left side to right side around the end
        base = math.atan2(ny, nx)
        return [(p[0] + hw * math.cos(base + sgn * math.pi * k / 6), p[1] + hw * math.sin(base + sgn * math.pi * k / 6))
                for k in range(1, 6)]

    nx, ny, hw = normals[-1]
    end_cap = cap(pts[-1], nx, ny, hw, -1)
    nx, ny, hw = normals[0]
    start_cap = cap(pts[0], -nx, -ny, hw, -1)
    ring = left + end_cap + right[::-1] + start_cap
    return "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in ring) + " Z"


LAST_DRAWN = {}   # what the last full export drew (px polylines + camera->px transform), for audits


def export_svg(layers, path, size=512, pad=24, color="#ffffff", window=None, stroke_scale=1.0):
    """layers: {name: [[(x,y), ...], ...]} in camera space. window=(minx,miny,maxx,maxy) for close-ups."""
    import os
    if window:
        minx, miny, maxx, maxy = window
        pad = 0
    else:
        allp = [p for ss in layers.values() for s in ss for p in s]
        xs, ys = [p[0] for p in allp], [p[1] for p in allp]
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    s = (size - 2 * pad) / max(maxx - minx, maxy - miny)
    ox = (size - (maxx - minx) * s) / 2 - minx * s
    oy = (size - (maxy - miny) * s) / 2 - miny * s
    k = stroke_scale
    if not window:
        LAST_DRAWN.clear()
        LAST_DRAWN.update(s=s, ox=ox, oy=oy, size=size, lines=[])
    # to px, join per layer
    px = {}
    for name, ss in layers.items():
        tss = [_dedupe([(x * s + ox, y * s + oy) for x, y in st]) for st in ss]
        px[name] = [t for t in _join([t for t in tss if len(t) > 1], JOIN_PX * k) if len(t) > 1]
    # connectivity index over every line
    grid = _Grid(CONN_PX * k)
    sid = 0
    ids = {}
    for name, ss in px.items():
        for i, st in enumerate(ss):
            ids[(name, i)] = sid
            for p in st:
                grid.add(p, sid)
            sid += 1
    debug = os.environ.get("LA_DEBUG_COLORS")
    palette = {"Contour": "#ffffff", "Detail": "#4fc3f7", "HandOutline": "#ffb74d", "HandDetail": "#e57373",
               "Gear": "#aed581"}
    d, parts = [], {}
    for name, ss in px.items():
        st = STYLE[name]
        for i, pts in enumerate(ss):
            if window and not any(-20 < x < size + 20 and -20 < y < size + 20 for x, y in pts):
                continue
            me = ids[(name, i)]
            closed = math.dist(pts[0], pts[-1]) < JOIN_PX * k and len(pts) > 3
            fs = not closed and not grid.near(pts[0], CONN_PX * k, me)
            fe = not closed and not grid.near(pts[-1], CONN_PX * k, me)
            ln = _length(pts)
            if closed and ln < st["min_loop"] * k:
                continue  # small closed loop (face remnant)
            if (st["strict"] or (fs and fe)) and ln < st["min_len"] * k:
                continue  # speck
            rib = _ribbon(_chaikin(pts), st["w"] * k, st["taper"], fs, fe)
            if not window:
                LAST_DRAWN["lines"].append((name, pts))
            d.append(rib)
            parts.setdefault(name, []).append(rib)
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">'
    if debug:
        body = "".join(f'<path fill="{palette[k_]}" d="{" ".join(v)}"/>' for k_, v in parts.items())
    else:
        body = f'<path fill="{color}" fill-rule="nonzero" d="{" ".join(d)}"/>'
    pathlib.Path(path).write_text(head + body + "</svg>\n")
    return len(d)


# ----------------------------------------------------------------- grip -----
# Finger curl axis = bone-local +X (probed: moves fingertips toward the palm).
GRIP = dict(curl=(50, 78, 55), spread=(-4, -1, 1, 4), thumb=(10, 25, 30))


def close_hand(rig, side, curl=None, thumb=None):
    curl = curl or GRIP["curl"]
    thumb = thumb or GRIP["thumb"]
    for f in range(2, 6):
        for k in (1, 2, 3):
            pb = rig.pose.bones[f"finger{f}-{k}.{side}"]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (math.radians(curl[k - 1]), 0, math.radians(GRIP["spread"][f - 2]) if k == 1 else 0)
    for k in (1, 2, 3):
        pb = rig.pose.bones[f"finger1-{k}.{side}"]
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (math.radians(thumb[k - 1]), 0, 0)
    update()


def fist_center(rig, side):
    pts = []
    for f in range(2, 6):
        pts.append(joint(rig, f"finger{f}-1.{side}"))
        pts.append(joint(rig, f"finger{f}-3.{side}"))
    return sum(pts, Vector()) / len(pts)


# ------------------------------------------------------ contact grip v2 -----
BAR_R = 0.014        # Olympic bar radius
FINGER_R = 0.0085    # finger half-thickness: bone axis to skin
CONTACT = BAR_R + FINGER_R


def _hand_frame(rig, side):
    """(knuckle point K, finger dir f, palm normal p) from bone positions."""
    w = joint(rig, f"wrist.{side}")
    k2, k5 = joint(rig, f"finger2-1.{side}"), joint(rig, f"finger5-1.{side}")
    K = (k2 + k5) / 2
    n = (k2 - w).cross(k5 - w).normalized()
    p = -n if side == "L" else n       # palm side (probed: curl +X moves tips toward it)
    f = (K - w)
    f = (f - p * f.dot(p)).normalized()
    return K, f, p


def _bar_closest(P, b, a):
    return b + a * (P - b).dot(a)


def _frame_matrix(f, p):
    k = f.cross(p).normalized()
    return Matrix((k, f, p)).transposed()


def orient_hand(rig, side, palm_dir, finger_dir):
    p_d = Vector(palm_dir).normalized()
    f_d = Vector(finger_dir)
    f_d = (f_d - p_d * f_d.dot(p_d)).normalized()
    _, f_c, p_c = _hand_frame(rig, side)
    R = _frame_matrix(f_d, p_d) @ _frame_matrix(f_c, p_c).transposed()
    axis, ang = R.to_quaternion().to_axis_angle()
    if ang > 1e-4:
        rotate(rig, f"wrist.{side}", axis, math.degrees(ang))


def _min_dist_to_bar(points, b, a):
    return min((P - _bar_closest(P, b, a)).length for P in points)


def _seg_points(A, B, n=6):
    return [A.lerp(B, i / n) for i in range(n + 1)]


def _chain_points(rig, side, finger, from_k):
    pts = []
    for k in range(from_k, 4):
        pb = rig.pose.bones[f"finger{finger}-{k}.{side}"]
        A, B = rig.matrix_world @ pb.head, rig.matrix_world @ pb.tail
        pts += _seg_points(A, B)
    return pts


def wrap_finger(rig, side, finger, b, a, step=4, max_deg=115, axis="x", sign=1):
    """Curl each joint (base -> tip) as far as possible without entering the bar."""
    for k in (1, 2, 3):
        pb = rig.pose.bones[f"finger{finger}-{k}.{side}"]
        pb.rotation_mode = "XYZ"
        base = getattr(pb.rotation_euler, axis)
        best = base
        # a finger that already touches the bar may still curl, just never deeper in
        limit = min(CONTACT, _min_dist_to_bar(_chain_points(rig, side, finger, k), b, a) - 0.0005)
        # max_deg is the total bend of the joint (repeated passes must not add up past it)
        room = max_deg - sign * math.degrees(base)
        ang = step
        while ang <= room:
            setattr(pb.rotation_euler, axis, base + sign * math.radians(ang))
            rig.update_tag()
            bpy.context.view_layer.update()
            if _min_dist_to_bar(_chain_points(rig, side, finger, k), b, a) < limit:
                break
            best = base + sign * math.radians(ang)
            ang += step
        setattr(pb.rotation_euler, axis, best)
        bpy.context.view_layer.update()


def forearm_dir(rig, side):
    return (joint(rig, f"lowerarm02.{side}", tail=True) - joint(rig, f"lowerarm01.{side}")).normalized()


def wrist_angles(rig, side):
    """(deviation, flexion) of the hand vs the forearm in degrees: sideways bend in the palm plane,
    and bend toward/away from the palm."""
    fo = forearm_dir(rig, side)
    _, f, p = _hand_frame(rig, side)
    k = f.cross(p).normalized()
    dev = math.degrees(math.atan2(fo.dot(k), fo.dot(f)))
    flex = math.degrees(math.atan2(fo.dot(p), fo.dot(f)))
    return round(dev), round(flex)


def _follow_dir(rig, side, palm_dir, finger_dir, follow, max_tilt):
    """finger_dir tilted toward the forearm's direction (in the palm plane) by `follow`, capped."""
    p_d = Vector(palm_dir).normalized()
    f0 = Vector(finger_dir)
    f0 = (f0 - p_d * f0.dot(p_d)).normalized()
    if follow <= 0:
        return f0
    fo = forearm_dir(rig, side)
    fo = (fo - p_d * fo.dot(p_d))
    if fo.length < 1e-6:
        return f0
    fo.normalize()
    ang = min(f0.angle(fo) * follow, math.radians(max_tilt))
    axis = f0.cross(fo)
    if axis.length < 1e-6:
        return f0
    from mathutils import Quaternion
    return (Quaternion(axis.normalized(), ang) @ f0).normalized()


# ---- fixed tube grip -------------------------------------------------------
# A hand on a bar is always the same closed fist around a tube. The fist is a fixed pose (scaled
# so its inner circle fits the bar), and the whole hand is placed so the bar runs through it.
# tube grip: knuckles bend a little, middle joints a lot -> bar lies along the base of the fingers
GRIP_CURL = {2: (30, 105, 40), 3: (30, 105, 40), 4: (30, 105, 40), 5: (28, 100, 40)}  # deg, joints 1..3


HAND_SCALE = 1.12   # illustrators draw hands a little big so they read at small sizes


def _reset_hand(rig, side):
    pb = rig.pose.bones[f"wrist.{side}"]
    pb.rotation_quaternion = (1, 0, 0, 0)
    pb.rotation_euler = (0, 0, 0)
    pb.scale = (HAND_SCALE,) * 3
    for f in range(1, 6):
        for k in (1, 2, 3):
            b = rig.pose.bones[f"finger{f}-{k}.{side}"]
            b.rotation_mode = "XYZ"
            b.rotation_euler = (0, 0, 0)
    update()


def _set_fist(rig, side, scale):
    for f, curl in GRIP_CURL.items():
        for k, a in zip((1, 2, 3), curl):
            rig.pose.bones[f"finger{f}-{k}.{side}"].rotation_euler = (math.radians(a * scale), 0, 0)
    update()


def _circle3(points):
    import numpy as np
    P = np.array([tuple(q) for q in points])
    c0 = P.mean(0)
    _, _, vt = np.linalg.svd(P - c0)
    e1, e2 = vt[0], vt[1]
    xy = np.stack([(P - c0) @ e1, (P - c0) @ e2], 1)
    A = np.c_[2 * xy, np.ones(len(xy))]
    cx, cy, k = np.linalg.lstsq(A, (xy ** 2).sum(1), rcond=None)[0]
    return Vector(c0 + cx * e1 + cy * e2), math.sqrt(max(k + cx * cx + cy * cy, 0))


def fist_frame(rig, side):
    """(centre C, axis A index->pinky, radius r) of the tube the curled fingers enclose."""
    cs, rs = [], []
    for f in (2, 3, 4, 5):
        pts = [joint(rig, f"finger{f}-{k}.{side}") for k in (1, 2, 3)] + [joint(rig, f"finger{f}-3.{side}", tail=True)]
        c, r = _circle3(pts)
        cs.append(c)
        rs.append(r)
    A = (cs[-1] - cs[0]).normalized()
    C = sum(cs, Vector()) / len(cs)
    return C, A, sum(rs[:3]) / 3


_SKIN_IDX = {}
_GRIP_LOCAL = {}
SKIN_GAP = 0.0008     # skin to bar surface when gripping


def _grip_body(rig):
    ob = bpy.data.objects.get("Athlete")
    if ob:
        return ob
    return next(o for o in bpy.data.objects if o.type == "MESH" and "body" in o.vertex_groups
                and any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers))


def _skin_indices(body, side):
    """Visible skin verts of fingers 2-5 + palm, and of the thumb, for one hand."""
    key = (body.name, side)
    if key not in _SKIN_IDX:
        names = {g.index: g.name for g in body.vertex_groups}
        bi = body.vertex_groups["body"].index
        fingers, thumb = [], []
        for v in body.data.vertices:
            if not any(g.group == bi and g.weight > 0.5 for g in v.groups):
                continue
            w = {names[g.group]: g.weight for g in v.groups}
            if sum(x for n, x in w.items() if n.startswith("finger1-") and n.endswith(side)) > 0.3:
                thumb.append(v.index)
            elif sum(x for n, x in w.items() if (n.startswith("finger") or n.startswith("metacarpal") or n == f"wrist.{side}")
                     and n.endswith(side) and not n.startswith("finger1-")) > 0.3:   # palm = metacarpal groups
                fingers.append(v.index)
        _SKIN_IDX[key] = (fingers, thumb)
    return _SKIN_IDX[key]


def _skin_points(body, idx):
    """Posed (armature only) world positions of the given base-mesh verts."""
    toggled = [m for m in body.modifiers if m.type in {"MASK", "SUBSURF"} and m.show_viewport]
    for m in toggled:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    mw = body.matrix_world
    pts = [mw @ me.vertices[i].co for i in idx]
    ev.to_mesh_clear()
    for m in toggled:
        m.show_viewport = True
    return pts


def _hand_bvh(body, side):
    """BVH of the posed hand skin (fingers, palm, thumb) only."""
    from mathutils.bvhtree import BVHTree
    fingers, thumb = _skin_indices(body, side)
    keep = set(fingers) | set(thumb)
    toggled = [m for m in body.modifiers if m.type in {"MASK", "SUBSURF"} and m.show_viewport]
    for m in toggled:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    mw = body.matrix_world
    verts = [mw @ v.co for v in me.vertices]
    polys = [tuple(pl.vertices) for pl in me.polygons if all(i in keep for i in pl.vertices)]
    ev.to_mesh_clear()
    for m in toggled:
        m.show_viewport = True
    return BVHTree.FromPolygons(verts, polys), [verts[i] for i in fingers]


def _fist_opening(rig, side, body, n_rays=24, reach=0.05, need=0.875, coarse=False):
    """(centre, axis, radius) of the bar-shaped hole inside the fist, world space.
    A point counts as inside only if rays shot outward from it (around the axis) hit the hand."""
    import numpy as np
    C0, A, _ = fist_frame(rig, side)
    bvh, fpts = _hand_bvh(body, side)
    e1 = A.orthogonal().normalized()
    e2 = A.cross(e1).normalized()
    dirs = [e1 * math.cos(2 * math.pi * i / n_rays) + e2 * math.sin(2 * math.pi * i / n_rays) for i in range(n_rays)]
    best = None
    passes = ((0.002, 0.026, C0), (0.0005, 0.002, None)) if coarse else ((0.001, 0.026, C0), (0.0002, 0.0012, None))
    for step, span, base in passes:
        if base is None:
            if best is None:
                break
            base = best[1]
        g = np.arange(-span, span + 1e-9, step)
        for u in g:
            for v in g:
                c = base + e1 * float(u) + e2 * float(v)
                near = bvh.find_nearest(c)
                if near[0] is None:
                    continue
                d = near[3]
                if best is not None and d <= best[0]:
                    continue
                hits = sum(1 for dv in dirs if bvh.ray_cast(c, dv, reach)[0] is not None)
                if hits >= need * n_rays:
                    best = (d, c)
    if best is None:
        return C0, A, 0.0
    c, a, r = _best_line(rig, side, best[1], A, fpts)
    return c, a, r


def _best_line(rig, side, c, A, fpts, max_shift=0.008, max_tilt=25):
    """Shift/tilt the bar line (starting at c along A) to get the most room through the fist:
    maximise the closest finger/palm skin to the line across the hand's width."""
    import numpy as np
    P = np.array([tuple(q) for q in fpts])
    k2 = np.array(tuple(joint(rig, f"finger2-1.{side}")))
    k5 = np.array(tuple(joint(rig, f"finger5-1.{side}")))
    c0 = np.array(tuple(c))
    a0 = np.array(tuple(A))
    e1 = np.array(tuple(A.orthogonal().normalized()))
    e2 = np.cross(a0, e1)

    def line(x):
        a = a0 + math.tan(math.radians(x[2])) * e1 + math.tan(math.radians(x[3])) * e2
        a /= np.linalg.norm(a)
        return c0 + x[0] * e1 + x[1] * e2, a

    def room(x):
        if math.hypot(x[0], x[1]) > max_shift or max(abs(x[2]), abs(x[3])) > max_tilt:
            return -1.0
        cc, a = line(x)
        rel = P - cc
        t = rel @ a
        lo, hi = sorted(((k2 - cc) @ a, (k5 - cc) @ a))
        m = (t > lo - 0.004) & (t < hi + 0.004)
        if not m.any():
            return -1.0
        d = rel[m] - np.outer(t[m], a)
        return float(np.sqrt((d ** 2).sum(1)).min())

    x = [0.0, 0.0, 0.0, 0.0]
    fx = room(x)
    steps = [0.002, 0.002, 6.0, 6.0]
    for _ in range(60):
        improved = False
        for i in range(4):
            for sgn in (1, -1):
                y = list(x)
                y[i] += sgn * steps[i]
                fy = room(y)
                if fy > fx:
                    x, fx, improved = y, fy, True
        if not improved:
            steps = [st / 2 for st in steps]
            if steps[0] < 0.0001:
                break
    cc, a = line(x)
    return Vector(cc), Vector(a), max(fx, 0.0)


def _grip_geom(rig, side):
    """World (centre, axis) of the fixed fist's opening; rigid with the wrist bone."""
    c_loc, a_loc = _GRIP_LOCAL[side]
    M = rig.matrix_world @ rig.pose.bones[f"wrist.{side}"].matrix
    return M @ c_loc, (M.to_3x3() @ a_loc).normalized()


_FIST_ANG = {}
SKIN_PRESS = 0.001   # finger pads may press this far into the bar (soft tissue)
_SEG_SKIN = {}


def _seg_skin(body, side):
    """Visible skin verts per hand segment: (finger, k) for fingers 2-5 and 'palm' (metacarpals)."""
    key = (body.name, side)
    if key not in _SEG_SKIN:
        names = {g.index: g.name for g in body.vertex_groups}
        bi = body.vertex_groups["body"].index
        out = {"palm": []}
        for v in body.data.vertices:
            if not any(g.group == bi and g.weight > 0.5 for g in v.groups):
                continue
            w = {names[g.group]: g.weight for g in v.groups}
            w = {n_: x for n_, x in w.items() if n_.endswith("." + side) and n_.startswith(("finger", "metacarpal", "wrist"))}
            if not w:
                continue
            n_, x = max(w.items(), key=lambda t: t[1])
            if x < 0.4:
                continue
            if n_.startswith(("metacarpal", "wrist")):   # palm and heel of the hand
                out["palm"].append(v.index)
            elif not n_.startswith("finger1-"):
                f, k = n_[6], n_[8]
                out.setdefault((int(f), int(k)), []).append(v.index)
        _SEG_SKIN[key] = out
    return _SEG_SKIN[key]
JOINT_CAP = (80, 105, 75)                            # natural max bend: knuckle, middle, tip
GRIP_MCP = 35   # knuckle bend of the middle finger (deg); the others follow the bar


def _palm_dir(rig, bone):
    """World direction the bone's tail moves when it curls (+X), i.e. toward the palm."""
    pb = rig.pose.bones[bone]
    t0 = joint(rig, bone, tail=True)
    old = pb.rotation_euler.x
    pb.rotation_euler.x = old + math.radians(2)
    update()
    t1 = joint(rig, bone, tail=True)
    pb.rotation_euler.x = old
    update()
    d = (joint(rig, bone, tail=True) - joint(rig, bone))
    v = t1 - t0
    return (v - d.normalized() * v.dot(d.normalized())).normalized()


def _fit_fist(rig, side, target_r=None, tilt=0.0, extra=0.0):
    """Close the hand around a bar the way a real hand does, from the bone lengths:
    the bar lies on the palm side of the middle finger's first segment; every finger bends at
    the knuckle until its first segment rests on the bar, then its other two joints bend just
    enough to wrap a circle of radius BAR_R + FINGER_R. Stores the bar (centre, axis) in
    wrist-bone space and the joint angles."""
    R = BAR_R + FINGER_R * HAND_SCALE
    _reset_hand(rig, side)
    b3 = rig.pose.bones[f"finger3-1.{side}"]
    b3.rotation_euler = (math.radians(GRIP_MCP), 0, 0)
    update()
    H, T = joint(rig, f"finger3-1.{side}"), joint(rig, f"finger3-1.{side}", tail=True)
    n = _palm_dir(rig, f"finger3-1.{side}")
    c = (H + T) / 2 + n * R
    a = ((rig.matrix_world @ b3.matrix).to_3x3() @ Vector((1, 0, 0))).normalized()
    if tilt:
        # bar diagonal across the palm (rotate the axis about the palm normal)
        from mathutils import Quaternion
        pn = (n - a * n.dot(a)).normalized()
        # pivot at the little finger: it keeps its natural wrap, the index end slides toward the fingertips
        k5 = (joint(rig, f"finger5-1.{side}") + joint(rig, f"finger5-1.{side}", tail=True)) / 2
        c = c + a * (k5 - c).dot(a)
        a = (Quaternion(pn, math.radians(tilt)) @ a).normalized()
    body = _grip_body(rig)
    seg = _seg_skin(body, side)
    # every finger's knuckle at the reference bend: the bar must clear the palm and all first segments
    for f in (2, 3, 4, 5):
        rig.pose.bones[f"finger{f}-1.{side}"].rotation_euler = (math.radians(GRIP_MCP), 0, 0)
    update()
    base_idx = seg["palm"] + sum((seg[(f, 1)] for f in (2, 3, 4, 5)), [])
    base_pts = _skin_points(body, base_idx)
    lo, hi = -0.02, 0.04            # slide the bar along the palm normal until it just clears
    for _ in range(24):
        mid = (lo + hi) / 2
        if _min_dist_to_bar(base_pts, c + n * mid, a) < BAR_R:
            lo = mid
        else:
            hi = mid
    c = c + n * (hi + extra)   # extra: room the posed (wrist-bent) heel of the hand needs
    angles = {}
    for f in (2, 3, 4, 5):
        bones = [rig.pose.bones[f"finger{f}-{k}.{side}"] for k in (1, 2, 3)]
        for b_ in bones:
            b_.rotation_euler = (0, 0, 0)
        update()
        got = []
        for k, (b_, cap) in enumerate(zip(bones, JOINT_CAP), start=1):
            idx = sum((seg[(f, j)] for j in range(k, 4)), [])

            def clear(ang):
                b_.rotation_euler = (math.radians(ang), 0, 0)
                update()
                return _min_dist_to_bar(_skin_points(body, idx), c, a) >= BAR_R - SKIN_PRESS

            # wrap joint by joint (knuckle -> tip): bend until this finger's real skin meets the bar
            best = 0
            for ang in range(8, cap + 1, 8):
                if not clear(ang):
                    break
                best = ang
            for ang in range(best + 2, min(best + 8, cap + 1), 2):
                if not clear(ang):
                    break
                best = ang
            b_.rotation_euler = (math.radians(best), 0, 0)
            update()
            got.append(best)
        angles[f] = tuple(got)
    _FIST_ANG[side] = angles
    _apply_fist(rig, side)
    Mi = (rig.matrix_world @ rig.pose.bones[f"wrist.{side}"].matrix).inverted()
    _GRIP_LOCAL[side] = (Mi @ c, (Mi.to_3x3() @ a).normalized())
    return angles, R


def _apply_fist(rig, side):
    for f, angs in _FIST_ANG[side].items():
        for k, x in zip((1, 2, 3), angs):
            rig.pose.bones[f"finger{f}-{k}.{side}"].rotation_euler = (math.radians(x), 0, 0)
    update()


def _align_hand(rig, side, A_d, p_d):
    """Rotate the wrist so the fist axis points along A_d and the palm normal toward p_d."""
    _, A = _grip_geom(rig, side)
    _, _, p = _hand_frame(rig, side)
    p = (p - A * p.dot(A)).normalized()
    p_d = (p_d - A_d * p_d.dot(A_d)).normalized()
    cur = Matrix((A, p, A.cross(p))).transposed()
    want = Matrix((A_d, p_d, A_d.cross(p_d))).transposed()
    axis, ang = (want @ cur.transposed()).to_quaternion().to_axis_angle()
    if ang > 1e-4:
        rotate(rig, f"wrist.{side}", axis, math.degrees(ang))


def _place_on_bar(rig, side, ik_target, b, a, A_d, p_d, iters):
    for _ in range(iters):
        _align_hand(rig, side, A_d, p_d)
        C, _ = _grip_geom(rig, side)
        ik_target.location += _bar_closest(C, b, a) - C
        update()
    _align_hand(rig, side, A_d, p_d)
    C, _ = _grip_geom(rig, side)
    return (C - _bar_closest(C, b, a)).length


def _thumb_close(rig, side, b, a):
    """Thumb wraps the far side of the bar and lands on the index finger's middle segment."""
    C = _bar_closest(joint(rig, f"finger3-2.{side}"), b, a)
    m = (joint(rig, f"finger2-2.{side}") + joint(rig, f"finger2-3.{side}")) / 2
    out = m - _bar_closest(m, b, a)
    T = m + out.normalized() * 0.016       # resting on top of the index finger
    best = None
    cands = []
    t1, t2, t3 = (rig.pose.bones[f"finger1-{k}.{side}"] for k in (1, 2, 3))
    rng = range(-90, 91, 15)
    for x in rng:
        for z in rng:
            for c in (-75, -50, -25, 0, 25, 50, 75):
                t1.rotation_euler = (math.radians(x), 0, math.radians(z))
                t2.rotation_euler = t3.rotation_euler = (math.radians(c), 0, 0)
                update()
                pts = _chain_points(rig, side, 1, 1)
                if _min_dist_to_bar(pts, b, a) < BAR_R + 0.006:   # cheap bone pre-filter; skin decides below
                    continue
                tip = joint(rig, f"finger1-3.{side}", tail=True)
                cands.append(((tip - T).length, x, z, c))
    body = _grip_body(rig)
    _, thumb_idx = _skin_indices(body, side)
    thumb_idx = thumb_idx + _seg_skin(body, side)["palm"]   # the thumb's fold also moves the thenar pad
    fallback = None
    for d, x, z, c in sorted(cands):   # closest first; keep the first whose skin stays out of the bar
        t1.rotation_euler = (math.radians(x), 0, math.radians(z))
        t2.rotation_euler = t3.rotation_euler = (math.radians(c), 0, 0)
        update()
        cl = _min_dist_to_bar(_skin_points(body, thumb_idx), b, a) - BAR_R
        if cl >= -SKIN_PRESS:
            best = (d, x, z, c)
            break
        if fallback is None or cl > fallback[0]:
            fallback = (cl, (d, x, z, c))
    if best is None and fallback is not None:
        best = fallback[1]
    if best is None:
        t1.rotation_euler = t2.rotation_euler = t3.rotation_euler = (0, 0, 0)
        update()
        return None
    d, x, z, c = best
    t1.rotation_euler = (math.radians(x), 0, math.radians(z))
    t2.rotation_euler = t3.rotation_euler = (math.radians(c), 0, 0)
    update()
    return round(d, 4)


GRIPS = {}   # side -> bar used by the last grip, for audits


GRIP_CACHE_PATH = ROOT / "build" / "grip_cache.json"


def _grip_key(rig, side, ik_target, args):
    """Everything a grip depends on: the grip code and constants, the pose before the grip (all bones,
    IK targets/poles), the call arguments, and the posed skin of the arm and hand (body shape)."""
    import hashlib
    import inspect
    h = hashlib.sha1()
    for fn in (_grip_bar_solve, _fit_fist, _apply_fist, _align_hand, _place_on_bar, _thumb_close, _seg_skin,
               _skin_indices, _skin_points, _grip_geom, _palm_dir, _reset_hand, wrist_angles, _min_dist_to_bar,
               _chain_points, _bar_closest, _hand_frame, _frame_matrix, joint, rotate):
        h.update(inspect.getsource(fn).encode())
    h.update(repr((BAR_R, FINGER_R, HAND_SCALE, GRIP_MCP, SKIN_PRESS, JOINT_CAP, CONTACT)).encode())
    h.update(repr(args).encode())
    for pb in sorted(rig.pose.bones, key=lambda b_: b_.name):
        h.update(repr((pb.name, pb.rotation_mode, [round(x, 6) for x in pb.location],
                       [round(x, 6) for x in pb.rotation_euler], [round(x, 6) for x in pb.rotation_quaternion],
                       [round(x, 6) for x in pb.scale])).encode())
    for o in sorted(bpy.data.objects, key=lambda o_: o_.name):
        if o.name.startswith(("IK_", "Pole_")):
            h.update(repr((o.name, [round(x, 6) for x in o.location])).encode())
    body = _grip_body(rig)
    seg = _seg_skin(body, side)
    idx = sorted(set(sum(seg.values(), [])) | set(_skin_indices(body, side)[1]))
    for q in _skin_points(body, idx):
        h.update(repr([round(c, 4) for c in q]).encode())
    return f"{side}:{h.hexdigest()}"



def _lock_file(f):
    """Exclusive lock until f is closed (fcntl on Linux/macOS, msvcrt on Windows)."""
    try:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX)
    except ImportError:
        import msvcrt
        import time
        f.seek(0)
        while True:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                time.sleep(0.05)

def grip_bar(rig, side, ik_target, bar_point, bar_axis=(1, 0, 0), palm_dir=(0, 1, 0), finger_dir=(0, 0, -1),
             turn_range=60, **kw):
    """Cached _grip_bar_solve: an agreed grip is restored instead of searched again. The key covers the
    pose, the body and the grip code, so any real change recomputes. GRIP_CACHE=0 forces a fresh search."""
    import json
    use = os.environ.get("GRIP_CACHE", "1") != "0"
    args = (tuple(round(x, 6) for x in bar_point), tuple(bar_axis), tuple(palm_dir), tuple(finger_dir), turn_range)
    key = _grip_key(rig, side, ik_target, args) if use else None
    cache = json.loads(GRIP_CACHE_PATH.read_text()) if use and GRIP_CACHE_PATH.exists() else {}
    hit = cache.get(key) if key else None
    if hit:
        for name, (mode, loc, eul, quat, scl) in hit["bones"].items():
            pb = rig.pose.bones[name]
            pb.rotation_mode = mode
            pb.location, pb.rotation_euler, pb.rotation_quaternion, pb.scale = loc, eul, quat, scl
        ik_target.location = hit["ik_target"]
        update()
        _FIST_ANG[side] = {int(f): tuple(v) for f, v in hit["fist_ang"].items()}
        _GRIP_LOCAL[side] = (Vector(hit["grip_local"][0]), Vector(hit["grip_local"][1]))
        GRIPS[side] = dict(bar_point=Vector(hit["bar_point"]), bar_axis=Vector(hit["bar_axis"]))
        return dict(hit["info"], cached=True)
    # The face smooth (120 iterations) re-runs on every depsgraph update and the solve makes thousands of
    # them; it cannot affect the hand or arm skin, so switch it off for the solve.
    body_ = _grip_body(rig)
    slow = [m for m in body_.modifiers if m.type in ("SMOOTH", "LAPLACIANSMOOTH", "CORRECTIVE_SMOOTH")
            and m.show_viewport]
    for m in slow:
        m.show_viewport = False
    try:
        info = _grip_bar_solve(rig, side, ik_target, bar_point, bar_axis, palm_dir, finger_dir, turn_range, **kw)
    finally:
        for m in slow:
            m.show_viewport = True
        update()
    if key:
        cache[key] = dict(
            bones={pb.name: [pb.rotation_mode, list(pb.location), list(pb.rotation_euler),
                             list(pb.rotation_quaternion), list(pb.scale)] for pb in rig.pose.bones},
            ik_target=list(ik_target.location),
            fist_ang={str(f): list(v) for f, v in _FIST_ANG[side].items()},
            grip_local=[list(_GRIP_LOCAL[side][0]), list(_GRIP_LOCAL[side][1])],
            bar_point=list(GRIPS[side]["bar_point"]), bar_axis=list(GRIPS[side]["bar_axis"]),
            info=info)
        # several renders may run at once: merge with what is on disk now, under a lock
        with open(GRIP_CACHE_PATH.with_suffix(".lock"), "a+") as lk:
            _lock_file(lk)
            disk = json.loads(GRIP_CACHE_PATH.read_text()) if GRIP_CACHE_PATH.exists() else {}
            disk[key] = cache[key]
            tmp = GRIP_CACHE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(disk))
            tmp.replace(GRIP_CACHE_PATH)
    return info


def _grip_bar_solve(rig, side, ik_target, bar_point, bar_axis=(1, 0, 0), palm_dir=(0, 1, 0), finger_dir=(0, 0, -1),
                    turn_range=60, **_):
    """Closed tube grip. palm_dir/finger_dir give the rough hand orientation (which way the palm
    faces, where the fingers go); the exact turn around the bar is chosen to keep the wrist straight."""
    a = Vector(bar_axis).normalized()
    b = Vector(bar_point)
    _reset_hand(rig, side)
    angles, opening = _fit_fist(rig, side)
    # which way the index->pinky axis runs along the bar, from the requested orientation
    p0 = Vector(palm_dir).normalized()
    f0 = Vector(finger_dir)
    f0 = (f0 - p0 * f0.dot(p0)).normalized()
    _, f_c, p_c = _hand_frame(rig, side)
    _, A_c = _grip_geom(rig, side)
    k_sign = 1 if A_c.dot(f_c.cross(p_c)) > 0 else -1
    A_d = a * (1 if a.dot(f0.cross(p0)) > 0 else -1) * k_sign
    p_base = (p0 - a * p0.dot(a)).normalized()
    from mathutils import Quaternion
    rest = ik_target.location.copy()
    best = None
    for turn in range(-turn_range, turn_range + 1, 10):
        p_d = Quaternion(a, math.radians(turn)) @ p_base
        ik_target.location = rest.copy()
        _reset_hand(rig, side)
        _apply_fist(rig, side)
        err = _place_on_bar(rig, side, ik_target, b, a, A_d, p_d, 5)
        dev, flex = wrist_angles(rig, side)
        score = (dev / 25) ** 2 + (flex / 45) ** 2 + (turn / 90) ** 2 + err * 100
        if best is None or score < best[0]:
            best = (score, turn)
    turn = best[1]
    p_d = Quaternion(a, math.radians(turn)) @ p_base

    body = _grip_body(rig)
    palm_idx = _seg_skin(body, side)["palm"]

    def place(tilt, fix=False):
        extra = 0.0
        for _ in range(4 if fix else 1):
            _fit_fist(rig, side, tilt=tilt, extra=extra)
            ik_target.location = rest.copy()
            _reset_hand(rig, side)
            _apply_fist(rig, side)
            e = _place_on_bar(rig, side, ik_target, b, a, A_d, p_d, 8)
            # the heel of the hand is partly skinned to the forearm, so the wrist bend moves it:
            # check it where the hand really ends up, and give the bar more room if needed
            cl = _min_dist_to_bar(_skin_points(body, palm_idx), b, a) - BAR_R
            if cl >= -SKIN_PRESS:
                break
            extra += -cl + 0.0005
        return e, wrist_angles(rig, side)

    seg = _seg_skin(body, side)

    def miss_mm():
        # how far fingers 2-5 stay off the bar in total (each should touch it)
        tot = 0.0
        for f in (2, 3, 4, 5):
            idx = seg[(f, 1)] + seg[(f, 2)] + seg[(f, 3)]
            tot += max(0.0, _min_dist_to_bar(_skin_points(body, idx), b, a) - BAR_R - 0.003)
        return tot * 1000

    err, (dev, flex) = place(0.0, fix=True)
    tilt = 0.0
    if abs(dev) > 12:
        # a real grip lets the bar cross the palm diagonally instead of bending the wrist sideways,
        # but only as far as the heel of the hand leaves every finger on the bar
        trials = [((dev / 25) ** 2 + (miss_mm() / 5) ** 2, 0.0)]
        for cand in (10, -10, 20, -20, 30, -30):
            _, (d2, _) = place(cand, fix=True)
            trials.append(((d2 / 25) ** 2 + (miss_mm() / 5) ** 2, cand))
        tilt = min(trials)[1]
        err, _ = place(tilt, fix=True)
    angles = _FIST_ANG[side]
    thumb = _thumb_close(rig, side, b, a)
    GRIPS[side] = dict(bar_point=b.copy(), bar_axis=a.copy())
    body = _grip_body(rig)
    clear = _min_dist_to_bar(_skin_points(body, _skin_indices(body, side)[0]), b, a) - BAR_R
    return dict(seat_err=round(err, 4), tilt=tilt, fist={f: tuple(round(x) for x in v) for f, v in angles.items()},
                skin_clear_mm=round(clear * 1000, 1), turn=turn, wrist=wrist_angles(rig, side), thumb_err=thumb)


# ------------------------------------------------------- drawn groove curves -----
# Curves drawn on the body (rest pose, world coords) become thin "Grooves" strips that cross the
# skin along the curve. Line Art's intersection lines between strip and skin are smooth and get
# proper occlusion; groove_reclass() moves them from the outline passes to the Detail style.
CURVES_PATH = pathlib.Path(os.environ.get("GROOVE_CURVES", pathlib.Path(__file__).parent / "groove_curves.json"))
GROOVE_ABOVE, GROOVE_BELOW, GROOVE_STEP = 0.002, 0.003, 0.004  # m


def load_curves():
    import json
    if not CURVES_PATH.exists():
        return {"mirror": True, "curves": []}
    return json.loads(CURVES_PATH.read_text())


def _resample(pts, step):
    out = [pts[0]]
    carry = 0.0
    for a, b in zip(pts, pts[1:]):
        seg = (b - a).length
        t = step - carry
        while t <= seg:
            out.append(a.lerp(b, t / seg))
            t += step
        carry = seg - (t - step)
    if (out[-1] - pts[-1]).length > step * 0.3:
        out.append(pts[-1])
    return out


# Instead of a shorts mesh: a waistband line just below the navel at hip height and a hem line
# around each thigh above the knee, drawn on the skin like the groove curves (rest-pose heights, m).
GARMENT = dict(waist_z=1.08, hem_z=0.70, step_deg=6)


REST_Z = {}   # base-mesh vertex -> rest-pose height (filled by add_groove_strips)
GARMENT_VERTS = []   # vertices of the Grooves strip that belong to the garment rings


def split_gear(layers, body, near=0.015, min_run=4):
    """Move the equipment's outline strokes from Contour to the lighter Gear layer: each stroke point is
    classified by its distance to the posed body skin (KD-tree over the evaluated mesh); a stroke that runs
    from body onto equipment is cut where it leaves the body. Runs shorter than `min_run` points keep the
    class of what surrounds them (no flicker along contact lines)."""
    from mathutils.kdtree import KDTree
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    mw = body.matrix_world
    kd = KDTree(len(me.vertices))
    for v in me.vertices:
        kd.insert(mw @ v.co, v.index)
    kd.balance()
    ev.to_mesh_clear()
    out = {k: list(v) for k, v in layers.items()}
    body_ss, gear_ss = [], []
    for st in layers.get("Contour", []):
        def on_body(w):
            try:
                return kd.find(w)[2] < near
            except (TypeError, ValueError):       # 2D-only point (added by the hand passes): leave it on the body
                return True
        flags = [on_body(pt[1]) if isinstance(pt, (tuple, list)) and len(pt) > 1 else True for pt in st]
        # smooth: short runs take the neighbours' class
        runs, i = [], 0
        while i < len(flags):
            j = i
            while j < len(flags) and flags[j] == flags[i]:
                j += 1
            runs.append([flags[i], i, j])
            i = j
        for k_, r in enumerate(runs):
            if r[2] - r[1] < min_run and 0 < k_ < len(runs) - 1:
                r[0] = runs[k_ - 1][0]
        for on_body, a, b in runs:
            seg = st[max(0, a - 1):b]
            if len(seg) > 1:
                (body_ss if on_body else gear_ss).append(seg)
    out["Contour"] = body_ss
    out["Gear"] = out.get("Gear", []) + gear_ss
    return out


def clear_under_garment(raw, body, layers=("Detail",), margin=0.0, keep_m=0.008, mask=None):
    """Skin covered by the (implied) shorts is plain fabric: drop detail lines between the
    waistband and the thigh hems. The garment lines themselves sit on the boundary and stay.
    mask: garment_mask(body) result, to reuse across several cameras of the same pose."""
    if not GARMENT or not REST_Z:
        return raw
    kd, gk, covered = mask or garment_mask(body, margin)
    out = dict(raw)
    for name in layers:
        kept = []
        for st in raw.get(name, []):
            cur = []
            for pt in st:
                _, vi, d = kd.find(pt[1])
                on_garment = gk is not None and gk.find(pt[1])[2] < keep_m
                if vi in covered and d < 0.03 and not on_garment:
                    if len(cur) > 1:
                        kept.append(cur)
                    cur = []
                else:
                    cur.append(pt)
            if len(cur) > 1:
                kept.append(cur)
        out[name] = kept
    return out


def garment_mask(body, margin=0.0):
    """(posed skin KD-tree, posed garment-line KD-tree or None, covered vertex ids); view-independent."""
    from mathutils.kdtree import KDTree
    names = {g.index: g.name for g in body.vertex_groups}
    toggled = [m for m in body.modifiers if m.type in {"MASK", "SUBSURF"} and m.show_viewport]
    for m in toggled:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    ids = list(REST_Z)
    kd = KDTree(len(ids))
    for i in ids:
        kd.insert(body.matrix_world @ me.vertices[i].co, i)
    kd.balance()
    ev.to_mesh_clear()
    for m in toggled:
        m.show_viewport = True
    update()
    # the garment lines themselves: posed garment-strip vertices
    gk = None
    gro = bpy.data.objects.get("Grooves")
    if gro and GARMENT_VERTS:
        gev = gro.evaluated_get(bpy.context.evaluated_depsgraph_get())
        gme = gev.to_mesh()
        gk = KDTree(len(GARMENT_VERTS))
        for j, vi in enumerate(GARMENT_VERTS):
            gk.insert(gro.matrix_world @ gme.vertices[vi].co, j)
        gk.balance()
        gev.to_mesh_clear()
    lo, hi = GARMENT["hem_z"] + margin, GARMENT["waist_z"] - margin
    covered = set()
    for i in ids:
        if lo < REST_Z[i] < hi:
            gs = [names.get(g.group, "") for g in body.data.vertices[i].groups if g.weight > 0.05]
            if not any(n.startswith(("upperarm", "lowerarm", "wrist", "finger", "metacarpal")) for n in gs):
                covered.add(i)
    return kd, gk, covered


def garment_rings(bvh, rig):
    """Closed rings around the torso (waist) and each thigh (hem), traced on the rest-pose skin
    by casting rays outward from inside the body."""
    if not GARMENT:
        return []

    def ring(center, z):
        pts = []
        for k in range(0, 360, GARMENT["step_deg"]):
            d = Vector((math.cos(math.radians(k)), math.sin(math.radians(k)), 0))
            hit = bvh.ray_cast(Vector((center.x, center.y, z)), d, 0.5)
            if hit[0] is not None:
                pts.append(hit[0])
        return pts + pts[:1] if len(pts) > 20 else []

    out = [ring(joint(rig, "pelvis.L"), GARMENT["waist_z"])]
    for sd in "LR":
        A, B = joint(rig, f"upperleg02.{sd}"), joint(rig, f"lowerleg01.{sd}")
        t = (A.z - GARMENT["hem_z"]) / (A.z - B.z)
        out.append(ring(A.lerp(B, t), GARMENT["hem_z"]))
    return [r for r in out if r]


def add_groove_strips(body, rig, curves=None, mirror=None, name="Grooves"):
    """Build the strip mesh for the given curves (lists of xyz, rest pose) and rig it.
    Call while the rig is in rest pose. Returns the object (or None if no curves)."""
    from mathutils.bvhtree import BVHTree
    old = bpy.data.objects.get(name)
    if old:
        bpy.data.objects.remove(old, do_unlink=True)
    if curves is None:
        data = load_curves()
        curves, mirror = data.get("curves", []), data.get("mirror", True) if mirror is None else mirror
    curves = [[Vector(p) for p in c] for c in curves if len(c) >= 2]
    if mirror:
        extra = []
        for c in curves:
            if abs(sum(p.x for p in c) / len(c)) > 0.02:  # skip curves drawn on the centre line
                extra.append([Vector((-p.x, p.y, p.z)) for p in c])
        curves += extra
    update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    em = ev.to_mesh()
    mw = body.matrix_world
    bvh = BVHTree.FromPolygons([mw @ v.co for v in em.vertices], [tuple(p.vertices) for p in em.polygons])
    n_user = len(curves)
    curves += garment_rings(bvh, rig)
    if not curves:
        ev.to_mesh_clear()
        _refresh_lineart()
        return None
    groups = {g.index: g.name for g in body.vertex_groups}
    # weights: from the base mesh (evaluated without Mask/Subd so indices match body.data)
    from mathutils import kdtree
    toggled = [m for m in body.modifiers if m.type in {"MASK", "SUBSURF"} and m.show_viewport]
    for m in toggled:
        m.show_viewport = False
    dg2 = bpy.context.evaluated_depsgraph_get()
    ev2 = body.evaluated_get(dg2)
    bm_ = ev2.to_mesh()
    bgi = body.vertex_groups["body"].index if "body" in body.vertex_groups else None
    base_ids = [v.index for v in body.data.vertices
                if bgi is None or any(g.group == bgi and g.weight > 0.5 for g in v.groups)]
    wkd = kdtree.KDTree(len(base_ids))
    for i in base_ids:
        wkd.insert(mw @ bm_.vertices[i].co, i)
        REST_Z[i] = (mw @ bm_.vertices[i].co).z
    wkd.balance()
    ev2.to_mesh_clear()
    for m in toggled:
        m.show_viewport = True
    update()
    skip_groups = {n for n in ("body", "face_smooth", "Left", "Right", "Mid")}
    verts, faces, weights = [], [], []

    def snap(p):
        loc, nrm, fi, _ = bvh.find_nearest(p)
        return loc, nrm, fi

    GARMENT_VERTS.clear()
    for ci, c in enumerate(curves):
        pts = _resample([snap(p)[0] for p in c], GROOVE_STEP)
        for _ in range(3):  # smooth, then put back on the skin
            pts = [pts[0]] + [(pts[i - 1] + pts[i] * 2 + pts[i + 1]) / 4 for i in range(1, len(pts) - 1)] + [pts[-1]]
            pts = [snap(p)[0] for p in pts]
        base = len(verts)
        if ci >= n_user:
            GARMENT_VERTS.extend(range(base, base + 2 * len(pts)))
        for i, p in enumerate(pts):
            loc, nrm, fi = snap(p)
            verts += [loc + nrm * GROOVE_ABOVE, loc - nrm * GROOVE_BELOW]
            w = {}
            near = wkd.find_n(loc, 4)
            tot = sum(1 / max(d, 1e-6) for _, _, d in near)
            for _, vi, d in near:
                for g in body.data.vertices[vi].groups:
                    if groups.get(g.group) not in skip_groups:
                        w[g.group] = w.get(g.group, 0.0) + g.weight * (1 / max(d, 1e-6)) / tot
            weights += [w, w]
            if i:
                a = base + 2 * (i - 1)
                faces.append((a, a + 2, a + 3, a + 1))
    ev.to_mesh_clear()
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.matrix_world = Matrix.Identity(4)
    vgs = {}
    for vi, w in enumerate(weights):
        for gi, val in w.items():
            if val < 1e-4:
                continue
            if gi not in vgs:
                vgs[gi] = o.vertex_groups.new(name=groups[gi])
            vgs[gi].add([vi], val, "REPLACE")
    arm = o.modifiers.new("Armature", "ARMATURE")
    arm.object = rig
    o.lineart.usage = "INTERSECTION_ONLY"
    o.hide_render = True
    o.display_type = "WIRE"
    o["groove_centerline"] = True
    _refresh_lineart()
    return o


def _refresh_lineart():
    """Line Art does not notice objects being replaced; tag every Line Art GP to recompute."""
    for ob in bpy.data.objects:
        if ob.type == "GREASEPENCIL" and any(m.type == "LINEART" for m in ob.modifiers):
            ob.update_tag()
            ob.data.update_tag()


def groove_points(obj):
    """Posed centre-line points of the strips (world), for reclassifying strokes."""
    if obj is None:
        return []
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    m = ev.to_mesh()
    pts = [(obj.matrix_world @ m.vertices[i].co + obj.matrix_world @ m.vertices[i + 1].co) / 2
           for i in range(0, len(m.vertices) - 1, 2)]
    ev.to_mesh_clear()
    return pts


def groove_reclass(raw, obj, r=0.006):
    """Move stroke pieces lying on a groove strip from the outline passes to 'Detail'."""
    from mathutils import kdtree
    pts = groove_points(obj)
    if not pts:
        return raw
    kd = kdtree.KDTree(len(pts))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    # Line Art may pull strokes toward the camera by stroke_depth_offset (seen headless, not in the GUI)
    cam = bpy.context.scene.camera
    gpo = next((o for o in bpy.data.objects if o.type == "GREASEPENCIL"
                and any(m.type == "LINEART" for m in o.modifiers)), None)
    off = next((m.stroke_depth_offset for m in gpo.modifiers if m.type == "LINEART"), 0.0) if gpo else 0.0
    eye = cam.matrix_world.translation if cam else None

    def true_pos(w):
        return w + (w - eye).normalized() * off if eye is not None else w

    out = {k: list(v) for k, v in raw.items()}
    out.setdefault("Detail", [])
    for name in ("Contour", "HandOutline", "HandDetail"):
        keep = []
        for st in raw.get(name, []):
            # the pull toward the camera is applied in some evaluations and not others: accept either
            on = [min(kd.find(w)[2], kd.find(true_pos(w))[2]) < r for _, w in st]
            cur, cur_on = [], None
            # Contour's copy moves to Detail; the hand passes see the same lines, so theirs are dropped
            dest = out["Detail"] if name == "Contour" else []
            for pt, flag in zip(st, on):
                if cur_on is None or flag == cur_on:
                    cur.append(pt)
                else:
                    (dest if cur_on else keep).append(cur + [pt])
                    cur = [pt]
                cur_on = flag
            if len(cur) > 1:
                (dest if cur_on else keep).append(cur)
        out[name] = keep
    return out
