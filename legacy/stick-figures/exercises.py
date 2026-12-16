"""Pilot exercise poses. Run: .venv/bin/python tools/exercises.py

Poses are original drawings authored from the dataset's text data
(name, equipment, instruction steps) — not traced from any media.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from figure import (Figure, L, add, capsule, circle, dumbbell_end, dumbbell_side,  # noqa: E402
                    fig_layers, plate_end, render, rrect, v)

OUT = pathlib.Path(__file__).resolve().parent / "svg"
ANKLE_Y = 7.4  # ankle height when the foot is flat on the ground


def leg_height(th, sh):
    return -(v(th, L["th"])[1] + v(sh, L["sh"])[1])


def ordered(layers, order):
    return [layers[k] if isinstance(k, str) else k for k in order]


# ---------------------------------------------------------------------------
def barbell_full_squat():
    th, sh = -12, -112
    hip = (-v(th, L["th"])[0] - v(sh, L["sh"])[0], ANKLE_Y + leg_height(th, sh))
    f = Figure(hip=hip, torso=62, head_tilt=-22, legs={"n": (th, sh), "f": (th - 4, sh + 2)})
    f.build()
    sh_pt = f.joints["shoulder"]
    bar = add(add(sh_pt, v(62 + 90, 8)), v(62, -5))  # on the upper back
    f.arms = {"n": {"hand": add(bar, (5, -1)), "bend": 1}, "f": {"hand": add(bar, (3, 0)), "bend": 1}}
    f.build()
    lay = fig_layers(f)
    return render(ordered(lay, ["arm_f", "leg_f", "body", "head", "leg_n", "arm_n", plate_end(bar)]))


def barbell_deadlift():
    th, sh = -22, -100
    hip = (-v(th, L["th"])[0] - v(sh, L["sh"])[0] - 2, ANKLE_Y + leg_height(th, sh))
    f = Figure(hip=hip, torso=36, head_tilt=20, legs={"n": (th, sh), "f": (th - 3, sh + 2)})
    f.build()
    bar = (9, 21)
    f.arms = {"n": {"hand": add(bar, (0, 3)), "bend": 1}, "f": {"hand": add(bar, (-1, 3)), "bend": 1}}
    f.build()
    lay = fig_layers(f)
    return render(ordered(lay, ["arm_f", "leg_f", "body", "head", "leg_n", "arm_n", plate_end(bar)]))


def barbell_bench_press():
    pad_top = 44
    hip = (0, pad_top + 10.5)
    f = Figure(hip=hip, torso=180, head_tilt=0,
               legs={"n": {"ankle": (52, ANKLE_Y), "bend": 1}, "f": {"ankle": (46, ANKLE_Y), "bend": 1}})
    f.build()
    shp = f.joints["shoulder"]
    bar = add(shp, (9, 58))
    f.arms = {"n": {"hand": add(bar, (0, -2)), "bend": 1}, "f": {"hand": add(bar, (-1, -2)), "bend": 1}}
    f.feet = {"n": 0, "f": 0}
    f.build()
    lay = fig_layers(f)
    bench = [("fill", rrect(-92, pad_top - 11, 22, pad_top, 3.5)),
             ("fill", rrect(-80, 0, -72, pad_top - 11, 1)),
             ("fill", rrect(4, 0, 12, pad_top - 11, 1))]
    return render(ordered(lay, ["leg_f", bench, "arm_f", "body", "head", "leg_n", "arm_n", plate_end(bar)]))


def pull_up():
    hip = (0, 0)
    bar_y = 72
    f = Figure(view="front", hip=hip, torso=90,
               legs={"n": (-88, -95), "f": (-92, -85)})
    f.build()
    f.arms = {"n": {"hand": (30, bar_y), "bend": -1}, "f": {"hand": (-30, bar_y), "bend": 1}}
    f.build()
    lay = fig_layers(f, order=("leg_f", "leg_n", "body", "arm_f", "arm_n", "head"))
    bar = [("fill", capsule((-58, bar_y + 1), (58, bar_y + 1), 3.2))]
    posts = [("fill", rrect(-64, -40, -58, bar_y + 6, 1.5)), ("fill", rrect(58, -40, 64, bar_y + 6, 1.5))]
    return render([posts, lay["leg_f"], lay["leg_n"], lay["body"], lay["head"], bar, lay["arm_f"], lay["arm_n"]],
                  ground=False)


def dumbbell_biceps_curl():
    f = Figure(hip=(0, ANKLE_Y + L["th"] + L["sh"]), torso=90,
               legs={"n": (-90, -90), "f": (-92, -88)},
               arms={"n": (-86, 62), "f": (-88, 66)})
    f.build()
    lay = fig_layers(f)
    arm_n = f.arm("n")
    db_n = dumbbell_end(f.joints["hand_n"])
    db_f = dumbbell_end(add(f.joints["hand_f"], (-1, 1)))
    return render(ordered(lay, [db_f, "arm_f", "leg_f", "body", "head", "leg_n", "arm_n", db_n]))


def dumbbell_lateral_raise():
    f = Figure(view="front", hip=(0, ANKLE_Y + L["th"] + L["sh"]), torso=90,
               legs={"n": (-88, -90), "f": (-92, -90)},
               arms={"n": (2, -6), "f": (178, 186)})
    f.build()
    lay = fig_layers(f, order=("leg_f", "leg_n", "body", "arm_f", "arm_n", "head"))
    f.arm("n"), f.arm("f")
    dn = dumbbell_end(f.joints["hand_n"])
    df = dumbbell_end(f.joints["hand_f"])
    return render([lay["leg_f"], lay["leg_n"], lay["body"], lay["head"], df, lay["arm_f"], dn, lay["arm_n"]])


def dumbbell_standing_overhead_press():
    f = Figure(view="front", hip=(0, ANKLE_Y + L["th"] + L["sh"]), torso=90,
               legs={"n": (-87, -90), "f": (-93, -90)})
    f.build()
    sn, sf = f.joints["shoulder_n"], f.joints["shoulder_f"]
    f.arms = {"n": {"hand": add(sn, (8, 54)), "bend": -1}, "f": {"hand": add(sf, (-8, 54)), "bend": 1}}
    f.hands = {"n": 90, "f": 90}
    f.build()
    lay = fig_layers(f, order=("leg_f", "leg_n", "body", "arm_f", "arm_n", "head"))
    f.arm("n"), f.arm("f")
    dn = dumbbell_side(add(f.joints["hand_n"], (0, 1)), angle=0, length=28)
    df = dumbbell_side(add(f.joints["hand_f"], (0, 1)), angle=0, length=28)
    return render([lay["leg_f"], lay["leg_n"], lay["body"], lay["head"], lay["arm_f"], lay["arm_n"], df, dn])


def push_up():
    f = Figure(hip=(0, 0), torso=-8 + 180 - 180 + 12, head_tilt=-4,
               feet={"n": -78, "f": -78})
    # body is a straight line from shoulders to ankles, ~12° above horizontal
    tilt = 12
    f.torso = tilt
    hip = (0, 0)
    knee = add(hip, v(180 + tilt, L["th"]))
    ankle = add(knee, v(180 + tilt, L["sh"]))
    lift = ANKLE_Y + 9 - ankle[1]  # standing on the toes
    f.hip = (0, lift)
    f.legs = {"n": (180 + tilt, 180 + tilt), "f": (180 + tilt + 1, 180 + tilt - 1)}
    f.build()
    sh = f.joints["shoulder"]
    f.arms = {"n": {"hand": (sh[0] + 3, 3.6), "bend": -1}, "f": {"hand": (sh[0] + 1, 3.6), "bend": -1}}
    f.hands = {"n": 0, "f": 0}
    f.build()
    lay = fig_layers(f)
    return render(ordered(lay, ["arm_f", "leg_f", "body", "head", "leg_n", "arm_n"]))


def dumbbell_lunge():
    # front (near) leg: shin vertical, thigh horizontal; back knee just off the floor
    th_n, sh_n = -4, -90
    hip = (-v(th_n, L["th"])[0], ANKLE_Y + leg_height(th_n, sh_n))
    f = Figure(hip=hip, torso=90, legs={"n": (th_n, sh_n), "f": {"ankle": (hip[0] - 46, ANKLE_Y + 9), "bend": 1}},
               feet={"n": 0, "f": -40},
               arms={"n": (-88, -90), "f": (-92, -90)})
    f.build()
    lay = fig_layers(f)
    f.arm("n"), f.arm("f")
    dn = dumbbell_end(add(f.joints["hand_n"], (0, -2)))
    df = dumbbell_end(add(f.joints["hand_f"], (-1, -2)))
    return render(ordered(lay, [df, "arm_f", "leg_f", "body", "head", "leg_n", "arm_n", dn]))


def crunch_floor():
    hip = (0, 10.5)
    f = Figure(hip=hip, torso=150, head_tilt=-15,
               legs={"n": {"ankle": (40, ANKLE_Y), "bend": 1}, "f": {"ankle": (36, ANKLE_Y), "bend": 1}})
    f.build()
    head = f.joints["head"]
    behind = add(head, v(150 + 90 + 180 - 15, 0))  # head center
    tgt = add(head, v(150 - 15 + 180 - 40, 8))  # behind the head
    f.arms = {"n": {"hand": tgt, "bend": -1}, "f": {"hand": add(tgt, (-1, -1)), "bend": -1}}
    f.build()
    lay = fig_layers(f)
    return render(ordered(lay, ["leg_f", "arm_f", "body", "leg_n", "arm_n", "head"]))


PILOT = {
    "0043": ("barbell full squat", barbell_full_squat),
    "0032": ("barbell deadlift", barbell_deadlift),
    "0025": ("barbell bench press", barbell_bench_press),
    "0652": ("pull-up", pull_up),
    "0294": ("dumbbell biceps curl", dumbbell_biceps_curl),
    "0334": ("dumbbell lateral raise", dumbbell_lateral_raise),
    "0426": ("dumbbell standing overhead press", dumbbell_standing_overhead_press),
    "0662": ("push-up", push_up),
    "0336": ("dumbbell lunge", dumbbell_lunge),
    "0274": ("crunch floor", crunch_floor),
}


def slug(name):
    return "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-").replace("--", "-")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    only = sys.argv[1:]
    manifest = []
    for ex_id, (name, fn) in PILOT.items():
        fname = f"{ex_id}-{slug(name)}.svg"
        manifest.append({"id": ex_id, "name": name, "file": fname})
        if only and ex_id not in only:
            continue
        (OUT / fname).write_text(fn())
        print("wrote", fname)
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
