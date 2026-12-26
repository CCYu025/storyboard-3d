"""把一場戲整理成交接包：分鏡圖、灰模、深度圖、機位資料與腳本。

用法: python -m src.export scenes/mv010      （需先完成 src.cli 渲染與 src.astra paint）
"""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from . import astra, motion
from .camera import ASPECT, SENSOR, make_camera
from .sheet import label, timed
from .solve import solve
from .spec import ROOT, SpecError, load, staged


def _r(v):
    return [round(float(x), 3) for x in v]


def refs(spec, shot):
    """這一鏡要參考的設定圖（repo 相對路徑）。"""
    seen = astra.visible(spec, shot)
    base = astra.DESIGNS.parent
    out = [p for c in seen for p in (astra.wardrobe(shot, c), base / c / "expressions.png", base / c / "outfit.png")]
    out += [base / "extras.png"] if set(seen) & set(astra.EXTRAS) else []
    out += [base / "animals.png"] if set(seen) & set(astra.ANIMALS) else []
    out.append(astra._place_ref(spec, shot)[1])
    return seen, [str(p.relative_to(ROOT)) for p in out if p.exists()]


def shot_data(full):
    rows = []
    for s, a, b in timed(full["shots"]):
        spec = staged(full, s.get("state"))
        ents = solve(spec)
        cam, (seen, pics) = make_camera(s, ents), refs(spec, s)
        i = s["id"]
        rows.append({
            "id": i, "title": s.get("title", ""), "start": round(a, 3), "end": round(b, 3), "seconds": round(b - a, 3), "beats": s.get("counts"),
            "framing": label(s), "action": s.get("action", ""), "camera_move": s.get("move", ""), "emotion": s.get("emotion", ""),
            "music": s.get("music", ""), "transition": s.get("cut", ""), "dialogue": s.get("dialogue", ""),
            "location": spec["scene"]["set"], "blocking_state": s.get("state") or "initial",
            "camera": {"position": _r(cam.pos), "target": _r(cam.target), "lens_mm": cam.lens, "sensor_mm": SENSOR, "aspect": round(ASPECT, 4)},
            "visible": {c: {"position": _r(ents[c].pos), "yaw_deg": round(float(np.degrees(ents[c].yaw)), 1)} for c in seen},
            "keyframe": f"boards/{i}.jpg", "clay": f"clay/{i}.jpg", "depth": f"depth/{i}.png", "reference_images": pics})
    return rows


def add_motion(scene_dir, rows, src, out):
    """補上運鏡：起訖機位、逐格路徑、分段演出、提示詞、標示圖與 3D 預演。"""
    path, md = {"fps": 24, "units": "meters, Z up; lens in mm on 36mm sensor", "shots": {}}, ["# 逐鏡影片提示詞", "",
          "輸入圖用 `boards/<鏡號>.jpg` 當第一格。提示詞整段貼上即可。", ""]
    for d in ("boards", "end", "clips"):
        shutil.copytree(src / "motion" / d, out / "motion" / d)
    shutil.copy(src / "motion/previs.mp4", out / "motion")
    for r, sh in zip(rows, motion.shots(scene_dir)):
        sec, i, end = r["seconds"] / sh.beats, r["id"], sh.at(sh.beats)[0]
        r["camera_move"] = motion.describe(sh)
        r["camera_end"] = {"position": _r(end.pos), "target": _r(end.target), "lens_mm": end.lens}
        r["move_seconds"] = [round(b * sec, 2) for b in sh.m["when"]] if "when" in sh.m else None
        r["performance"] = [{"from": round(a * sec, 2), "to": round(b * sec, 2), "action": x} for a, b, x in sh.m["beats"]]
        r["video_prompt"] = motion.prompt(sh)
        r["motion"] = {"diagram": f"motion/boards/{i}.jpg", "end_clay": f"motion/end/{i}.jpg", "previs": f"motion/clips/{i}.mp4"}
        n, frames = round(r["seconds"] * 24), []
        for k in range(n):
            c, _, focus = sh.at(k / (n - 1) * sh.beats)
            frames.append({"position": _r(c.pos), "target": _r(c.target), **({"focus_m": round(focus, 3)} if focus else {})})
        path["shots"][i] = {"lens_mm": sh.cam.lens, "frames": frames}
        md += [f"## {i} {r['title']}（{r['seconds']:.1f} 秒）", "", "```text", r["video_prompt"], "```", ""]
    (out / "motion/camera_path.json").write_text(json.dumps(path, separators=(",", ":")), encoding="utf-8")
    (out / "motion/prompts.md").write_text("\n".join(md), encoding="utf-8")


def animatic(rows, out):
    """依秒數把關鍵格串成影片，有試聽配樂就一起放進去；沒有 ffmpeg 就略過。"""
    guide = out / "music/guide.mp3"
    audio = ["-i", str(guide), "-c:a", "aac", "-b:a", "192k"] if guide.exists() else []
    if not shutil.which("ffmpeg"):
        return print("找不到 ffmpeg，略過 animatic.mp4")
    with tempfile.TemporaryDirectory() as tmp:
        lst = Path(tmp) / "list.txt"
        body = "".join(f"file '{(out / r['keyframe']).resolve()}'\nduration {r['seconds']}\n" for r in rows)
        lst.write_text(body + f"file '{(out / rows[-1]['keyframe']).resolve()}'\n", encoding="utf-8")   # concat 規則：最後一張要重複
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), *audio, "-vf", "scale=1280:720,fps=24,format=yuv420p",
                        "-t", str(rows[-1]["end"]), "-c:v", "libx264", "-crf", "23", "-movflags", "+faststart", str(out / "animatic.mp4")], check=True)


def write(scene_dir):
    full = load(scene_dir)
    sid, scene = full["scene"]["id"], full["scene"]
    src, out = ROOT / "output" / sid, ROOT / "handoff" / sid
    missing = [f"{s['id']}_{k}.png" for s in full["shots"] for k in ("final", "clay", "depth") if not (src / f"{s['id']}_{k}.png").exists()]
    if missing:
        raise SpecError("交接包缺少圖片: " + ", ".join(missing))
    if out.exists():
        shutil.rmtree(out)                  # 整包重建，避免殘留已刪除的鏡頭
    for d in ("boards", "clay", "depth", "topview", "blend"):
        (out / d).mkdir(parents=True)
    rows = shot_data(full)
    for r in rows:
        for k, d in (("final", "boards"), ("clay", "clay")):
            with Image.open(src / f"{r['id']}_{k}.png") as im:
                im.convert("RGB").save(out / d / f"{r['id']}.jpg", quality=93)
        shutil.copy(src / f"{r['id']}_depth.png", out / "depth")
        (out / "depth" / f"{r['id']}_depth.png").rename(out / "depth" / f"{r['id']}.png")
    for p in src.glob("topview*.png"):
        shutil.copy(p, out / "topview")
    for n in dict.fromkeys(s.get("state") or "scene" for s in full["shots"]):
        shutil.copy(src / f"{n}.blend", out / "blend")
    if (Path(scene_dir) / "music").is_dir():
        shutil.copytree(Path(scene_dir) / "music", out / "music")
    if (ROOT / scene_dir / "motion.yaml").exists():
        add_motion(scene_dir, rows, src, out)
    animatic(rows, out)
    data = {"id": sid, "title": scene["title"], "bpm": scene.get("bpm"), "total_seconds": rows[-1]["end"],
            "units": "meters, Z up, north=+Y, east=+X", "shots": rows}
    (out / "shotlist.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    keys = ["id", "title", "start", "end", "seconds", "beats", "framing", "action", "camera_move", "emotion", "music", "transition", "location", "keyframe", "video_prompt"]
    with open(out / "shotlist.csv", "w", newline="", encoding="utf-8-sig") as f:      # utf-8-sig：Excel 開啟不亂碼
        w = csv.DictWriter(f, keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    md = [f"# {scene['title']}｜分鏡腳本", "", f"{rows[-1]['end']:.1f} 秒｜{len(rows)} 鏡｜{scene.get('bpm')} BPM｜只有音樂，沒有對白", "",
          "圖上標示：綠框 = 開始畫面，紅框 = 結束畫面，黃箭頭 = 人物走位，藍圈 1→2 = 焦點轉移。沒有紅框代表攝影機不動。", ""]
    for r in rows:
        acts = [f"  - {x['from']:.1f}–{x['to']:.1f} 秒：{x['action']}" for x in r.get("performance", [])]
        extra = [f"- **結束畫面**：[灰模]({r['motion']['end_clay']})｜**3D 預演**：[影片]({r['motion']['previs']})"] if "motion" in r else []
        md += [f"## {r['id']} {r['title']}", "", f"![{r['id']}]({r.get('motion', {}).get('diagram', r['keyframe'])})", "",
               f"**{r['start']:.1f}–{r['end']:.1f} 秒**（{r['seconds']:.1f} 秒，{r['beats']} 拍）｜{r['framing']}｜{r['camera']['lens_mm']}mm", "",
               f"- **畫面**：{r['action']}", f"- **運鏡**：{r['camera_move']}", *extra, *(["- **演出**：", *acts] if acts else []), f"- **情緒**：{r['emotion']}",
               f"- **音樂**：{r['music']}", f"- **轉場**：{r['transition']}", ""]
    (out / "script.md").write_text("\n".join(md), encoding="utf-8")
    return out


if __name__ == "__main__":
    try:
        print("交接包:", write(sys.argv[1] if len(sys.argv) > 1 else "scenes/mv010"))
    except SpecError as e:
        sys.exit(f"[錯誤] {e}")
