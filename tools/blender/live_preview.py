"""Live line-art preview for editing edge marks (run inside the Blender GUI).

Line Art ignores a mesh that is in Edit Mode, so marks are edited on "MarkEditor", a copy of
the Athlete (same mesh topology, rig and shape keys, excluded from line art, shown only in the
left viewport). A depsgraph handler copies its freestyle_edge marks onto the Athlete live.

Left viewport: MarkEditor in Edit Mode (mark/clear Freestyle edges).
Right viewport: a sheet of views (VIEWS: 3/4, front, left, back, right, 3/4 back), each with its own
camera and Line Art object, showing the processed line art (face specks dropped, lines under the
shorts cleared, hands split, SVG stroke widths), rebuilt ~0.25 s after each mark or curve change.

Run: Text Editor > Run Script, or over MCP (not in the same call as open_mainfile):
  import runpy; runpy.run_path(".../tools/blender/live_preview.py", run_name="__main__")
Options via env-free globals: set YAW / PITCH below, or call setup(yaw=..., pitch=...).
"""
import math
import pathlib
import sys

import bpy

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import importlib  # noqa: E402

import kit  # noqa: E402

importlib.reload(kit)

YAW, PITCH = -25, 4
# preview sheet: (label, yaw). The first one uses the main "Cam"/"LineArt"; yaw 0 = front, +90 = his left.
VIEWS = [("3/4", YAW), ("Front", 0), ("Left", 90), ("Back", 180), ("Right", -90), ("3/4 back", 155)]
GRID_COLS = 3
BG = (0.012, 0.012, 0.014)  # linear; displays as ~#1d1d1f


def _view3d_areas(win):
    return [a for a in win.screen.areas if a.type == "VIEW_3D"]


def _region(area):
    return next(r for r in area.regions if r.type == "WINDOW")


_last = {"marks": None, "busy": False}
_mirror = {"edges": None}  # edge index -> mirrored edge index (from the symmetric Basis shape)


def _build_mirror(me):
    from mathutils import kdtree
    basis = me.shape_keys.key_blocks[0].data if me.shape_keys else me.vertices
    co = [basis[i].co.copy() for i in range(len(me.vertices))]
    kd = kdtree.KDTree(len(co))
    for i, c in enumerate(co):
        kd.insert(c, i)
    kd.balance()
    vm = []
    for c in co:
        _, j, d = kd.find((-c.x, c.y, c.z))
        vm.append(j if d < 1e-4 else None)
    by_verts = {frozenset(e.vertices): e.index for e in me.edges}
    em = {}
    for e in me.edges:
        a_, b_ = vm[e.vertices[0]], vm[e.vertices[1]]
        if a_ is not None and b_ is not None:
            j = by_verts.get(frozenset((a_, b_)))
            if j is not None:
                em[e.index] = j
    _mirror["edges"] = em
    return len(em)


def _mirror_on():
    return getattr(bpy.context.scene, "gymages_mirror", True)


# ---- drawn groove curves: GP object "GrooveCurves" -> kit.add_groove_strips ----
CURVE_COLOR = (1.0, 0.55, 0.1, 1.0)


def _gp_curves():
    gp = bpy.data.objects.get("GrooveCurves")
    if not gp:
        return []
    out = []
    for layer in gp.data.layers:
        fr = layer.current_frame()
        if not fr or not fr.drawing:
            continue
        for st in fr.drawing.strokes:
            pts = [tuple(gp.matrix_world @ pt.position) for pt in st.points]
            if len(pts) >= 2:
                out.append([[round(c, 5) for c in p_] for p_ in pts])
    return out


def _make_curves_object():
    old = bpy.data.objects.get("GrooveCurves")
    if old:
        bpy.data.objects.remove(old, do_unlink=True)
    gd = bpy.data.grease_pencils.new("GrooveCurves")
    gp = bpy.data.objects.new("GrooveCurves", gd)
    bpy.context.scene.collection.objects.link(gp)
    mat = bpy.data.materials.new("GrooveCurve")
    bpy.data.materials.create_gpencil_data(mat)
    mat.grease_pencil.color = CURVE_COLOR
    gd.materials.append(mat)
    layer = gd.layers.new("Curves")
    fr = layer.frames.new(bpy.context.scene.frame_current)
    for c in kit.load_curves().get("curves", []):
        fr.drawing.add_strokes([len(c)])
        st = fr.drawing.strokes[-1]
        for pt, co in zip(st.points, c):
            pt.position = co
            pt.radius = 0.002
    gp.lineart.usage = "EXCLUDE"
    gp.hide_render = True
    gp.show_in_front = True
    for l_ in gd.layers:
        l_.use_lights = False
    return gp


def _rebuild_strips():
    _last["strips_pending"] = False
    body, rig = bpy.data.objects.get("Athlete"), bpy.data.objects.get("AthleteRig")
    if body and rig:
        _last["busy"] = True
        try:
            kit.add_groove_strips(body, rig, curves=_gp_curves(), mirror=_mirror_on())
        finally:
            _last["busy"] = False
    _schedule()
    return None


def _schedule_strips():
    if not _last.get("strips_pending"):
        _last["strips_pending"] = True
        bpy.app.timers.register(_rebuild_strips, first_interval=0.4)


def _sync(scene=None, depsgraph=None):
    if not _last["busy"] and depsgraph is not None:
        for u in depsgraph.updates:
            if getattr(getattr(u.id, "original", None), "name", "") == "GrooveCurves":
                cur = _gp_curves()  # only rebuild when the strokes really changed
                if cur != _last.get("curves"):
                    _last["curves"] = cur
                    _schedule_strips()
                break
    _sync_marks()


def _sync_marks():
    if _last["busy"]:
        return
    ed = bpy.data.objects.get("MarkEditor")
    body = bpy.data.objects.get("Athlete")
    if not ed or not body:
        return
    import bmesh
    if ed.mode == "EDIT":
        bm = bmesh.from_edit_mesh(ed.data)
        lay = bm.edges.layers.bool.get("freestyle_edge")
        if lay is None:
            return
        bm.edges.ensure_lookup_table()
        marks = bytearray(1 if e[lay] else 0 for e in bm.edges)
        prev, em = _last["marks"], _mirror["edges"]
        if prev is not None and em and _mirror_on() and len(prev) == len(marks):
            changed = [i for i in range(len(marks)) if marks[i] != prev[i]]
            touched = False
            for i in changed:
                j = em.get(i)
                if j is not None and j not in changed and marks[j] != marks[i]:
                    bm.edges[j][lay] = bool(marks[i])
                    marks[j] = marks[i]
                    touched = True
            if touched:
                _last["busy"] = True
                try:
                    bmesh.update_edit_mesh(ed.data, loop_triangles=False, destructive=False)
                finally:
                    _last["busy"] = False
        marks = bytes(marks)
    else:
        a = ed.data.attributes.get("freestyle_edge")
        if a is None:
            return
        vals = [False] * len(ed.data.edges)
        a.data.foreach_get("value", vals)
        marks = bytes(vals)
    if marks == _last["marks"]:
        return
    _last["marks"] = marks
    attr = body.data.attributes["freestyle_edge"]
    attr.data.foreach_set("value", [bool(b) for b in marks])
    body.data.update()
    _schedule()


# ---- overlay: draw the processed strokes (same pipeline as render.py) over the camera view ----
# Blender's own GP drawing of line art is unreliable here, so we draw the strokes ourselves.
_ov = {"batches": [], "handle": None, "area": None, "pending": False}


def _rebuild():
    _ov["pending"] = False
    import gpu
    from gpu_extras.batch import batch_for_shader
    gp, cam = bpy.data.objects.get("LineArt"), bpy.data.objects.get("Cam")
    body, rig = bpy.data.objects.get("Athlete"), bpy.data.objects.get("AthleteRig")
    if not (gp and cam and body and rig):
        return None
    sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    views = []
    objs = _view_objects()
    gmask = kit.garment_mask(body) if kit.GARMENT and kit.REST_Z else None   # view-independent: once
    on_face = kit.face_lookup(body)
    for label, vgp, vcam in objs:
        raw = kit.strokes(vgp, vcam)
        raw = kit.groove_reclass(raw, bpy.data.objects.get("Grooves"))
        raw = kit.drop_face_specks(raw, body, vcam, rig, on_face=on_face)
        raw = kit.clear_under_garment(raw, body, mask=gmask)   # implied shorts: no detail lines under them, as in renders
        layers = kit.split_hands(raw, rig)
        out = []
        allp = []
        for name, ss in layers.items():
            coords = []
            for st in ss:  # camera coords 0..1, y down
                pts = [(x, 1.0 - y, 0.0) for x, y in st]
                for i in range(len(pts) - 1):
                    coords += [pts[i], pts[i + 1]]
            if coords:
                out.append((kit.STYLE[name]["w"], batch_for_shader(sh, "LINES", {"pos": coords})))
                allp += coords
        if allp:
            bb = (min(q[0] for q in allp), min(q[1] for q in allp), max(q[0] for q in allp), max(q[1] for q in allp))
        else:
            bb = (0.0, 0.0, 1.0, 1.0)
        views.append((label, out, bb))
    _ov["views"] = views
    if _ov["area"]:
        for a in bpy.context.window_manager.windows[0].screen.areas:
            if a.as_pointer() == _ov["area"]:
                a.tag_redraw()
    return None


def _schedule():
    if not _ov["pending"]:
        _ov["pending"] = True
        bpy.app.timers.register(_rebuild, first_interval=0.25)


def _view_objects():
    """[(label, LineArt GP, camera)] for every preview view that exists."""
    out = []
    for i, (label, _) in enumerate(VIEWS):
        sfx = "" if i == 0 else f"_{i}"
        g, c = bpy.data.objects.get("LineArt" + sfx), bpy.data.objects.get("Cam" + sfx)
        if g and c:
            out.append((label, g, c))
    return out


def _draw():
    area = bpy.context.area
    if area is None or area.as_pointer() != _ov["area"] or not _ov.get("views"):
        return
    import blf
    import gpu
    region = bpy.context.region
    W, H = region.width, region.height
    top = 60   # header + tool settings overlap the region
    lab = 26   # label strip under each figure
    views = _ov["views"]
    n = len(views)
    cols = min(GRID_COLS, n)
    rows = (n + cols - 1) // cols
    cw, ch = W / cols, (H - top) / rows
    # one scale for every view, so the figure is the same size in all of them
    bw = max(b[2] - b[0] for _, _, b in views) or 1.0
    bh = max(b[3] - b[1] for _, _, b in views) or 1.0
    s = min(cw * 0.92 / bw, (ch - lab) * 0.94 / bh)
    sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    gpu.state.depth_test_set("NONE")
    gpu.state.blend_set("ALPHA")
    blf.size(0, 15)
    for k, (label, batches, (bx0, by0, bx1, by1)) in enumerate(views):
        col, row = k % cols, k // cols
        cx = col * cw + cw / 2
        cy_bot = (rows - 1 - row) * ch          # bottom of the cell
        fig_cy = cy_bot + lab + (ch - lab) / 2   # centre of the figure area
        x0 = cx - (bx0 + bx1) / 2 * s
        y0 = fig_cy - (by0 + by1) / 2 * s
        sh.bind()
        sh.uniform_float("viewportSize", (W, H))
        sh.uniform_float("color", (1, 1, 1, 1))
        with gpu.matrix.push_pop():
            gpu.matrix.translate((x0, y0))
            gpu.matrix.scale((s, s))
            for w, batch in batches:
                # widths as in the exported SVG relative to the figure (render frames: figure ~ 440 px tall)
                sh.uniform_float("lineWidth", max(1.0, w * s * bh / 440))
                batch.draw(sh)
        tw, _ = blf.dimensions(0, label)
        blf.color(0, 0.6, 0.6, 0.65, 1)
        blf.position(0, cx - tw / 2, cy_bot + 6, 0)
        blf.draw(0, label)
    gpu.state.blend_set("NONE")


def _install_overlay(area):
    old = bpy.app.driver_namespace.get("gymages_overlay")
    if old:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(old, "WINDOW")
        except Exception:
            pass
    _ov["area"] = area.as_pointer()
    _ov["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_PIXEL")
    bpy.app.driver_namespace["gymages_overlay"] = _ov["handle"]


def _install_handler():
    hs = bpy.app.handlers.depsgraph_update_post
    for h in list(hs):
        if getattr(h, "__name__", "") == "_sync":
            hs.remove(h)
    hs.append(_sync)


def _make_editor(body):
    old = bpy.data.objects.get("MarkEditor")
    if old:
        bpy.data.objects.remove(old, do_unlink=True)
    ed = body.copy()
    ed.data = body.data.copy()
    ed.name = ed.data.name = "MarkEditor"
    bpy.context.scene.collection.objects.link(ed)
    ed.lineart.usage = "EXCLUDE"
    ed.hide_render = True
    ed.active_shape_key_index = 0
    ed.use_shape_key_edit_mode = True
    for m in ed.modifiers:
        if m.type == "ARMATURE":
            m.show_in_editmode = m.show_on_cage = True
    return ed


# ---- sidebar panel (N > Gymages): mirror toggle, capture, mirror existing marks ----
class GYMAGES_OT_capture(bpy.types.Operator):
    bl_idname = "gymages.capture_marks"
    bl_label = "Capture marks to config"
    bl_description = "Save manual mark edits into tools/blender/edge_marks.json"

    def execute(self, context):
        import runpy
        ns = runpy.run_path(str(pathlib.Path(__file__).parent / "capture_edge_marks.py"), run_name="__main__")
        r = ns["result"]
        self.report({"INFO"}, f"Captured +{r['add']} / -{r['remove']} edges, {r.get('curves')} curves")
        return {"FINISHED"}


class GYMAGES_OT_symmetrize(bpy.types.Operator):
    bl_idname = "gymages.symmetrize_marks"
    bl_label = "Symmetrize marks"
    bl_description = "Make existing marks symmetric (union of both sides)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        import bmesh
        ed = bpy.data.objects.get("MarkEditor")
        if not ed or ed.mode != "EDIT" or not _mirror["edges"]:
            self.report({"WARNING"}, "MarkEditor must be in Edit Mode")
            return {"CANCELLED"}
        bm = bmesh.from_edit_mesh(ed.data)
        lay = bm.edges.layers.bool.get("freestyle_edge")
        bm.edges.ensure_lookup_table()
        on = [i for i, e in enumerate(bm.edges) if e[lay]]
        n = 0
        for i in on:
            j = _mirror["edges"].get(i)
            if j is not None and not bm.edges[j][lay]:
                bm.edges[j][lay] = True
                n += 1
        bmesh.update_edit_mesh(ed.data)
        self.report({"INFO"}, f"Mirrored {n} edges")
        return {"FINISHED"}


def _area_by_ptr(ptr):
    for a_ in bpy.context.window_manager.windows[0].screen.areas:
        if a_.as_pointer() == ptr:
            return a_
    return None


class GYMAGES_OT_draw_curves(bpy.types.Operator):
    bl_idname = "gymages.draw_curves"
    bl_label = "Draw curves"
    bl_description = "Draw groove curves on the body (Grease Pencil, snapped to the surface)"

    def execute(self, context):
        gp, ed = bpy.data.objects.get("GrooveCurves"), bpy.data.objects.get("MarkEditor")
        area = _area_by_ptr(_last.get("edit_area")) or context.area
        region = next(r for r in area.regions if r.type == "WINDOW")
        if ed and ed.mode != "OBJECT":
            with context.temp_override(area=area, region=region, active_object=ed, object=ed):
                bpy.ops.object.mode_set(mode="OBJECT")
        vl = context.view_layer
        for o in vl.objects:
            o.select_set(False)
        gp.select_set(True)
        vl.objects.active = gp
        ts = context.scene.tool_settings
        ts.gpencil_stroke_placement_view3d = "SURFACE"
        if hasattr(ts, "gpencil_surface_offset"):
            ts.gpencil_surface_offset = 0.0
        with context.temp_override(area=area, region=region, active_object=gp, object=gp):
            bpy.ops.object.mode_set(mode="PAINT_GREASE_PENCIL")
        return {"FINISHED"}


class GYMAGES_OT_mark_edges(bpy.types.Operator):
    bl_idname = "gymages.mark_edges"
    bl_label = "Mark edges"
    bl_description = "Back to edge marking (MarkEditor in Edit Mode)"

    def execute(self, context):
        gp, ed = bpy.data.objects.get("GrooveCurves"), bpy.data.objects.get("MarkEditor")
        area = _area_by_ptr(_last.get("edit_area")) or context.area
        region = next(r for r in area.regions if r.type == "WINDOW")
        act = context.view_layer.objects.active
        if act and act.mode != "OBJECT":
            with context.temp_override(area=area, region=region, active_object=act, object=act):
                bpy.ops.object.mode_set(mode="OBJECT")
        vl = context.view_layer
        for o in vl.objects:
            o.select_set(False)
        ed.select_set(True)
        vl.objects.active = ed
        with context.temp_override(area=area, region=region, active_object=ed, object=ed):
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_mode(type="EDGE")
        return {"FINISHED"}


class GYMAGES_PT_marks(bpy.types.Panel):
    bl_label = "Edge marks"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Gymages"

    def draw(self, context):
        col = self.layout.column(align=True)
        row = col.row(align=True)
        row.operator("gymages.mark_edges", icon="EDGESEL")
        row.operator("gymages.draw_curves", icon="GREASEPENCIL")
        col.separator()
        col.prop(context.scene, "gymages_mirror", text="Mirror L/R", icon="MOD_MIRROR")
        col.separator()
        col.operator("gymages.symmetrize_marks", icon="ARROW_LEFTRIGHT")
        col.operator("gymages.capture_marks", text="Capture marks + curves", icon="FILE_TICK")


def _register_ui():
    if not hasattr(bpy.types.Scene, "gymages_mirror"):
        bpy.types.Scene.gymages_mirror = bpy.props.BoolProperty(
            name="Mirror L/R", default=True,
            description="Marking or clearing an edge also marks/clears its mirror on the other side")
    for c in (GYMAGES_OT_capture, GYMAGES_OT_symmetrize, GYMAGES_OT_draw_curves, GYMAGES_OT_mark_edges,
              GYMAGES_PT_marks):
        old = getattr(bpy.types, c.__name__, None)
        if old is not None:
            try:
                bpy.utils.unregister_class(old)
            except Exception:
                pass
        bpy.utils.register_class(c)


def setup(yaw=YAW, pitch=PITCH):
    win = bpy.context.window_manager.windows[0]
    body = bpy.data.objects["Athlete"]

    # leave edit mode while building the scene
    areas = _view3d_areas(win)
    act = bpy.context.view_layer.objects.active
    if act and act.mode != "OBJECT":
        with bpy.context.temp_override(window=win, area=areas[0], region=_region(areas[0]), active_object=act, object=act):
            bpy.ops.object.mode_set(mode="OBJECT")

    # camera + line art (reuse if already there)
    for name in ("Cam", "LineArt"):
        o = bpy.data.objects.get(name)
        if o:
            bpy.data.objects.remove(o, do_unlink=True)
    cam = kit.camera(yaw, pitch)
    gp = kit.lineart()
    mat = gp.data.materials[0]
    mat.grease_pencil.color = (1, 1, 1, 1)
    mat.grease_pencil.show_stroke = True
    gp.show_in_front = True
    for layer in gp.data.layers:
        if not len(layer.frames):
            layer.frames.new(bpy.context.scene.frame_current)
    for layer in gp.data.layers:
        layer.use_lights = False  # unlit white, like the SVG
    # stroke widths matching the SVG export (kit.STYLE px at 512 wide ~ 2.2 m of frame)
    px = 2.2 / 512
    for m in gp.modifiers:
        if m.type == "LINEART":
            m.radius = kit.STYLE[m.name]["w"] * px
    mat.grease_pencil.show_stroke = False   # we draw the processed strokes ourselves
    for i, (label, vyaw) in enumerate(VIEWS[1:], start=1):
        for name in (f"Cam_{i}", f"LineArt_{i}"):
            o = bpy.data.objects.get(name)
            if o:
                bpy.data.objects.remove(o, do_unlink=True)
        vc = kit.camera(vyaw, pitch)
        vc.name = vc.data.name = f"Cam_{i}"
        vg = kit.lineart()
        vg.name = f"LineArt_{i}"
        vg.data.materials[0].grease_pencil.show_stroke = False
        for m in vg.modifiers:
            if m.type == "LINEART":
                m.use_custom_camera = True
                m.source_camera = vc
        vg.hide_render = vc.hide_render = True
    bpy.context.scene.camera = cam
    # Line Art pulls strokes toward the *scene* camera by stroke_depth_offset; for the other views that
    # moves their 3D points off the skin (and breaks the face/silhouette filters). We draw the strokes
    # ourselves, so no offset is needed anywhere.
    for o in bpy.data.objects:
        if o.name.startswith("LineArt"):
            for m in o.modifiers:
                if m.type == "LINEART":
                    m.stroke_depth_offset = 0.0
    kit.update()
    shorts = bpy.data.objects.get("Shorts")   # only with ATHLETE_SHORTS=1; normally shorts are drawn lines
    if shorts:
        shorts.hide_set(False)

    # split once: left = edit, right = preview
    if len(areas) < 2:
        with bpy.context.temp_override(window=win, area=areas[0], region=_region(areas[0])):
            bpy.ops.screen.area_split(direction="VERTICAL", factor=0.5)
        areas = _view3d_areas(win)
    areas.sort(key=lambda a: a.x)
    edit_area, prev_area = areas[0], areas[-1]

    # preview viewport: camera, body drawn in background colour, no overlays -> only lines show
    sp = prev_area.spaces.active
    sp.region_3d.view_perspective = "CAMERA"
    sp.shading.type = "SOLID"
    sp.shading.light = "FLAT"
    sp.shading.color_type = "SINGLE"
    sp.shading.single_color = BG
    sp.shading.background_type = "VIEWPORT"
    sp.shading.background_color = BG
    sp.shading.show_object_outline = False
    sp.shading.show_cavity = False
    sp.overlay.show_overlays = False
    sp.lock_camera = False
    for k in bpy.types.SpaceView3D.bl_rna.properties.keys():   # the pane shows only our view sheet
        if k.startswith("show_object_viewport_"):
            setattr(sp, k, False)
    with bpy.context.temp_override(window=win, area=prev_area, region=_region(prev_area)):
        bpy.ops.view3d.view_center_camera()

    # edit viewport: MarkEditor (local view, so only it shows there) in Edit Mode
    ed = _make_editor(body)
    curves_obj = _make_curves_object()
    kit.add_groove_strips(body, bpy.data.objects["AthleteRig"], curves=_gp_curves(), mirror=_mirror_on())
    _last["curves"] = _gp_curves()
    _last["edit_area"] = edit_area.as_pointer()
    _last["marks"] = None
    _build_mirror(ed.data)
    _register_ui()
    _install_handler()
    vl = bpy.context.view_layer
    for o in vl.objects:
        o.select_set(False)
    ed.select_set(True)
    vl.objects.active = ed
    esp = edit_area.spaces.active
    esp.overlay.show_overlays = True
    esp.overlay.show_freestyle_edge_marks = True
    # Showing the sidebar right after a file load (before the first redraw) crashes Blender
    # 5.3, so do it from a timer once the UI regions exist.
    edit_ptr = edit_area.as_pointer()

    def _show_sidebar():
        for a_ in bpy.context.window_manager.windows[0].screen.areas:
            if a_.as_pointer() == edit_ptr and any(r.type == "UI" for r in a_.regions):
                a_.spaces.active.show_region_ui = True
        return None
    bpy.app.timers.register(_show_sidebar, first_interval=0.5)
    ov = dict(window=win, area=edit_area, region=_region(edit_area), active_object=ed, object=ed)
    with bpy.context.temp_override(**ov):
        if esp.local_view:
            bpy.ops.view3d.localview()
        bpy.ops.view3d.localview(frame_selected=True)
        curves_obj.local_view_set(esp, True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_mode(type="EDGE")
    _install_overlay(prev_area)
    _rebuild()
    for a in (edit_area, prev_area):
        a.tag_redraw()
    return {"edit_area": edit_area.as_pointer(), "preview_area": prev_area.as_pointer(), "camera": cam.name, "lineart": gp.name}


if __name__ == "__main__":
    result = setup()
    print("LIVE PREVIEW", result)
