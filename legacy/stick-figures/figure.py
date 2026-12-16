"""Parametric line-art figure renderer for exercise illustrations.

Each body part / equipment piece is a filled shape on a layer. Layers are
stacked back-to-front; every shape's outline is drawn, minus whatever is hidden
by shapes on layers in front of it. Output is stroke-only SVG (transparent),
so the result is pure line art that imports into Figma as editable vectors.

Coordinates: y up, ground at y=0, units ~ 1cm-ish (standing figure ~175 tall).
Angles in degrees: 0 = +x (right), 90 = up.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.ops import unary_union

# ---- style -----------------------------------------------------------------
CANVAS = 256
PAD = 14
STROKE = 3.0  # px at CANVAS size
COLOR = "#111111"
MAX_SCALE = 1.2  # caps upscaling so figures stay a similar size across sheets

# ---- proportions -----------------------------------------------------------
L = dict(torso=50, neck=8, head=11, ua=29, fa=26, hand=7, th=43, sh=42)
R = dict(  # capsule radii (start, end)
    ua=(6.2, 4.8), fa=(4.8, 3.6), hand=(3.6, 3.0),
    th=(9.5, 6.2), sh=(6.0, 4.2), neck=(4.6, 4.6),
)


def v(a, length):
    r = math.radians(a)
    return (length * math.cos(r), length * math.sin(r))


def add(p, q):
    return (p[0] + q[0], p[1] + q[1])


def ang(p, q):
    return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))


def dist(p, q):
    return math.hypot(q[0] - p[0], q[1] - p[1])


def circle(c, r):
    return Point(c).buffer(r, quad_segs=24)


def capsule(a, b, ra, rb=None):
    rb = ra if rb is None else rb
    return unary_union([circle(a, ra), circle(b, rb)]).convex_hull


def hull(*circles):
    return unary_union([circle(c, r) for c, r in circles]).convex_hull


def ik(start, target, a, b, bend=1):
    """2-link IK. Returns (mid, end). bend=+1 puts the joint to the left of
    the start->target direction (counter-clockwise), -1 to the right."""
    d = dist(start, target)
    d = max(min(d, a + b - 1e-6), abs(a - b) + 1e-6)
    base = ang(start, target)
    cos_t = (a * a + d * d - b * b) / (2 * a * d)
    t = math.degrees(math.acos(max(-1, min(1, cos_t))))
    mid = add(start, v(base + bend * t, a))
    end = add(mid, v(ang(mid, target), b))
    return mid, end


# ---- figure ----------------------------------------------------------------
@dataclass
class Figure:
    """A figure built from a pose; produces named shapes."""

    view: str = "side"  # side | front
    hip: tuple = (0, 0)
    torso: float = 90  # angle hip->shoulder
    head_tilt: float = 0  # added to torso angle for the neck
    arms: dict = field(default_factory=dict)  # side -> dict(hand=(x,y), bend=±1) or (ua, fa)
    legs: dict = field(default_factory=dict)  # side -> dict(ankle=(x,y), bend=±1) or (th, sh)
    feet: dict = field(default_factory=dict)  # side -> foot angle
    hands: dict = field(default_factory=dict)  # side -> hand angle (default = forearm)
    joints: dict = field(default_factory=dict)

    def build(self):
        j = self.joints
        j["hip"] = self.hip
        j["shoulder"] = add(self.hip, v(self.torso, L["torso"]))
        j["neck"] = add(j["shoulder"], v(self.torso + self.head_tilt, L["neck"]))
        j["head"] = add(j["neck"], v(self.torso + self.head_tilt, L["head"] + 1))
        perp = self.torso - 90  # "right side of the body" in front view
        sw, hw = (17, 9) if self.view == "front" else (0, 0)
        for side, sgn in (("n", 1), ("f", -1)):
            j[f"shoulder_{side}"] = add(j["shoulder"], v(perp, sgn * sw))
            j[f"hip_{side}"] = add(self.hip, v(perp, sgn * hw))
            self._limb(side, "arm", j[f"shoulder_{side}"], self.arms.get(side), L["ua"], L["fa"])
            self._limb(side, "leg", j[f"hip_{side}"], self.legs.get(side), L["th"], L["sh"])
        return self

    def _limb(self, side, kind, start, spec, a, b):
        names = ("elbow", "wrist") if kind == "arm" else ("knee", "ankle")
        if isinstance(spec, dict):
            tgt = spec["hand"] if kind == "arm" else spec["ankle"]
            mid, end = ik(start, tgt, a, b, spec.get("bend", 1))
        else:
            a1, a2 = spec if spec else ((-90, -90))
            mid = add(start, v(a1, a))
            end = add(mid, v(a2, b))
        self.joints[f"{names[0]}_{side}"] = mid
        self.joints[f"{names[1]}_{side}"] = end

    # -- shapes --
    def arm(self, side):
        j = self.joints
        s, e, w = j[f"shoulder_{side}"], j[f"elbow_{side}"], j[f"wrist_{side}"]
        ha = self.hands.get(side, ang(e, w))
        h = add(w, v(ha, L["hand"]))
        j[f"hand_{side}"] = add(w, v(ha, L["hand"] * 0.6))
        return unary_union([
            capsule(s, e, *R["ua"]),
            capsule(e, w, *R["fa"]),
            capsule(w, h, *R["hand"]),
        ])

    def leg(self, side):
        j = self.joints
        hp, k, an = j[f"hip_{side}"], j[f"knee_{side}"], j[f"ankle_{side}"]
        parts = [capsule(hp, k, *R["th"]), capsule(k, an, *R["sh"])]
        fa = self.feet.get(side, 0 if self.view == "side" else None)
        if fa is None:  # front view foot: short, toes pointing slightly outward
            sgn = 1 if (side == "n") else -1
            parts.append(hull((an, 4.4), (add(an, (sgn * 6, -4.4)), 3.0), (add(an, (0, -4.6)), 3.0)))
        else:
            loc = lambda x, y: add(an, (x * math.cos(math.radians(fa)) - y * math.sin(math.radians(fa)),
                                        x * math.sin(math.radians(fa)) + y * math.cos(math.radians(fa))))
            parts.append(hull((an, 4.4), (loc(-3, -3.4), 3.4), (loc(15.5, -4.4), 2.6)))
        return unary_union(parts)

    def body(self):
        j = self.joints
        if self.view == "front":
            hp, sh = j["hip"], j["shoulder"]
            waist = add(hp, v(self.torso, 20))
            perp = self.torso - 90
            return hull(
                (j["shoulder_n"], 7.5), (j["shoulder_f"], 7.5),
                (add(sh, v(self.torso, -6)), 12),
                (add(waist, v(perp, 7)), 8), (add(waist, v(perp, -7)), 8),
                (j["hip_n"], 9.5), (j["hip_f"], 9.5),
            )
        hp, sh = j["hip"], j["shoulder"]
        front = self.torso - 90  # chest side
        chest = add(add(hp, v(self.torso, 34)), v(front, 2.5))
        return unary_union([
            hull((hp, 11), (add(hp, v(front, -1.5)), 11)),
            hull((add(hp, v(self.torso, 10)), 10), (chest, 12.5), (add(sh, v(front, -1)), 9.5)),
            hull((hp, 11), (add(hp, v(self.torso, 10)), 10)),
        ]).convex_hull

    def neck_head(self):
        j = self.joints
        return unary_union([capsule(j["shoulder"], j["neck"], *R["neck"]), circle(j["head"], L["head"])])


# ---- equipment -------------------------------------------------------------
def plate_end(c, r=21):
    """Barbell seen end-on: the plate disc (outline) plus a hub ring."""
    return [("fill", circle(c, r)), ("line", circle(c, 4.5).exterior)]


def dumbbell_end(c, r=8.5):
    return [("fill", circle(c, r)), ("line", circle(c, 2.8).exterior)]


def dumbbell_side(c, angle=0, length=30):
    """Dumbbell seen along its length (handle visible)."""
    half = length / 2
    p1, p2 = add(c, v(angle, -half)), add(c, v(angle, half))
    head = lambda p: Polygon([add(p, q) for q in _rot_rect(angle, 7, 18)])
    handle = capsule(add(c, v(angle, -half + 3)), add(c, v(angle, half - 3)), 2.4)
    return [("fill", unary_union([head(p1), head(p2), handle]))]


def _rot_rect(a, w, h):
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
    return [(x * ca - y * sa, x * sa + y * ca) for x, y in pts]


def rrect(x0, y0, x1, y1, r):
    return Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]).buffer(-r).buffer(r, quad_segs=12)


# ---- composition -----------------------------------------------------------
def render(layers, ground=True, ground_extend=14):
    """layers: list (back -> front) of lists of (kind, geom), kind in fill|line.
    'fill' shapes are drawn as outlines and hide things behind them.
    'line' items are plain strokes (details) that hide nothing."""
    strokes = []
    cover = Polygon()
    for layer in reversed(layers):  # front to back
        layer_fill = unary_union([g for k, g in layer if k == "fill"]) if any(k == "fill" for k, _ in layer) else Polygon()
        for kind, g in layer:
            line = g.boundary if kind == "fill" else g
            vis = line.difference(cover) if not cover.is_empty else line
            if not vis.is_empty:
                strokes.append(vis)
        if not layer_fill.is_empty:
            cover = unary_union([cover, layer_fill])
    allg = unary_union([cover] + strokes)
    minx, miny, maxx, maxy = allg.bounds
    if ground:
        g = LineString([(minx - ground_extend, 0), (maxx + ground_extend, 0)])
        strokes.append(g.difference(cover))
        minx, maxx, miny = minx - ground_extend, maxx + ground_extend, min(miny, 0)
    w, h = maxx - minx, maxy - miny
    s = min((CANVAS - 2 * PAD) / w, (CANVAS - 2 * PAD) / h, MAX_SCALE)
    ox = (CANVAS - w * s) / 2 - minx * s
    oy = (CANVAS - h * s) / 2 + maxy * s  # flip y
    paths = []
    for g in strokes:
        g = affinity.affine_transform(g, [s, 0, 0, -s, ox, oy])
        g = g.simplify(0.12)
        for part in _lines(g):
            c = list(part.coords)
            if len(c) < 2:
                continue
            closed = c[0] == c[-1]
            d = "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in (c[:-1] if closed else c)) + (" Z" if closed else "")
            paths.append(d)
    body = "\n".join(f'  <path d="{d}"/>' for d in paths)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS}" height="{CANVAS}" viewBox="0 0 {CANVAS} {CANVAS}" fill="none">\n'
        f'<g stroke="{COLOR}" stroke-width="{STROKE}" stroke-linecap="round" stroke-linejoin="round">\n{body}\n</g>\n</svg>\n'
    )


def _lines(g):
    if g.is_empty:
        return []
    if isinstance(g, LineString):
        return [g]
    if isinstance(g, MultiLineString):
        return list(g.geoms)
    if hasattr(g, "geoms"):
        out = []
        for x in g.geoms:
            out += _lines(x)
        return out
    if isinstance(g, Polygon):
        return [LineString(g.exterior.coords)]
    return []


def fig_layers(f: Figure, order=("arm_f", "leg_f", "body", "head", "leg_n", "arm_n")):
    shapes = {
        "arm_f": f.arm("f"), "arm_n": f.arm("n"),
        "leg_f": f.leg("f"), "leg_n": f.leg("n"),
        "body": f.body(), "head": f.neck_head(),
    }
    return {k: [("fill", shapes[k])] for k in order}
