"""Machine exercises (generic machines from machines.py)."""
import math

import bpy
from mathutils import Vector

import body as B
import gear as G
import kit
import machines as M


def _clear_leg_ik(rig, targets):
    for sd, t in targets:
        bpy.data.objects.remove(t, do_unlink=True)
        bpy.data.objects.remove(bpy.data.objects[f"Pole_leg_{sd}"], do_unlink=True)
        pb = rig.pose.bones[f"lowerleg02.{sd}"]
        for c in list(pb.constraints):
            pb.constraints.remove(c)
    kit.update()


def _seat_legs(rig, thigh_drop_deg=0.0, knee_flex_deg=25.0):
    """Seated legs from joint angles. Thighs run forward from the hip joints, tilted thigh_drop_deg
    below horizontal; the knee bends knee_flex_deg (0 = straight, never negative: knees don't bend
    backward), so the shin points thigh_drop + knee_flex below horizontal. Kneecaps face up.
    Returns the IK targets."""
    ts = []
    rb = rig.data.bones
    d, f = math.radians(thigh_drop_deg), math.radians(max(0.0, knee_flex_deg))
    for sd, s in (("L", 1), ("R", -1)):
        thigh = (rb[f"lowerleg01.{sd}"].head_local - rb[f"upperleg01.{sd}"].head_local).length
        shin = (rb[f"foot.{sd}"].head_local - rb[f"lowerleg01.{sd}"].head_local).length
        hj = kit.joint(rig, f"upperleg01.{sd}")
        tdir = Vector((0, -math.cos(d), -math.sin(d)))
        knee = Vector((s * 0.115, hj.y, hj.z)) + tdir * thigh
        sdir = Vector((0, -math.cos(d + f), -math.sin(d + f)))
        ankle = knee + sdir * shin * 0.999
        up = Vector((0, math.sin(d), -math.cos(d))).cross(Vector((1, 0, 0)))  # thigh normal
        up = up if up.z > 0 else -up
        pole = knee + up * 1.0 + (tdir + sdir).normalized() * 0.2             # kneecap side
        ts.append((sd, B.leg(rig, sd, ankle=ankle, knee=pole)))
    return ts


def leg_extension(rig, knee_flex=25.0, seat_sink_mm=10):
    """Seated leg extension, near the top of the rep: thighs resting flat on the seat (underside
    pressed ~1 cm into the pad along its length), back against the reclined pad, knees bent
    knee_flex degrees, roller on the lower shins, hands on the seat handles."""
    seat_top, back_deg = 0.52, 12
    bod = bpy.data.objects["Athlete"]
    B.orient(rig, rot=[("X", -back_deg)], hip=(0, 0.06, seat_top + 0.1))
    # provisional seat to settle on; the real machine is built around the final body
    seat = G.pad((0, 0.0, seat_top - 0.04), 0.55, width=0.36, thick=0.08, name="tmp_seat")
    drop = 0.0
    targets = _seat_legs(rig, drop, knee_flex)
    for _ in range(4):
        B.settle(rig, bod, [seat], sink=0.012)
        # tilt the thighs until the knee end of the underside touches the seat as much as the hip end
        best = None
        for cand in [drop + x for x in (-6, -4, -2, -1, 0, 1, 2, 4, 6, 8)]:
            _clear_leg_ik(rig, targets)
            targets = _seat_legs(rig, cand, knee_flex)
            gap = B.thigh_gap(bod, rig, "L", seat_top)
            far = min(g for g in gap[2:] if g is not None)
            err = abs(far + seat_sink_mm)
            if best is None or err < best[0]:
                best = (err, cand)
        drop = best[1]
        _clear_leg_ik(rig, targets)
        targets = _seat_legs(rig, drop, knee_flex)
    st = B.settle(rig, bod, [seat], sink=0.012)
    print("SETTLE", st, "thigh_drop", drop, "gap", B.thigh_gap(bod, rig, "L", seat_top))
    hip = B.hips(rig)
    bpy.data.objects.remove(seat, do_unlink=True)
    knees = [kit.joint(rig, f"lowerleg01.{sd}") for sd in "LR"]
    ankles = [kit.joint(rig, f"foot.{sd}") for sd in "LR"]
    knee_mid = (knees[0] + knees[1]) / 2
    ank_mid = (ankles[0] + ankles[1]) / 2
    shin_dir = (ank_mid - knee_mid).normalized()
    front = shin_dir.cross(Vector((1, 0, 0))).normalized()    # shin normal; the roller sits on the front
    if front.dot(Vector((0, -1, 0))) < 0:
        front = -front
    roller = knee_mid.lerp(ank_mid, 0.84) + front * (0.045 + 0.05)   # shin skin ~4.5 cm off the bone line
    # backrest: its front face against the back skin
    a = math.radians(back_deg)
    nf = Vector((0, -math.cos(a), math.sin(a)))
    skin = list(B.posed_skin(bod, every=2).values())
    back = [p for p in skin if seat_top + 0.12 < p.z < seat_top + 0.55 and abs(p.x) < 0.12]
    contact = min(back, key=lambda p: p.dot(nf))
    root, pads, info = M.leg_extension(knee_mid, roller, seat_top, hip, back_deg=back_deg,
                                       back_contact=contact)
    for (sd, s), h in zip((("L", 1), ("R", -1)), info["handles"]):
        t = B.arm(rig, sd, h + Vector((0, 0, 0.05)), (s * 0.5, hip.y + 0.3, hip.z + 0.2))
        g = kit.grip_bar(rig, sd, t, tuple(h), bar_axis=(0, 1, 0), palm_dir=(-s, 0, -0.3), finger_dir=(0, 0, -1))
        print("GRIP", sd, g)
    B.look(rig, pitch=6)
    return dict(yaw=-82, pitch=4, target=(0, -0.15, 0.75))