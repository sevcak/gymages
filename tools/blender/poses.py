"""Exercise poses. Each function poses the rig, adds equipment, returns camera spec.

World: Z up, metres, athlete faces -Y, his left = +X. Rest joints (approx):
hip 1.01, shoulder joint (upperarm01) x±0.22 z1.49, neck 1.60, head 1.70, knee 0.54, ankle 0.08.
Grips: palm_dir = direction the palm faces (toward the bar), finger_dir = where the
straight fingers would point before wrapping.
"""
import kit


def squat_standing(rig):
    """Barbell back squat, start position: bar on the traps, wide grip.
    Hands behind the bar, palms forward, fingers up and over it."""
    bar = (0, 0.075, 1.53)
    kit.barbell(bar)
    for side, s in (("L", 1), ("R", -1)):
        # elbows down and back under the bar
        t = kit.ik(rig, side, "arm", (s * 0.42, 0.12, 1.45), (s * 0.44, 0.6, 0.5))
        info = kit.grip_bar(rig, side, t, (s * 0.45, bar[1], bar[2]), palm_dir=(0, -1, 0), finger_dir=(0, 0, 1))
        print("GRIP", side, info)
    return dict(yaw=-18, pitch=6)


def deadlift_lockout(rig):
    """Barbell deadlift, top position: standing tall, bar at the thighs, overhand grip.
    Palms face the thighs, fingers down and around the bar."""
    bar = (0, -0.17, 0.858)  # where straight arms hold it
    kit.barbell(bar)
    for side, s in (("L", 1), ("R", -1)):
        t = kit.ik(rig, side, "arm", (s * 0.24, -0.20, 0.90), (s * 0.3, 0.5, 1.2))
        info = kit.grip_bar(rig, side, t, (s * 0.24, bar[1], bar[2]), palm_dir=(0, 1, 0), finger_dir=(0, 0, -1))
        print("GRIP", side, info)
    return dict(yaw=-38, pitch=8)


def find(name):
    """A pose function by name: here, or in any tools/blender/poses_<group>.py module."""
    import importlib
    import pathlib
    if name.startswith("photo:"):          # photo:<slug>:<frame> -> poses_photo.build
        import poses_photo
        _, slug, frame = name.split(":")
        return lambda rig: poses_photo.build(rig, slug, int(frame))
    if name in globals() and callable(globals()[name]):
        return globals()[name]
    for p in sorted(pathlib.Path(__file__).parent.glob("poses_*.py")):
        mod = importlib.import_module(p.stem)
        fn = getattr(mod, name, None)
        if callable(fn):
            return fn
    raise KeyError(f"no pose named {name!r}")
