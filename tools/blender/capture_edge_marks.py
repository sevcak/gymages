"""Save manual edge-mark edits from the open Blender scene into edge_marks.json.

Workflow (in Blender, with a scene built from athlete_prepped.blend):
  1. Run live_preview.py (edits happen on "MarkEditor", preview on the right), or
     select the Athlete mesh, Tab into Edit Mode, edge select (2).
  2. Select edges, then Edge menu > Mark Freestyle Edge / Clear Freestyle Edge.
  3. Run this script (Text Editor > Run Script, or ask Claude to run it over MCP).
The difference between the current marks and the automatic ones ("groove_auto")
becomes the add/remove lists. Rerun prep_athlete.py to bake them in for renders.
"""
import json
import pathlib

import bpy

CFG_PATH = pathlib.Path(__file__).resolve().parent / "edge_marks.json"


def capture():
    # live_preview.py edits a copy ("MarkEditor"); otherwise marks are on the Athlete itself
    body = bpy.data.objects.get("MarkEditor") or bpy.data.objects["Athlete"]
    me = body.data
    if body.mode == "EDIT":  # attribute arrays are empty in Edit Mode: read through bmesh
        import bmesh
        bm = bmesh.from_edit_mesh(me)
        lm, la = bm.edges.layers.bool.get("freestyle_edge"), bm.edges.layers.bool.get("groove_auto")
        if lm is None or la is None:
            raise RuntimeError("mesh has no freestyle_edge/groove_auto layers; rebuild with prep_athlete.py")
        bm.edges.ensure_lookup_table()
        marked = [e[lm] for e in bm.edges]
        auto = [e[la] for e in bm.edges]
    else:
        am, aa = me.attributes.get("freestyle_edge"), me.attributes.get("groove_auto")
        if am is None or aa is None:
            raise RuntimeError("mesh has no freestyle_edge/groove_auto attributes; rebuild with prep_athlete.py")
        marked = [False] * len(me.edges)
        auto = [False] * len(me.edges)
        am.data.foreach_get("value", marked)
        aa.data.foreach_get("value", auto)
    add = [i for i, (m, a) in enumerate(zip(marked, auto)) if m and not a]
    remove = [i for i, (m, a) in enumerate(zip(marked, auto)) if a and not m]
    cfg = json.loads(CFG_PATH.read_text())
    cfg["add"], cfg["remove"] = add, remove
    CFG_PATH.write_text(json.dumps(cfg, indent=2) + "\n")
    n_curves = capture_curves()
    return {"add": len(add), "remove": len(remove), "curves": n_curves, "file": str(CFG_PATH)}


CURVES_PATH = CFG_PATH.parent / "groove_curves.json"


def capture_curves():
    """Save GrooveCurves strokes (rest pose, world coords) to groove_curves.json; None if absent."""
    gp = bpy.data.objects.get("GrooveCurves")
    if gp is None:
        return None
    curves = []
    for layer in gp.data.layers:
        fr = layer.current_frame()
        if not fr or not fr.drawing:
            continue
        for st in fr.drawing.strokes:
            pts = [[round(c, 5) for c in (gp.matrix_world @ pt.position)] for pt in st.points]
            if len(pts) >= 2:
                curves.append(pts)
    mirror = bool(getattr(bpy.context.scene, "gymages_mirror", True))
    CURVES_PATH.write_text(json.dumps({"mirror": mirror, "curves": curves}) + "\n")
    return len(curves)


if __name__ == "__main__" or "result" not in globals():
    result = capture()
    print("CAPTURED", result)
