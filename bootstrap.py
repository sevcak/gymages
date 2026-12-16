"""One-shot setup for a fresh clone, on Windows, Linux or macOS. Safe to re-run.

    python bootstrap.py                              # Windows: py bootstrap.py
    python bootstrap.py --blender "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe"

Does:
  1. .venv with the Python deps (numpy, shapely) and the Blender MCP server (blender-mcp)
  2. checks Blender >= 5.1; installs the MPFB 2 add-on from extensions.blender.org if missing
  3. installs and enables Blender Lab's MCP add-on in Blender (unless it is already there)
  4. writes .mcp.json (gitignored, absolute paths) so Claude Code gets the `blender` MCP server
Only needs Python 3.10+ and git.
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import venv

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
from blender_path import find_blender  # noqa: E402

# Blender Lab MCP (projects.blender.org/lab/blender_mcp), pinned to the commit this repo was built with
MCP_REPO = "https://projects.blender.org/lab/blender_mcp.git"
MCP_REV = "dbbf836"
MCP_DIR = ROOT / "third_party" / "blender_mcp"
WIN = sys.platform == "win32"
VENV = ROOT / ".venv"
VBIN = VENV / ("Scripts" if WIN else "bin")
EXE = ".exe" if WIN else ""


def say(msg):
    print(f"==> {msg}", flush=True)


def warn(msg):
    print(f"!!  {msg}", flush=True)


def run(*cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, text=True, encoding="utf-8", errors="replace", **kw)


def blender_out(blender, *args):
    return run(blender, *args, capture_output=True).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--blender", help="path to the blender executable (default: $BLENDER, PATH, usual installs)")
    a = ap.parse_args()

    if sys.version_info < (3, 10):
        sys.exit("Python 3.10+ needed")
    if not shutil.which("git"):
        sys.exit("git not found on PATH")

    # --- Blender -------------------------------------------------------------
    blender = pathlib.Path(a.blender) if a.blender else find_blender()
    if not blender or not blender.is_file():
        sys.exit("Blender not found. Install Blender 5.3 (blender.org or Steam) and rerun with\n"
                 "  python bootstrap.py --blender <path to blender executable>")
    blender = blender.resolve()
    ver = next((ln.split()[1] for ln in blender_out(blender, "--version").splitlines()
                if ln.startswith("Blender ")), "?")
    say(f"Blender {ver} at {blender}")
    try:
        if tuple(int(x) for x in ver.split(".")[:2]) < (5, 1):
            warn(f"Blender {ver}: the MCP add-on needs >= 5.1; the art was made with 5.3.1")
    except ValueError:
        warn(f"could not read the Blender version ({ver})")

    # --- Python venv -----------------------------------------------------------
    say("Python venv (.venv)")
    if not (VBIN / f"python{EXE}").exists():
        venv.create(VENV, with_pip=True)
    py = VBIN / f"python{EXE}"
    run(py, "-m", "pip", "install", "-q", "--upgrade", "pip")
    run(py, "-m", "pip", "install", "-q", "-r", ROOT / "requirements.txt")

    # --- Blender MCP server ---------------------------------------------------------
    say(f"Blender MCP server ({MCP_REV})")
    if not (MCP_DIR / ".git").exists():
        MCP_DIR.parent.mkdir(exist_ok=True)
        run("git", "clone", "-q", MCP_REPO, MCP_DIR)
    try:
        run("git", "-C", MCP_DIR, "fetch", "-q", "origin")
    except subprocess.CalledProcessError:
        warn(f"could not fetch {MCP_REPO}, using the existing checkout")
    run("git", "-C", MCP_DIR, "-c", "advice.detachedHead=false", "checkout", "-q", MCP_REV)
    run(py, "-m", "pip", "install", "-q", MCP_DIR / "mcp")
    mcp_exe = VBIN / f"blender-mcp{EXE}"

    # --- Blender add-ons --------------------------------------------------------------
    out = blender_out(blender, "-b", "--python-expr",
                      'import bpy; print("EXT=" + bpy.utils.user_resource("EXTENSIONS"))')
    ext = pathlib.Path(next(ln[4:] for ln in out.splitlines() if ln.startswith("EXT=")))
    mpfb = sorted(ext.glob("*/mpfb"))
    if mpfb:
        say(f"MPFB found: {mpfb[0]}")
    else:
        say("Installing MPFB 2 from extensions.blender.org (the athlete was built with 2.0.18)")
        try:
            blender_out(blender, "-b", "--online-mode", "--command", "extension", "install", "-s", "-e", "mpfb")
        except subprocess.CalledProcessError:
            warn('MPFB install failed. In Blender: Edit > Preferences > Get Extensions, search "MPFB", '
                 "Install, then rerun bootstrap.py")
    mcp_addon = sorted(ext.glob("*/mcp"))
    if mcp_addon:
        say(f"Blender MCP add-on found: {mcp_addon[0]}")
    else:
        say("Installing the Blender MCP add-on")
        dist = ROOT / "third_party" / "dist"
        dist.mkdir(parents=True, exist_ok=True)
        blender_out(blender, "-b", "--command", "extension", "build",
                    "--source-dir", MCP_DIR / "addon" / "blender_mcp_addon", "--output-dir", dist)
        zips = sorted(dist.glob("mcp-*.zip"))
        if not zips:
            sys.exit("building the MCP add-on failed")
        run(blender, "-b", "--command", "extension", "install-file", "-r", "user_default", "-e", zips[-1])

    # --- .mcp.json for Claude Code ---------------------------------------------------
    say("Writing .mcp.json")
    cfg = {"mcpServers": {"blender": {
        "type": "stdio", "command": str(mcp_exe), "args": [],
        "env": {"BLENDER_PATH": str(blender), "BLENDER_MCP_PORT": "9876"}},
        # Figma's remote server (OAuth on first use): uploads the final SVGs, see the gymages-art-review skill
        "figma": {"type": "http", "url": "https://mcp.figma.com/mcp"}}}
    (ROOT / ".mcp.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    # --- Optional CLI tools ---------------------------------------------------------
    for t in ("rsvg-convert", "magick"):
        if not shutil.which(t):
            warn(f"{t} missing (needed for PNG previews and contact sheets): install "
                 + ("librsvg and ImageMagick (e.g. `winget install ImageMagick.ImageMagick`, "
                    "`scoop install rsvg-convert`)" if WIN else "librsvg and ImageMagick"))

    setenv = f'$env:BLENDER = "{blender}"' if WIN else f'export BLENDER="{blender}"'
    b = "& $env:BLENDER" if WIN else '"$BLENDER"'
    vpy = r".venv\Scripts\python" if WIN else ".venv/bin/python"
    print(f"""
Done.
  * Start Blender normally: the MCP add-on starts its bridge on port 9876 by itself
    (Edit > Preferences > Add-ons > MCP to check).
  * Start Claude Code in this folder and approve the "blender" and "figma" servers from .mcp.json
    (figma asks you to log in once; only needed to upload art to Figma).
  * Build the athlete once (about a minute){' (PowerShell)' if WIN else ''}:
      {setenv}
      {b} -b --python tools/blender/build_human.py
      {b} -b --python tools/blender/prep_athlete.py
  * Render a pose:  {b} -b --python tools/blender/render.py -- squat_standing
  * Python tools:   {vpy} tools/photo_render.py ...
  * Photo poses (optional) need ComfyUI + SAM 3D Body, see README.md.""")


if __name__ == "__main__":
    main()
