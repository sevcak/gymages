"""Generic gym machines from gear parts (tubes, pads, boxes, discs). No brand shapes or logos:
square-tube frames, plain pads, a boxed weight stack, round pivots.
Each builder is sized from the athlete's joints (pivot at the knee, pads where the limbs are),
so the machine fits the pose instead of the other way round. Returns (root, pads)."""
import math

from mathutils import Vector

import gear as G


def weight_stack(base, face=(0, -1, 0), height=1.5, name="stack"):
    """Boxed weight-stack tower (guard shroud) standing at `base`, its front facing `face`."""
    b, f = Vector(base), Vector(face).normalized()
    rz = math.degrees(math.atan2(f.x, -f.y))
    objs = [G.box(b + Vector((0, 0, height / 2)), (0.36, 0.26, height), rot=(0, 0, rz), name=name + "_shroud"),
            G.box(b + Vector((0, 0, height + 0.04)), (0.42, 0.3, 0.08), rot=(0, 0, rz), name=name + "_cap", bevel=0.01),
            G.box(b + Vector((0, 0, 0.03)), (0.46, 0.36, 0.06), rot=(0, 0, rz), name=name + "_base")]
    return objs


def leg_extension(knee, shin_pad, seat_top, hip, back_deg=12, back_contact=None, name="LegExtension"):
    """Seated leg extension. knee: midpoint between the knees (pivot axis along X there);
    shin_pad: midpoint of the lower shins where the roller pushes; seat_top: seat surface height;
    hip: midpoint of the hips (for the seat and backrest). Athlete faces -Y."""
    k, sp, hp = Vector(knee), Vector(shin_pad), Vector(hip)
    objs, pads = [], []
    # seat: from just behind the knees back under the hips
    seat_front = k.y + 0.06
    seat_back = hp.y + 0.12
    seat_c = Vector((0, (seat_front + seat_back) / 2, seat_top - 0.04))
    pads.append(G.pad(seat_c, seat_back - seat_front, width=0.36, thick=0.08, name="le_seat"))
    # backrest, reclined back_deg from vertical; its front face touches back_contact (the back skin),
    # pressed 1 cm in
    a = math.radians(back_deg)
    up = Vector((0, math.sin(a), math.cos(a)))
    nf = Vector((0, -math.cos(a), math.sin(a)))      # front-face normal, toward the athlete
    thick = 0.08
    if back_contact is not None:
        c0 = Vector(back_contact) - nf * (thick / 2 - 0.01)
        # slide along the pad so its bottom edge sits just above the seat
        bottom = c0 - up * 0.31
        c0 += up * max(0.0, (seat_top + 0.03) - bottom.z) / max(up.z, 1e-3)
        back_c = Vector((0, c0.y, c0.z))
    else:
        back_c = Vector((0, seat_back + 0.02, seat_top + 0.06)) + up * 0.32
    pads.append(G.pad(back_c, 0.62, width=0.36, thick=thick, rot=(90 - back_deg, 0, 0), name="le_back"))
    seat_back = max(seat_back, back_c.y - up.y * 0.31 + 0.02)
    # frame: base rail along Y, seat post, backrest post (vertical, behind the pad)
    objs.append(G.square_tube((0, k.y - 0.35, 0.04), (0, seat_back + 0.45, 0.04), w=0.08, name="le_rail"))
    objs.append(G.square_tube((0, seat_c.y, 0.08), (0, seat_c.y, seat_top - 0.08), w=0.08, name="le_post"))
    bp = back_c - nf * (thick / 2 + 0.03)
    objs.append(G.square_tube((0, bp.y, bp.z), (0, bp.y, 0.08), w=0.07, name="le_backpost"))
    # pivot housing beside the knees (machine's right side = athlete's left, +X) and the lever
    px = 0.26
    piv = Vector((px, k.y, k.z))
    objs.append(G.disc(piv, 0.07, 0.05, axis=(1, 0, 0), name="le_cam"))
    objs.append(G.square_tube((px, k.y, 0.08), (px, k.y, k.z - 0.07), w=0.07, name="le_tower"))
    objs.append(G.square_tube((px, k.y, 0.08), (px, seat_c.y, 0.08), w=0.07, name="le_tower_foot"))
    # lever from the pivot to the roller, then a cross tube through the roller
    roll = Vector((0, sp.y, sp.z)) + (Vector((0, sp.y, sp.z)) - Vector((0, k.y, k.z))).normalized().cross(
        Vector((1, 0, 0))) * 0.0
    objs.append(G.square_tube(piv + Vector((0.035, 0, 0)), Vector((px + 0.035, roll.y, roll.z)), w=0.05, name="le_lever"))
    objs.append(G.tube((px + 0.06, roll.y, roll.z), (-0.2, roll.y, roll.z), r=0.012, name="le_axle"))
    pads.append(G.tube((-0.19, roll.y, roll.z), (0.19, roll.y, roll.z), r=0.055, name="le_roller"))
    # hand grips beside the seat
    for s in (-1, 1):
        objs.append(G.tube((s * 0.24, seat_c.y + 0.05, seat_top - 0.02), (s * 0.24, seat_c.y - 0.12, seat_top - 0.02),
                           r=0.016, name="le_handle", usage=G.GRIPPED))
        objs.append(G.square_tube((s * 0.24, seat_c.y + 0.05, seat_top - 0.02), (s * 0.24, seat_c.y + 0.05, 0.08),
                                  w=0.04, name="le_handle_post"))
    # weight stack behind-left
    objs += weight_stack((0.62, seat_back + 0.2, 0.0), face=(0, -1, 0), height=1.45, name="le_stack")
    root = G.group(name, objs + pads, Vector((0, seat_c.y, 0)))
    return root, pads, dict(handles=[Vector((s * 0.24, seat_c.y - 0.04, seat_top - 0.02)) for s in (1, -1)])
