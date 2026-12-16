"""Draw groove curves in 2D, as on paper, and project them onto the athlete's skin.

  views:    blender -b --python tools/blender/curve_canvas.py -- views <out_dir>
            renders the rest-pose body from the front, back and left side (orthographic, shaded),
            with the existing groove curves (orange) and garment rings (blue) on top, plus a px grid.
            Writes <view>.png and canvas.json (the px -> world mapping).
  project:  blender -b --python tools/blender/curve_canvas.py -- project <strokes.json> [--replace]
            strokes.json: {"front": [[[x, y], ...], ...], "back": [...], "side": [...]} in view px,
            and/or "world": [[[x, y, z], ...], ...] rest-pose points near the skin (snapped on later).
            Each stroke is cast onto the skin along the view direction (what drawing on the surface
            in the viewport does) and appended to groove_curves.json (rest-pose coords).
            Curves are mirrored to the other side unless they sit on the centre line, so draw the
            body's left side (image right in the front view, image left in the back view).
"""
import json
import math
import pathlib
import sys

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import kit  # noqa: E402

H_PX = 2000                      # image height
Z0, Z1 = -0.02, 1.98             # world heights covered
VIEWS = {                        # camera direction (looking along), image-right axis
    "front": (Vector((0, 1, 0)), Vector((1, 0, 0))),     # camera in front (-y), body's left = image right
    "back": (Vector((0, -1, 0)), Vector((-1, 0, 0))),    # camera behind, body's left = image left
    "side": (Vector((-1, 0, 0)), Vector((0, -1, 0))),    # camera at the body's left (+x), front = image right
}
W_M = {"front": 2.0, "back": 2.0, "side": 0.8}           # world width covered per view


def px_to_world(view, x, y):
    d, r = VIEWS[view]
    s = (Z1 - Z0) / H_PX
    u = (x - W_M[view] / s / 2) * s
    z = Z1 - y * s
    return r * u + Vector((0, 0, z)), d


def world_to_px(view, p):
    d, r = VIEWS[view]
    s = (Z1 - Z0) / H_PX
    return (p.dot(r) / s + W_M[view] / s / 2, (Z1 - p.z) / s)


def body_bvh(body):
    toggled = [m for m in body.modifiers if m.type == "SUBSURF" and m.show_viewport]
    for m in toggled:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    mw = body.matrix_world
    bvh = BVHTree.FromPolygons([mw @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
    ev.to_mesh_clear()
    for m in toggled:
        m.show_viewport = True
    return bvh


def render_views(out_dir):
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    body, rig = kit.load()
    for o in bpy.data.objects:
        if o.name not in (body.name,):
            o.hide_render = True
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "SINGLE"
    sc.display.shading.single_color = (0.8, 0.8, 0.8)
    sc.display.shading.studio_light = "outdoor.sl" if "outdoor.sl" in [l.name for l in bpy.context.preferences.studio_lights] else sc.display.shading.studio_light
    sc.display.shading.studiolight_rotate_z = 0.6
    sc.display.shading.show_cavity = True
    sc.display.shading.cavity_ridge_factor = 2.0
    sc.display.shading.cavity_valley_factor = 2.0
    sc.display.shading.cavity_type = "BOTH"
    sc.render.film_transparent = False
    sc.render.resolution_percentage = 100
    cam_d = bpy.data.cameras.new("CanvasCam")
    cam_d.type = "ORTHO"
    cam = bpy.data.objects.new("CanvasCam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam
    meta = {"h_px": H_PX, "z0": Z0, "z1": Z1, "views": {}}
    for view, (d, r) in VIEWS.items():
        w_px = round(W_M[view] / (Z1 - Z0) * H_PX)
        sc.render.resolution_x, sc.render.resolution_y = w_px, H_PX
        cam_d.ortho_scale = max(W_M[view], Z1 - Z0)
        up = Vector((0, 0, 1))
        centre = Vector((0, 0, (Z0 + Z1) / 2))
        cam.location = centre - d * 5
        # explicit axes: camera X = image right, Y = up, looking along d (camera -Z)
        cam.rotation_euler = Matrix((r, up, -d)).transposed().to_euler()
        sc.render.filepath = str(out_dir / f"{view}_raw.png")
        bpy.ops.render.render(write_still=True)
        meta["views"][view] = {"w_px": w_px}
    # curves and rings in px for the overlay
    data = kit.load_curves()
    curves = data.get("curves", [])
    bvh = body_bvh(body)
    rings = kit.garment_rings(bvh, rig)
    for view in VIEWS:
        meta["views"][view]["curves"] = [[world_to_px(view, Vector(p)) for p in c] for c in curves]
        meta["views"][view]["rings"] = [[world_to_px(view, p) for p in c] for c in rings]
    (out_dir / "canvas.json").write_text(json.dumps(meta))
    print("VIEWS OK", out_dir)


def project(strokes_path, replace=False):
    body, rig = kit.load()
    bvh = body_bvh(body)
    strokes = json.loads(pathlib.Path(strokes_path).read_text())
    new = []
    for view, lst in strokes.items():
        if view.startswith("_"):
            continue
        if view == "world":   # exact rest-pose points near the skin; add_groove_strips snaps them on
            new += [[[round(c, 5) for c in p_] for p_ in st] for st in lst if len(st) >= 2]
            continue
        for st in lst:
            pts = []
            # densify in px so the curve follows the surface between the drawn points
            dense = []
            for (x0, y0), (x1, y1) in zip(st, st[1:]):
                n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 4))
                dense += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(n)]
            dense.append(tuple(st[-1]))
            for x, y in dense:
                p, d = px_to_world(view, x, y)
                hit = bvh.ray_cast(p - d * 3, d, 6)
                if hit[0] is not None:
                    pts.append([round(c, 5) for c in hit[0]])
            if len(pts) >= 2:
                new.append(pts)
    data = kit.load_curves()
    data.setdefault("mirror", True)
    data["curves"] = (new if replace else data.get("curves", []) + new)
    kit.CURVES_PATH.write_text(json.dumps(data))
    print("PROJECT OK", len(new), "curves added; total", len(data["curves"]))


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    if args[0] == "views":
        render_views(args[1])
    elif args[0] == "project":
        project(args[1], replace="--replace" in args)
