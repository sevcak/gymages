"""Find the Blender executable on Linux, Windows or macOS.

Order: $BLENDER, `blender` on PATH, then the usual install locations (Steam, blender.org installer).
"""
import glob
import os
import pathlib
import shutil
import sys


def candidates():
    home = pathlib.Path.home()
    if sys.platform == "win32":
        pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")]
        for p in filter(None, pf):
            yield pathlib.Path(p) / "Steam/steamapps/common/Blender/blender.exe"
            # blender.org installer: "Blender Foundation/Blender 5.3/blender.exe"; newest first
            yield from (pathlib.Path(g) for g in sorted(
                glob.glob(os.path.join(p, "Blender Foundation", "Blender*", "blender.exe")), reverse=True))
    elif sys.platform == "darwin":
        yield pathlib.Path("/Applications/Blender.app/Contents/MacOS/Blender")
        yield home / "Library/Application Support/Steam/steamapps/common/Blender/Blender.app/Contents/MacOS/Blender"
    else:
        yield home / ".local/share/Steam/steamapps/common/Blender/blender"
        yield home / ".steam/steam/steamapps/common/Blender/blender"


def find_blender():
    """Path to blender, or None."""
    env = os.environ.get("BLENDER")
    if env:
        return pathlib.Path(env)
    on_path = shutil.which("blender")
    if on_path:
        return pathlib.Path(on_path)
    return next((c for c in candidates() if c.is_file()), None)


if __name__ == "__main__":
    print(find_blender() or "")
