"""Equipment built from a few solid parts: tubes, rounded pads, boxes, discs.
Line Art outlines solids for free; the rules that keep them clean live here:
  - hard edges between faces > SHARP_DEG are 'sharp' (drawn), everything else smooth (not drawn)
  - things a hand squeezes don't draw intersection lines (the fingers dip in a little)
World: Z up, metres, athlete faces -Y, his left = +X.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import kit

SHARP_DEG = 50
GRIPPED = "NO_INTERSECTION"


def _obj(name, bm, smooth=True, sharp=SHARP_DEG, usage=None, parent=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    kit.mark_sharp(o, sharp)
    if usage:
        o.lineart.usage = usage
    if parent:
        o.parent = parent
    return o


def _place(bm, m):
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts)


def _frame(axis):
    """Rotation taking local +Z to `axis`."""
    z = Vector(axis).normalized()
    return z.to_track_quat("Z", "Y").to_matrix().to_4x4()


def tube(a, b, r=0.025, name="tube", verts=32, usage=None, caps=True):
    """Round tube from point a to point b."""
    a, b = Vector(a), Vector(b)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=caps, cap_tris=False, segments=verts, radius1=r, radius2=r, depth=(b - a).length)
    _place(bm, Matrix.Translation((a + b) / 2) @ _frame(b - a))
    return _obj(name, bm, usage=usage)


def square_tube(a, b, w=0.06, h=None, name="frame", up=(0, 0, 1)):
    """Rectangular steel section from a to b (gym frames are mostly square tube)."""
    a, b = Vector(a), Vector(b)
    h = h or w
    d = (b - a)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(w, h, d.length), verts=bm.verts)
    z = d.normalized()
    x = Vector(up).cross(z)
    if x.length < 1e-6:
        x = Vector((1, 0, 0)).cross(z)
    x.normalize()
    y = z.cross(x)
    R = Matrix((x, y, z)).transposed().to_4x4()
    _place(bm, Matrix.Translation((a + b) / 2) @ R)
    return _obj(name, bm, smooth=False)


def box(center, size, rot=(0, 0, 0), name="box", bevel=0.0, segments=3):
    """Box with optional rounded edges (bevel radius in m). rot: Euler degrees."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:] + bm.verts[:], offset=bevel, segments=segments, profile=0.5, affect="EDGES")
    R = Matrix.LocRotScale(Vector(center), _euler(rot).to_quaternion(), None)
    _place(bm, R)
    return _obj(name, bm, smooth=bevel > 0)


def _euler(rot):
    from mathutils import Euler
    return Euler([math.radians(v) for v in rot], "XYZ")


def pad(center, length, width=0.28, thick=0.07, rot=(0, 0, 0), name="pad"):
    """Upholstered pad: a soft rounded slab (length along local Y, thickness along local Z) on a thin board."""
    return box(center, (width, length, thick), rot=rot, name=name, bevel=min(0.03, thick * 0.45), segments=4)


def disc(center, r, depth, axis=(1, 0, 0), name="disc", verts=64, usage=None):
    c = Vector(center)
    a = Vector(axis).normalized() * depth / 2
    return tube(c - a, c + a, r=r, name=name, verts=verts, usage=usage)


def group(name, objs, loc=(0, 0, 0)):
    root = kit.empty(name, loc)
    kit.update()   # the empty's matrix_world must be current before parenting, or every part shifts by `loc`
    for o in objs:
        mw = o.matrix_world.copy()
        o.parent = root
        o.matrix_parent_inverse = root.matrix_world.inverted()
        o.matrix_world = mw
    kit.update()
    return root


# ---------------------------------------------------------------- free weights -----
DB_HANDLE_R = 0.016


def dumbbell(center, axis=(1, 0, 0), head_r=0.065, head_len=0.09, handle_len=0.13, name="Dumbbell"):
    """Round-head dumbbell, handle centred at `center` along `axis`. Grip it with
    kit.grip_bar(..., bar_point=center, bar_axis=axis, ...)."""
    c, ax = Vector(center), Vector(axis).normalized()
    parts = [tube(c - ax * (handle_len / 2 + 0.01), c + ax * (handle_len / 2 + 0.01), r=DB_HANDLE_R, name="db_handle",
                  usage=GRIPPED)]
    for s in (-1, 1):
        hc = c + ax * s * (handle_len / 2 + head_len / 2)
        parts.append(disc(hc, head_r, head_len, ax, name="db_head", usage=GRIPPED))
    return group(name, parts, c)


def kettlebell(handle_center, up=(0, 0, 1), name="Kettlebell", bell_r=0.105):
    """Kettlebell hanging below its handle bar (handle along X). Grip the handle like a bar."""
    c, u = Vector(handle_center), Vector(up).normalized()
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=bell_r)
    _place(bm, Matrix.Translation(c - u * (bell_r + 0.07)))
    parts = [_obj("kb_bell", bm)]
    parts.append(tube(c + Vector((-0.07, 0, 0)), c + Vector((0.07, 0, 0)), r=0.017, name="kb_handle", usage=GRIPPED))
    for s in (-1, 1):
        parts.append(tube(c + Vector((s * 0.07, 0, 0)), c - u * 0.09 + Vector((s * 0.06, 0, 0)), r=0.017, name="kb_horn",
                          usage=GRIPPED))
    return group(name, parts, c)


def straight_bar(center, length=0.5, axis=(1, 0, 0), r=0.014, name="Handle"):
    c, ax = Vector(center), Vector(axis).normalized() * length / 2
    return tube(c - ax, c + ax, r=r, name=name, usage=GRIPPED)


# ------------------------------------------------------------------- benches -----
BENCH_TOP = 0.44   # flat bench pad top height


def bench(center=(0, 0, 0), length=1.18, back_deg=0.0, seat_len=0.34, seat_deg=0.0, name="Bench"):
    """Bench along Y with its head end toward +Y. back_deg 0 = flat; > 0 = incline (back pad raised at the +Y end);
    < 0 = decline. `center` = floor point under the seat/back hinge. Returns (root, pads)."""
    c = Vector(center)
    top = BENCH_TOP
    thick = 0.07
    objs, pads = [], []
    if back_deg == 0 and seat_deg == 0:
        p = pad(c + Vector((0, 0, top - thick / 2)), length, thick=thick, name="bench_pad")
        pads.append(p)
        back_len = length
        hinge = c + Vector((0, -length / 2, top - thick))
    else:
        hinge = c + Vector((0, 0, top - thick))
        # seat toward -Y from the hinge, back pad toward +Y, tilted up by back_deg
        sa = math.radians(seat_deg)
        sd = Vector((0, -math.cos(sa), math.sin(sa)))
        seat_c = hinge + sd * (seat_len / 2) + Vector((0, 0, thick / 2))
        pads.append(pad(seat_c, seat_len, thick=thick, rot=(seat_deg, 0, 0), name="bench_seat"))
        ba = math.radians(back_deg)
        bd = Vector((0, math.cos(ba), math.sin(ba)))
        back_len = length - seat_len - 0.04
        nb = Vector((0, -math.sin(ba), math.cos(ba)))
        back_c = hinge + bd * (0.04 + back_len / 2) + nb * (thick / 2)
        pads.append(pad(back_c, back_len, thick=thick, rot=(back_deg, 0, 0), name="bench_back"))
        # back support strut
        tip = hinge + bd * (0.04 + back_len * 0.7)
        objs.append(square_tube(tip - nb * 0.02, Vector((c.x, tip.y, 0.06)), w=0.05, name="bench_strut"))
    # frame: a spine under the pads and two T feet
    y0, y1 = c.y - length / 2 + 0.08, c.y + length / 2 - 0.08
    if back_deg == 0 and seat_deg == 0:
        objs.append(square_tube((c.x, y0, top - thick - 0.03), (c.x, y1, top - thick - 0.03), w=0.06, name="bench_spine"))
        for y in (y0 + 0.04, y1 - 0.04):
            objs.append(square_tube((c.x, y, 0.05), (c.x, y, top - thick - 0.03), w=0.06, name="bench_leg"))
            objs.append(square_tube((c.x - 0.22, y, 0.03), (c.x + 0.22, y, 0.03), w=0.06, name="bench_foot"))
    else:
        objs.append(square_tube((c.x, y0, 0.05), (c.x, y1, 0.05), w=0.07, name="bench_spine"))
        objs.append(square_tube((c.x, hinge.y, 0.05), (c.x, hinge.y, hinge.z - 0.02), w=0.06, name="bench_post"))
        for y in (y0, y1):
            objs.append(square_tube((c.x - 0.22, y, 0.03), (c.x + 0.22, y, 0.03), w=0.06, name="bench_foot"))
    root = group(name, objs + pads, c)
    return root, pads


# --------------------------------------------------------------- bar stations -----
def pullup_bar(center, width=1.2, posts=True, name="PullupBar"):
    """Bar along X at `center` (grip it with kit.grip_bar), with two posts down to the floor."""
    c = Vector(center)
    objs = [tube(c - Vector((width / 2, 0, 0)), c + Vector((width / 2, 0, 0)), r=0.016, name="pullup_bar", usage=GRIPPED)]
    if posts:
        for s in (-1, 1):
            x = c.x + s * (width / 2 + 0.03)
            objs.append(square_tube((x, c.y, 0.0), (x, c.y, c.z + 0.08), w=0.07, name="pullup_post"))
    return group(name, objs, c)


def dip_bars(center, gap=0.56, length=0.6, height=1.2, name="DipStation"):
    """Two parallel handles along Y, `gap` apart (centre to centre) at `height`, centred on `center` (x, y)."""
    c = Vector(center)
    objs = []
    for s in (-1, 1):
        x = c.x + s * gap / 2
        objs.append(tube((x, c.y - length / 2, height), (x, c.y + length / 2, height), r=0.022, name="dip_bar",
                         usage=GRIPPED))
        for y in (c.y - length / 2 + 0.05, c.y + length / 2 - 0.05):
            objs.append(square_tube((x, y, 0.0), (x, y, height - 0.03), w=0.06, name="dip_post"))
    return group(name, objs, c)


# ------------------------------------------------------------------- cables -----
def cable_column(base, pulley_z, face=(0, -1, 0), arm=0.22, name="CableColumn", lift=0.0, lifted=5):
    """Cable column: two uprights on a base plate, a weight stack between guide rods, a top beam with
    the pulley sticking out toward `face`. lift = how far (m) the top `lifted` plates are raised (a rep in
    progress). Returns (root, pulley_point): run the cable from there."""
    b = Vector(base)
    f = Vector(face).normalized()
    side = Vector((0, 0, 1)).cross(f).normalized()
    rz = math.degrees(math.atan2(f.x, -f.y))
    top = max(pulley_z + 0.12, 2.15)
    objs = [box(b + Vector((0, 0, 0.025)), (0.62, 0.5, 0.05), rot=(0, 0, rz), name="cable_base")]
    for s_ in (-1, 1):
        x = b + side * s_ * 0.24
        objs.append(square_tube(x + Vector((0, 0, 0.05)), x + Vector((0, 0, top)), w=0.07, name="cable_upright"))
        objs.append(tube(b + side * s_ * 0.09 + Vector((0, 0, 0.05)), b + side * s_ * 0.09 + Vector((0, 0, top - 0.05)),
                         r=0.009, name="cable_rod"))
    objs.append(square_tube(b - side * 0.28 + Vector((0, 0, top)), b + side * 0.28 + Vector((0, 0, top)), w=0.08,
                            name="cable_beam", up=tuple(f)))
    for k in range(12):   # plates (the top `lifted` ones raised by `lift`)
        dz = lift if k >= 12 - lifted else 0.0
        objs.append(box(b + Vector((0, 0, 0.08 + k * 0.042 + dz)), (0.26, 0.15, 0.036), rot=(0, 0, rz),
                        name="cable_plate", bevel=0.003, segments=1))
    objs.append(tube(b + Vector((0, 0, 0.6 + lift)), b + Vector((0, 0, top - 0.05)), r=0.006, name="cable_inner"))
    # pulley on a short arm out of the beam (or the upright, for low pulleys)
    p = b + f * arm + Vector((0, 0, pulley_z))
    objs.append(square_tube(b + Vector((0, 0, pulley_z)), p - f * 0.04, w=0.05, name="cable_arm"))
    objs.append(disc(p, 0.055, 0.035, axis=side, name="cable_pulley"))
    root = group(name, objs, b)
    return root, p - Vector((0, 0, 0.055))


def cable(a, b, name="cable"):
    return tube(a, b, r=0.003, name=name, verts=8)


def rope_handle(top, spread=0.12, length=0.3, down=(0, 0, -1), name="Rope"):
    """Tricep rope hanging from `top`: two strands with end knobs. Returns (root, [left_grip, right_grip])."""
    t, d = Vector(top), Vector(down).normalized()
    objs, grips = [], []
    for s in (-1, 1):
        end = t + d * length + Vector((s * spread / 2, 0, 0))
        objs.append(tube(t, end, r=0.014, name="rope_strand", usage=GRIPPED))
        objs.append(disc(end + d * 0.02, 0.025, 0.04, axis=d, name="rope_knob", usage=GRIPPED))
        grips.append(t.lerp(end, 0.7))
    return group(name, objs, t), grips
