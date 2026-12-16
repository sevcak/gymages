"""One review round of the final photo-posed art: archive, re-render the open items, write the review page.

    python tools/review_round.py refs/feedback/round4.txt            # next round from that feedback
    python tools/review_round.py refs/feedback/round4.txt --no-render # only rewrite the review page
    python tools/review_round.py --all                                # page with every exercise (first round)

The feedback file is the text the review page exports, one line per exercise:
    <slug>: pose=<ok|fix|wrong|-> gear=<ok|fix|wrong|-> [| note]
Open items = every slug whose line is not `pose=ok gear=ok`. Approved items are not shown or re-rendered again.

The round number is taken from the file name (round4.txt -> this is round 5). Steps:
  1. copy the open items' current renders to build/photo_art/round<N-1>/ (the "previous" column);
  2. delete them from build/photo_art/ and re-render with tools/photo_render.py (PREV=round<N-1>);
  3. write build/photo_art/review/index.html: photo | round N-1 | round N, the last note under each,
     ok/fix/wrong buttons for pose and gear, marks kept in localStorage (new key every round), Export.
Afterwards copy approved art into final/ with tools/review_round.py --finalize.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
ART = ROOT / "build" / "photo_art"
PAGE = ART / "review" / "index.html"


def parse(path):
    out = {}
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*([a-z0-9-]+):\s*pose=(\S+)\s+gear=(\S+)\s*(?:\|\s*(.*))?$", line)
        if m:
            out[m.group(1)] = dict(pose=m.group(2), gear=m.group(3), note=(m.group(4) or "").strip())
    return out


def write_page(slugs, notes, rnd):
    html = TEMPLATE.replace("__ROUND__", str(rnd)).replace("__PREV__", str(rnd - 1))
    html = html.replace("__SLUGS__", json.dumps(slugs)).replace("__NOTES__", json.dumps(notes))
    html = html.replace("__BUST__", str(int(time.time())))     # browsers cache the sheet PNGs otherwise
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_text(html, encoding="utf-8")
    print("PAGE", PAGE, len(slugs), "exercises, round", rnd)


def finalize():
    """Copy every current render into final/svg and final/png as <slug>.svg / <slug>.png."""
    n = 0
    for ext in ("svg", "png"):
        (ROOT / "final" / ext).mkdir(parents=True, exist_ok=True)
        for f in sorted(ART.glob(f"*_1.{ext}")):
            shutil.copy2(f, ROOT / "final" / ext / f"{f.name[:-len(ext) - 3]}.{ext}")
            n += 1
    print("FINAL", n, "files ->", ROOT / "final")


def main(args):
    if "--finalize" in args:
        return finalize()
    mapping = json.loads((ROOT / "refs/photos/mapping.json").read_text(encoding="utf-8"))
    every = [k for k, v in mapping.items() if not k.startswith("_") and (v.get("id") or v.get("files"))]
    if "--all" in args:
        return write_page(sorted(every), {}, 1)
    fb = next(a for a in args if not a.startswith("--"))
    m = re.search(r"(\d+)", pathlib.Path(fb).stem)
    if not m:
        sys.exit("feedback file must be named round<N>.txt")
    prev_round = int(m.group(1))
    rnd = prev_round + 1
    items = parse(fb)
    open_ = sorted(s for s, x in items.items() if not (x["pose"] == "ok" and x["gear"] == "ok"))
    notes = {s: f"pose={items[s]['pose']} gear={items[s]['gear']}" + (f" | {items[s]['note']}" if items[s]["note"] else "")
             for s in open_}
    if not open_:
        print("Everything is approved. Run --finalize.")
        return
    if "--no-render" not in args:
        keep = ART / f"round{prev_round}"
        keep.mkdir(parents=True, exist_ok=True)
        for s in open_:
            for f in ART.glob(f"{s}_1.*"):
                shutil.copy2(f, keep / f.name)
                f.unlink()
        env = dict(__import__("os").environ, PREV=f"round{prev_round}")
        py = sys.executable
        subprocess.run([py, str(ROOT / "tools/photo_render.py"), "--jobs", "6", *open_], env=env, check=True)
    write_page(open_, notes, rnd)


TEMPLATE = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>gymages - final art review, round __ROUND__</title>
<style>
body{font:14px system-ui,sans-serif;margin:16px;background:#1d1d1f;color:#eee}
h1{font-size:18px;margin:0 0 4px}
.bar{position:sticky;top:0;background:#1d1d1fee;padding:8px 0;z-index:2;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.ex{margin:18px 0;padding:10px;border:1px solid #444;border-radius:8px}
.ex.done{border-color:#3a3}
.ex img{max-width:100%;display:block;margin-top:6px}
.grp{display:inline-flex;gap:4px;margin-right:14px;align-items:center}
button{font:inherit;padding:3px 9px;border-radius:6px;border:1px solid #666;background:#333;color:#eee;cursor:pointer}
button.on{background:#5a5a5a;border-color:#ddd}
input{font:inherit;width:460px;background:#2a2a2c;color:#eee;border:1px solid #555;border-radius:6px;padding:4px}
textarea{width:100%;height:140px;background:#2a2a2c;color:#eee}
.meta{color:#aaa;max-width:1100px}
.links a{color:#8cf;margin-right:10px}
</style></head><body>
<h1>Final art review, round __ROUND__ (open items only): photo | round __PREV__ | round __ROUND__</h1>
<div class="meta">Rate the <b>pose</b> and the <b>equipment</b> separately:
<b>ok</b> = good enough, <b>fix</b> = right idea but needs fixing (say what in the note), <b>wrong</b> = start over (wrong photo or source, wrong kind of machine).
Marks are saved in this browser. Press "Export" and paste the text into the chat (or save it as refs/feedback/round__ROUND__.txt).</div>
<div class="bar"><span id="count"></span><button onclick="exp()">Export</button><button onclick="onlyTodo=!onlyTodo;render()">toggle: only unrated</button></div>
<textarea id="out" style="display:none"></textarea>
<div id="list"></div>
<script>
const slugs=__SLUGS__;
const K='gymages-art-review-__ROUND__';const PREV=__NOTES__;let st=JSON.parse(localStorage.getItem(K)||'{}');let onlyTodo=false;
const save=()=>{localStorage.setItem(K,JSON.stringify(st));count()};
const done=x=>x&&x.pose&&x.gear;
function count(){document.getElementById('count').textContent=slugs.filter(s=>done(st[s])).length+' / '+slugs.length+' rated'}
function set(s,k,v){st[s]=st[s]||{};st[s][k]=st[s][k]===v?'':v;save();render()}
function note(s,v){st[s]=st[s]||{};st[s].n=v;save()}
function btns(s,k,x){return `<span class=grp>${k}: `+['ok','fix','wrong'].map(v=>`<button class="${x[k]===v?'on':''}" onclick="set('${s}','${k}','${v}')">${v}</button>`).join('')+'</span>'}
function render(){const L=document.getElementById('list');L.innerHTML='';
 for(const s of slugs){const x=st[s]||{};if(onlyTodo&&done(x))continue;
  const d=document.createElement('div');d.className='ex'+(done(x)?' done':'');
  d.innerHTML=`<b>${s}</b>&nbsp;&nbsp; ${btns(s,'pose',x)} ${btns(s,'gear',x)}
  <input placeholder="note: what's wrong / what it should look like" value="${(x.n||'').replace(/"/g,'&quot;')}" onchange="note('${s}',this.value)">
  <span class=links><a href="../${s}_1.svg" target=_blank>svg</a></span>
  <div style="color:#aaa;margin-top:4px">round __PREV__: ${PREV[s]||'(none)'}</div><img loading=lazy src="${s}.png?r=__BUST__">`;L.appendChild(d)}count()}
function exp(){const o=document.getElementById('out');o.style.display='block';
 o.value=slugs.map(s=>{const x=st[s]||{};return `${s}: pose=${x.pose||'-'} gear=${x.gear||'-'}${x.n?' | '+x.n:''}`}).join('\n');o.select()}
render();
</script></body></html>
"""

if __name__ == "__main__":
    main(sys.argv[1:])
