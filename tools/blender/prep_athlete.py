"""Prepare the athlete for line-art: faceless head, muscle-groove edge marks (optional shorts mesh).

Input  build/athlete.blend (from build_human.py)
Output build/athlete_prepped.blend
Run: blender -b --python tools/blender/prep_athlete.py
Groove settings and manual overrides: tools/blender/edge_marks.json
"""
import json
import math
import pathlib

import bmesh
import bpy
from mathutils import Vector

ROOT = pathlib.Path(__file__).resolve().parents[2]
CFG = json.loads((pathlib.Path(__file__).parent / "edge_marks.json").read_text())

import os
VARIANT = os.environ.get("ATHLETE", "")
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "build" / f"athlete{VARIANT}.blend"))
body = bpy.data.objects["Athlete"]
me = body.data
vg = {g.name: g.index for g in body.vertex_groups}


def weight(v, names):
    return max((g.weight for g in v.groups if g.group in names), default=0.0)


def ids(*prefixes):
    return {i for n, i in vg.items() if n.startswith(prefixes)}


FACE = ids("jaw", "oris", "levator", "orbicularis", "oculi", "eye.", "special", "risorius", "tongue", "lips", "ears")
HEAD = ids("head", "neck03")
HANDS = ids("wrist", "finger", "metacarpal")
FEET = ids("foot", "toe")
TOES = ids("toe")
ARMS = ids("upperarm", "lowerarm", "shoulder01") | HANDS
SKIP_GROOVES = FACE | HEAD | HANDS | FEET | ids("genitals", "nipple", "scalp", "HelperGeometry", "JointCubes")
SHORTS_IN = ids("pelvis", "upperleg01", "genitals", "spine05", "root")

# ---- rest-pose coordinates with macro shape keys applied (no armature/mask) --
saved = [(m, m.show_viewport) for m in body.modifiers]
for m, _ in saved:
    m.show_viewport = False
dg = bpy.context.evaluated_depsgraph_get()
ev = body.evaluated_get(dg).to_mesh()
rest = [v.co.copy() for v in ev.vertices]
body.evaluated_get(dg).to_mesh_clear()
for m, s in saved:
    m.show_viewport = s
assert len(rest) == len(me.vertices)

# ---- faceless head: a strong smooth on facial groups, before the armature ----
face_vg = body.vertex_groups.new(name="face_smooth")
for v in me.vertices:
    w = weight(v, FACE)
    if w > 0.05:
        face_vg.add([v.index], min(1.0, w * 1.5), "REPLACE")
sm = body.modifiers.new("Faceless", "SMOOTH")
sm.vertex_group = "face_smooth"
sm.factor = 1.0
sm.iterations = 120
body.modifiers.move(list(body.modifiers).index(sm), 0)

# ---- toes: round them off without shrinking. A plain SMOOTH (as on the face) collapses thin toes into
# claw-like points, so use a volume-preserving Laplacian smooth. TOE_SMOOTH=0 leaves the toes as modelled.
TOE_IT = int(os.environ.get("TOE_SMOOTH", "0"))   # measured: moves nothing on this mesh; the claw fix is
                                                   # keeping the toes out of the face smooth above
if TOE_IT > 0:
    toe_vg = body.vertex_groups.new(name="toe_smooth")
    for v in me.vertices:
        w = weight(v, TOES)
        if w > 0.05:
            toe_vg.add([v.index], min(1.0, w), "REPLACE")
    ls = body.modifiers.new("ToeRound", "LAPLACIANSMOOTH")
    ls.vertex_group = "toe_smooth"
    ls.iterations = TOE_IT
    ls.lambda_factor = float(os.environ.get("TOE_LAMBDA", "1.0"))
    ls.lambda_border = 0.0
    ls.use_volume_preserve = True
    ls.use_normalized = True
    # Bake it into the mesh: a live Laplacian smooth re-solves on every depsgraph update, and posing/grip
    # solving triggers thousands of those (renders went from ~2 to >15 min). Evaluate it alone once, then
    # write the result into the base mesh and every shape key, and drop the modifier.
    saved = [(m, m.show_viewport) for m in body.modifiers]
    for m, _ in saved:
        m.show_viewport = m is ls
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = body.evaluated_get(dg).to_mesh()
    smooth = [v.co.copy() for v in ev.vertices]
    body.evaluated_get(dg).to_mesh_clear()
    for m, s in saved:
        m.show_viewport = s
    toe_idx = [v.index for v in me.vertices if weight(v, TOES) > 0.05]
    delta = {i: smooth[i] - rest[i] for i in toe_idx}
    keys = me.shape_keys.key_blocks if me.shape_keys else []
    for i, d in delta.items():
        me.vertices[i].co += d
        for kb in keys:
            kb.data[i].co += d
    body.modifiers.remove(ls)
    print("TOES baked", len(delta), "verts, max move", round(max(d.length for d in delta.values()) * 1000, 1), "mm")

# ---- muscle grooves: concave edges in the rest shape -> freestyle edge marks --
REGIONS = {
    "torso": ids("spine", "breast", "clavicle", "pelvis", "root"),
    "arms": ids("upperarm", "lowerarm", "shoulder01"),
    "legs": ids("upperleg", "lowerleg"),
    "neck": ids("neck01", "neck02"),
}
GROUP_REGION = {g: r for r, gs in REGIONS.items() for g in gs}

bm = bmesh.new()
bm.from_mesh(me)
bm.verts.ensure_lookup_table()
for v in bm.verts:
    v.co = rest[v.index]
bm.normal_update()
deform = bm.verts.layers.deform.active


def edge_region(e):
    best, bw = None, 0.0
    for v in e.verts:
        for g, w in v[deform].items():
            if g in GROUP_REGION and w > bw:
                best, bw = GROUP_REGION[g], w
    return best


def concave_angle(e):
    f1, f2 = e.link_faces
    if f1.normal.dot(f2.calc_center_median() - f1.calc_center_median()) <= 0:
        return 0.0
    return math.degrees(f1.normal.angle(f2.normal))


cand = {}  # edge index -> region
hand_marks = set()
hand_deg = (CFG.get("hands") or {}).get("deg")
for e in bm.edges:
    if len(e.link_faces) != 2:
        continue
    verts_groups = [v[deform].items() for v in e.verts]
    if hand_deg is not None and all(any(g in HANDS and w > 0.5 for g, w in vg_) for vg_ in verts_groups):
        if concave_angle(e) > hand_deg:
            hand_marks.add(e.index)
        continue
    if any(any(g in SKIP_GROOVES and w > 0.3 for g, w in vg_) for vg_ in verts_groups):
        continue
    reg = edge_region(e)
    rc = CFG["regions"].get(reg) if reg else None
    if not rc or rc.get("deg") is None:
        continue
    if concave_angle(e) > rc["deg"]:
        cand[e.index] = reg

# drop short isolated bits (per region min_chain)
seen, keep = set(), set()
by_idx = {e.index: e for e in bm.edges}
for ei in cand:
    if ei in seen:
        continue
    comp, stack = [], [ei]
    while stack:
        x = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        comp.append(x)
        for v in by_idx[x].verts:
            stack += [l.index for l in v.link_edges if l.index in cand and l.index not in seen]
    if len(comp) >= CFG["regions"][cand[ei]].get("min_chain", 3):
        keep |= set(comp)
bm.free()

auto = keep | hand_marks
final = (auto | set(CFG.get("add", []))) - set(CFG.get("remove", []))
auto_attr = me.attributes.get("groove_auto") or me.attributes.new("groove_auto", "BOOLEAN", "EDGE")
attr = me.attributes.get("freestyle_edge") or me.attributes.new("freestyle_edge", "BOOLEAN", "EDGE")
for i in range(len(me.edges)):
    auto_attr.data[i].value = i in auto
    attr.data[i].value = i in final
per_region = {r: sum(1 for i in keep if cand[i] == r) for r in REGIONS}
print("GROOVES", per_region, "hand", len(hand_marks), "manual +%d -%d" % (len(CFG.get("add", [])), len(CFG.get("remove", []))),
      "total", len(final))

# ---- shorts: hip/upper-thigh faces, cut at mid thigh, pushed out a bit -------
# Off by default: the renders now suggest shorts with a waistband and hem lines drawn on the skin
# (kit.GARMENT). ATHLETE_SHORTS=1 builds the old shorts mesh.
BUILD_SHORTS = os.environ.get("ATHLETE_SHORTS", "0") == "1"
if BUILD_SHORTS:
    shorts = body.copy()
    shorts.data = me.copy()
    shorts.name = "Shorts"
    bpy.context.scene.collection.objects.link(shorts)
    for m in list(shorts.modifiers):
        if m.type in {"SMOOTH"}:
            shorts.modifiers.remove(m)
    sbm = bmesh.new()
    sbm.from_mesh(shorts.data)
    sbm.verts.ensure_lookup_table()
    sdeform = sbm.verts.layers.deform.active
    HEM_Z, WAIST_Z = 0.70, 1.00


    def in_shorts(v):
        z = rest[v.index].z
        d = v[sdeform]
        if any(g in ARMS and w > 0.01 for g, w in d.items()):
            return False
        if any(g in ids("HelperGeometry", "JointCubes") and w > 0 for g, w in d.items()):
            return False
        return HEM_Z < z < WAIST_Z and (any(g in SHORTS_IN and w > 0.05 for g, w in d.items()) or z > 0.9)


    drop = [f for f in sbm.faces if not all(in_shorts(v) for v in f.verts)]
    bmesh.ops.delete(sbm, geom=drop, context="FACES")
    sbm.to_mesh(shorts.data)
    sbm.free()
    for an in ("freestyle_edge", "groove_auto"):
        if shorts.data.attributes.get(an):
            shorts.data.attributes.remove(shorts.data.attributes[an])
    disp = shorts.modifiers.new("Loose fit", "DISPLACE")
    disp.direction = "NORMAL"
    disp.mid_level = 0.0
    disp.strength = 0.012
    print("SHORTS faces", len(shorts.data.polygons))

bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "build" / f"athlete_prepped{VARIANT}.blend"))
print("PREP OK")
