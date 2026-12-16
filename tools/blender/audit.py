"""Correctness audit, run after every render (render.py calls it).

Checks per hand:
  grip      - bar seated in the fist, no finger skin deep inside the bar, finger bends within limits,
              thumb near its target
  coverage  - from the camera, label what each pixel of the hand window shows (finger 1-5, palm, bar,
              background, ...). Every boundary between a visible finger/palm and a non-hand thing must
              have a drawn line nearby in the final SVG. A finger whose outline is mostly undrawn is
              reported as MISSING.
Writes assets/blender/_debug/<pose>_audit.json and prints one AUDIT line per problem (or AUDIT OK).
"""
import json
import math

import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

import kit

OFF_MM = 4.0          # fingers 2-5 must touch the bar (within this)
PEN_MM = 2.5          # finger skin may press this far into the bar (soft tissue), not more
COVER_MIN = 0.6       # fraction of a finger's outline that must be drawn
TOL_PX = 2.5          # a boundary pixel counts as drawn if a line passes within this (512 px output)
GRID = 140            # rays per side over each hand window
OCCLUDE_M = 0.008     # depth jump that makes an edge between two hand parts visible


def _vertex_labels(body, side):
    """base-mesh vertex index -> 'f1'..'f5' or 'palm' for one hand (visible skin only)."""
    names = {g.index: g.name for g in body.vertex_groups}
    bi = body.vertex_groups["body"].index
    lab = {}
    for v in body.data.vertices:
        w = {names[g.group]: g.weight for g in v.groups}
        if w.get("body", 0) <= 0.5:
            continue
        score = {f"f{f}": sum(x for n, x in w.items() if n.startswith(f"finger{f}-") and n.endswith("." + side))
                 for f in range(1, 6)}
        score["palm"] = sum(x for n, x in w.items() if (n.startswith("metacarpal") or n == f"wrist.{side}")
                            and n.endswith("." + side))
        best = max(score, key=score.get)
        if score[best] > 0.3:
            lab[v.index] = best
    return lab


def _posed_kd(body):
    toggled = [m for m in body.modifiers if m.type in {"MASK", "SUBSURF"} and m.show_viewport]
    for m in toggled:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    bi = body.vertex_groups["body"].index
    vis = [v.index for v in body.data.vertices if any(g.group == bi and g.weight > 0.5 for g in v.groups)]
    pos = {i: body.matrix_world @ me.vertices[i].co for i in vis}
    kd = KDTree(len(vis))
    for i in vis:
        kd.insert(pos[i], i)
    kd.balance()
    ev.to_mesh_clear()
    for m in toggled:
        m.show_viewport = True
    kit.update()
    return kd, pos


def grip_checks(body, rig, labels, pos):
    out = {}
    for side, g in kit.GRIPS.items():
        b, a = g["bar_point"], g["bar_axis"]
        res = {}
        for f in ("f1", "f2", "f3", "f4", "f5", "palm"):
            pts = [pos[i] for i, l in labels[side].items() if l == f and i in pos]
            if not pts:
                continue
            d = min(((q - b) - a * (q - b).dot(a)).length for q in pts) - kit.BAR_R
            res[f] = round(d * 1000, 1)   # mm from bar surface (negative = inside)
        bends = {f: [round(math.degrees(rig.pose.bones[f"finger{f}-{k}.{side}"].rotation_euler.x)) for k in (1, 2, 3)]
                 for f in range(2, 6)}
        C, _ = kit._grip_geom(rig, side) if side in kit._GRIP_LOCAL else (None, None)
        seat = round(((C - kit._bar_closest(C, b, a)).length) * 1000, 1) if C is not None else None
        out[side] = dict(clear_mm=res, bends=bends, seat_mm=seat)
    return out


def coverage(body, cam, rig, labels, kd):
    sc = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    eye = cam.matrix_world.translation
    fr = [cam.matrix_world @ v for v in cam.data.view_frame(scene=sc)]  # TR, BR, BL, TL
    D = kit.LAST_DRAWN
    s, ox, oy = D["s"], D["ox"], D["oy"]
    # drawn hand-layer lines, densified, in px
    from mathutils.kdtree import KDTree as KT
    dense = []
    for name, pts in D["lines"]:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 0.5))
            dense += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(n + 1)]
    lk = KT(len(dense))
    for i, (x, y) in enumerate(dense):
        lk.insert((x, y, 0), i)
    lk.balance()
    all_hand = {}
    for side in "LR":
        for i, l in labels[side].items():
            all_hand[i] = side + l
    report = {}
    for side, (x0, y0, x1, y1) in kit.hand_windows(rig, cam).items():
        n = GRID
        grid = []
        for j in range(n):
            row = []
            for i in range(n):
                x = x0 + (x1 - x0) * (i + 0.5) / n
                y = y0 + (y1 - y0) * (j + 0.5) / n
                top, bot = fr[3].lerp(fr[0], x), fr[2].lerp(fr[1], x)
                hit, loc, _, _, ob, _ = sc.ray_cast(dg, eye, (top.lerp(bot, y) - eye).normalized())
                if not hit:
                    row.append(("bg", 0.0))
                elif ob.original.name == body.name:
                    row.append((all_hand.get(kd.find(loc)[1], "body"), (loc - eye).length))
                else:
                    row.append((ob.original.name.split(".")[0], (loc - eye).length))
            grid.append(row)
        px_per_cell = (x1 - x0) * s / n
        stats = {}
        for j in range(n):
            for i in range(n):
                lab, dep = grid[j][i]
                if not lab.startswith(side):
                    continue
                st = stats.setdefault(lab[1:], dict(px=0, edge=0, drawn=0))
                st["px"] += 1
                nb = [grid[jj][ii] for jj, ii in ((j - 1, i), (j + 1, i), (j, i - 1), (j, i + 1)) if 0 <= jj < n and 0 <= ii < n]
                # an edge that must show: next to something that isn't this hand, or this part lies in
                # front of another hand part (depth jump) - e.g. the thumb over the fingers
                if any(not q.startswith(side) or (q != lab and qd - dep > OCCLUDE_M) for q, qd in nb):
                    st["edge"] += 1
                    x = x0 + (x1 - x0) * (i + 0.5) / n
                    y = y0 + (y1 - y0) * (j + 0.5) / n
                    p = (x * s + ox, y * s + oy, 0)
                    if lk.find(p)[2] <= TOL_PX:
                        st["drawn"] += 1
        for k_, st in stats.items():
            st["cover"] = round(st["drawn"] / st["edge"], 2) if st["edge"] else None
            st["visible_px512"] = round(st["px"] * px_per_cell ** 2, 1)
        report[side] = stats
    return report


FLOOR_MM = 10        # skin may not go further than this below the floor
PAD_MM = 25          # padding compresses: skin may sink this far into a pad, seat or roller
HARD_MM = 6          # ...but only this far into frames, plates and other hard parts
PALM_MM = 12         # a flat hand's palm must be within this of its surface


def body_checks(body):
    """Floor, equipment penetration and open-hand contact, for whole-body poses."""
    import bpy
    import body as B
    out, problems = {}, []
    skin = B.posed_skin(body, every=2)
    pts = list(skin.values())
    low = min(p.z for p in pts)
    out["lowest_mm"] = round(low * 1000, 1)
    if low < -FLOOR_MM / 1000:
        problems.append(f"body {round(-low * 1000)} mm below the floor")
    hand_lab = {sd: set(_vertex_labels(body, sd)) for sd in "LR"}
    hand_v = hand_lab["L"] | hand_lab["R"]
    body_pts = [p for i, p in skin.items() if i not in hand_v]
    pen = {}
    for o in bpy.data.objects:
        if o.type != "MESH" or o.name in ("Athlete", "Grooves") or o.name.startswith(("MarkEditor",)):
            continue
        if o.lineart.usage == "NO_INTERSECTION":   # gripped: the grip checks judge the hands; arms must still clear
            test = body_pts
        else:
            test = pts
        d, n = B.penetration(test, [o])
        if d > 0.001:
            pen[o.name] = round(d * 1000, 1)
            soft = any(k in o.name for k in ("pad", "seat", "back", "roller"))
            lim = PAD_MM if soft else HARD_MM
            if d * 1000 > lim and n > 3:
                problems.append(f"body {round(d * 1000)} mm inside {o.name}")
    out["inside_mm"] = pen
    for sd, (pt, nrm) in B.HANDS_FLAT.items():
        palm = [p for i, p in skin.items() if i in hand_lab[sd]]
        gap = min((p - pt).dot(nrm) for p in palm) if palm else None
        out[f"palm_{sd}_mm"] = None if gap is None else round(gap * 1000, 1)
        if gap is not None and abs(gap) * 1000 > PALM_MM:
            problems.append(f"{sd} hand {round(gap * 1000)} mm off its surface")
    return out, problems


def run(pose, body, cam, rig, out_dir):
    labels = {sd: _vertex_labels(body, sd) for sd in "LR"}
    kd, pos = _posed_kd(body)
    grip = grip_checks(body, rig, labels, pos)
    cov = coverage(body, cam, rig, labels, kd)
    problems = []
    for side, g in grip.items():
        for f, d in g["clear_mm"].items():
            if d < -PEN_MM:
                problems.append(f"{side} {f} skin {d} mm inside the bar")
            if f in ("f2", "f3", "f4", "f5") and d > OFF_MM:
                problems.append(f"{side} {f} not on the bar ({d} mm away)")
        if g["seat_mm"] is not None and g["seat_mm"] > 3:
            problems.append(f"{side} bar {g['seat_mm']} mm off the fist centre")
        for f, bs in g["bends"].items():
            # 45: hook grips (pull-up, pushdown) lay the index over the bar with ~50 deg at the knuckle;
            # a finger that misses the bar is caught by the OFF_MM check above
            if sum(bs) < 45:
                problems.append(f"{side} f{f} barely bent {bs}")
    for side, st in cov.items():
        for part, v in st.items():
            if part == "palm":
                continue
            # only judge parts that are really visible (>= ~1.5 px^2 at 512) and have an outline to draw
            if v["visible_px512"] >= 1.5 and v["edge"] >= 6 and (v["cover"] or 0) < COVER_MIN:
                problems.append(f"{side} {part} MISSING lines: {int((v['cover'] or 0) * 100)}% of its outline drawn")
    bc, bp = body_checks(body)
    problems += bp
    data = dict(pose=pose, grip=grip, coverage=cov, body=bc, problems=problems)
    (out_dir / f"{pose}_audit.json").write_text(json.dumps(data, indent=1))
    for pr in problems:
        print("AUDIT", pose, pr)
    if not problems:
        print("AUDIT", pose, "OK")
    return data
