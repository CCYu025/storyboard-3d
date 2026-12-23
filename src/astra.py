"""透過 Codex CLI 呼叫 GPT Astra（顧問、主視覺、上畫風），使用 ChatGPT 帳號登入。

用法: python -m src.astra {status,review,explore,pick,style,paint,all} scenes/sc010 [--shots sh020] [--look cel]
Codex 以唯讀沙箱執行；產出由本程式從 $CODEX_HOME/generated_images 複製，不讓模型碰專案檔案。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from . import sheet
from .spec import ROOT, SpecError, _yaml, load, staged

MODEL = "gpt-6.3-astra"
STYLE = ROOT / "assets/style/keyvisual.png"
DESIGNS = ROOT / "assets/characters/designs.yaml"
LOOKS = ROOT / "assets/style/looks.yaml"
KEEP = """不可更動：鏡頭角度、人物位置與大小、視線方向（眼神高低可依鏡頭說明微調）、姿勢、家具與道具的位置和數量。
可以改變：造型細節、服裝、材質、光線、色彩。不要加入文字、對白框或邊框。輸出 16:9 橫式。
生圖後不需要複製或另存檔案，程式會自動取用。"""


class AstraError(Exception):
    pass


def _env():
    # 移除 API key，確保用的是 ChatGPT 方案額度，不會產生 API 費用
    return {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "CODEX_API_KEY")}


def codex_bin():
    exe = shutil.which("codex")
    if not exe:
        raise AstraError("找不到 Codex CLI。請先執行: npm install -g @openai/codex")
    return exe


def require_login():
    r = subprocess.run([codex_bin(), "login", "status"], capture_output=True, text=True, encoding="utf-8", env=_env())
    text = (r.stdout + r.stderr).strip()
    if r.returncode or "using chatgpt" not in text.lower():
        raise AstraError(f"Codex 尚未以 ChatGPT 帳號登入（{text or '無回應'}）。請先執行: codex login")
    return text


def ask(prompt, images, model):
    """執行一次 codex exec，回傳 (文字回覆, 新產生的圖片清單)。"""
    missing = [str(p) for p in images if not Path(p).exists()]
    if missing:
        raise AstraError("缺少圖片，請先執行 python -m src.cli 渲染: " + ", ".join(missing))
    gen = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "generated_images"
    start = time.time() - 1
    with tempfile.TemporaryDirectory() as tmp:
        last = Path(tmp) / "last.md"
        cmd = [codex_bin(), "exec", "--json", "--skip-git-repo-check", "-s", "read-only",
               "-m", model, "-C", tmp, "-o", str(last)]
        for p in images:
            cmd += ["-i", str(Path(p).resolve())]
        # 提示詞走 stdin：避免 Windows 命令列的編碼與換行問題
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", env=_env(), timeout=1200)
        except subprocess.TimeoutExpired:
            raise AstraError("Codex 超過 20 分鐘沒有完成") from None
        if r.returncode:
            raise AstraError(f"Codex 執行失敗（代碼 {r.returncode}）\n{(r.stdout + r.stderr)[-1500:]}")
        reply = last.read_text(encoding="utf-8") if last.exists() else ""
    thread = ""
    for line in r.stdout.splitlines():
        try:
            thread = json.loads(line).get("thread_id") or thread
        except (ValueError, AttributeError):
            continue
    new = [p for p in gen.rglob("*") if p.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg") and p.stat().st_mtime >= start]
    # 同時有其他 Codex 工作在生圖時，只取屬於這次對話的檔案
    if thread:              # 知道對話編號就只認自己的圖；沒有圖要報錯，不能拿別的鏡頭來充數
        new = [p for p in new if thread in str(p.relative_to(gen))]
    return reply, sorted(new, key=lambda p: p.stat().st_mtime)


def _save(images, reply, dest):
    if not images:
        raise AstraError(f"Astra 沒有產生圖片，回覆如下:\n{reply}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():       # 保留舊版，不直接覆蓋
        n = 1
        while (old := dest.with_name(f"{dest.stem}_v{n}.png")).exists():
            n += 1
        dest.rename(old)
    with Image.open(images[-1]) as im:
        im.convert("RGB").save(dest)
    print("已儲存:", dest)


def visible(spec, shot):
    """這個鏡頭實際看得到的角色與動物（會被牆擋住的不算），避免提示詞提到畫面外的人。"""
    from .camera import make_camera
    from .check import ray_hit
    from .solve import solve
    ents = solve(spec)
    cam, looks, seen = make_camera(shot, ents), _yaml(DESIGNS), []
    for o in spec["scene"]["objects"]:
        if o["id"] not in looks:
            continue
        for p in ents[o["id"]].parts:
            u, v, z = cam.project(p.center)[0]
            if z > 0 and 0 < u < 1 and 0 < v < 1 and all(ray_hit(cam.pos, p.center, w) is None for w in ents["set"].parts):
                seen.append(o["id"])
                break
    return seen


def _cast(spec, only=None):
    chars = {**spec["catalog"]["props"], **spec["catalog"]["characters"]}
    look = _yaml(DESIGNS)
    size = lambda c: f"，身高 {c['height']}m" if "height" in c else ""
    return "\n".join(f"- {o['id']}：灰模顏色 {chars[o['asset']]['color']}{size(chars[o['asset']])}。{look.get(o['id'], '')}"
                     for o in spec["scene"]["objects"]
                     if (o["id"] in only if only is not None else o["asset"] in spec["catalog"]["characters"]))


def _shot_text(s):
    extra = "｜".join(f"{k}：{s[f]}" for k, f in (("運鏡", "move"), ("情緒", "emotion"), ("音樂", "music"), ("轉場", "cut")) if s.get(f))
    sec = f"{s['seconds']:.1f}" if "seconds" in s else "-"
    return f"{s['id']} {s.get('title', '')}｜{s['type']}｜{s['lens']}mm｜{sec}秒｜{s.get('action', '')}｜{s.get('dialogue', '')}｜{extra}"


def review(spec, out, model):
    shots = spec["shots"]
    prompt = f"""你是動畫分鏡顧問。附圖最前面是俯視圖（含機位，各站位狀態一張），其後依序是各鏡頭的灰模圖。
場景：{spec['scene']['title']}
角色：
{_cast(spec)}
鏡頭：
{chr(10).join(map(_shot_text, shots))}

請用繁體中文審查：1) 景別與節奏 2) 視線與 180 度軸線 3) 前中後景與構圖重心 4) 情緒是否讀得出來。
每項建議寫明鏡頭編號與具體改法（景別、焦段、角度、站位方位與公尺數），依重要性排序。
灰模的造型粗糙是刻意的，不需評論。不要產生圖片，也不要執行指令。"""
    reply, _ = ask(prompt, [*sorted(out.glob("topview*.png")), *(out / f"{s['id']}_clay.png" for s in shots)], model)
    if not reply.strip():
        raise AstraError("Astra 沒有回覆內容")
    (out / "astra_review.md").write_text(reply, encoding="utf-8")
    print("已儲存:", out / "astra_review.md")


def style(spec, out, model):
    first = spec["shots"][0]["id"]
    prompt = f"""你是動畫主視覺設計。使用 $imagegen 內建生圖工具，產生 1 張主視覺定稿。
以附圖灰模的構圖為基準，設計畫風、色彩、光線與角色造型，之後所有鏡頭都會以此為準。
場景：{spec['scene']['title']}。{spec['shots'][0].get('action', '')}
角色：
{_cast(spec)}
{KEEP}"""
    reply, images = ask(prompt, [out / f"{first}_clay.png"], model)
    _save(images, reply, STYLE)


def explore(spec, out, model, shot, only=None):
    """同一鏡頭、不同畫風各畫一張，方便並排比較。"""
    looks = _yaml(LOOKS)["looks"]
    for key in only or looks:
        prompt = f"""你是動畫主視覺設計。使用 $imagegen 內建生圖工具，把附圖灰模畫成 1 張畫風提案。
畫風：{looks[key]['prompt']}
鏡頭：{_shot_text(shot)}
角色：
{_cast(spec)}
光線：{_light(spec, shot)}
{KEEP}"""
        reply, images = ask(prompt, [out / f"{shot['id']}_clay.png", out / f"{shot['id']}_depth.png"], model)
        _save(images, reply, LOOKS.parent / "candidates" / f"{key}.png")


def _light(spec, shot):
    """把光源的世界位置換算成這個機位看到的方向。"""
    from .camera import make_camera
    from .solve import solve
    ents = solve(staged(spec, shot.get("state")))
    cam = make_camera(shot, ents)
    right, _, fwd = cam.axes
    if spec["scene"].get("time") == "evening":
        return _evening(spec, shot, ents, cam)
    side = "畫面右側" if right[1] > 0.35 else "畫面左側" if right[1] < -0.35 else ""
    depth = "後方（逆光）" if fwd[1] > 0.35 else "攝影機後方（順光）" if fwd[1] < -0.35 else ""
    return f"冬季午後的淡暖陽光只從北側窗戶照入。在這個鏡頭裡，光來自{side}{depth}，窗戶所在的牆面本身不會有窗格光影。"


EXTRAS = ["barista", "grandpa", "mom", "child", "pass_man", "pass_woman", "walker"]
ANIMALS = ["cat", "dog"]


def wardrobe(shot, char):
    """角色在這一鏡的服裝設定圖；wear 可指定換裝，例如 {ben: coat}。"""
    return DESIGNS.parent / char / f"{shot.get('wear', {}).get(char, 'turnaround')}.png"


def _place_ref(spec, shot):
    """鏡頭所在地點的 (設定文字名稱, 場景設定圖)。"""
    sets = ROOT / "assets/sets"
    name = spec["scene"]["set"]
    if shot.get("ref") == "street":
        return name, sets / name / "street.png"
    if shot.get("ref") == "plaza":
        return name, sets / name / "plaza.png"
    name = spec["catalog"]["sets"][name].get("extends", name)
    return name, sets / name / ("evening.png" if spec["scene"].get("time") == "evening" else "master.png")


def _evening(spec, shot, ents, cam):
    """傍晚：主光是離主體最近的吊燈，其餘為燭光、燈串，窗外只剩深藍色環境光。"""
    if shot.get("ref") == "street":
        return ("雪夜戶外，深藍色環境光，雪花飄落。暖光來自路燈、咖啡廳的窗與門，以及對街的窗戶；"
                "人物受光面偏暖、背光面偏冷藍，臉部要看得清楚。")
    if shot.get("ref") == "plaza":
        return ("回憶段落：夜晚，主光是巨型聖誕樹的藍紫與暖白燈光，燈串在兩側發亮，人造雪花帶著光點。"
                "畫面比現在的段落更柔、更夢幻，邊緣帶輕微光暈。")
    spec = staged(spec, shot.get("state")) if "states" in spec["scene"] else spec
    assets = {o["id"]: o["asset"] for o in spec["scene"]["objects"]}
    first = ents[(shot.get("subjects") or [shot["subject"]])[0]]
    subj = first.pos if first.head is None else first.head
    lamps = [ents[i].pos for i, a in assets.items() if a == "pendant_lamp"]
    text = "傍晚，窗外是深藍色的雪夜，沒有陽光，地面與牆上不可有窗格光影。室內是暖金色燈光，人物的臉要夠亮、表情清楚。"
    if lamps and len(shot.get("subjects") or []) > 1:
        text += "主光是兩人之間桌子正上方的吊燈，照亮彼此相對的側臉，背後較暗。"
    elif lamps:
        d = min(lamps, key=lambda p: np.linalg.norm(p - subj)) - subj
        side = d @ cam.axes[0]
        text += f"主光是桌子正上方的吊燈，從人物的{'畫面右上方' if side > 0.2 else '畫面左上方' if side < -0.2 else '正上方'}照下來。"
    if "candle_glass" in assets.values():
        text += "桌上的燭光從下方給手與下巴一點柔和的補光。"
    return text + "窗戶那一側的輪廓帶一點冷藍色邊光；聖誕樹與松枝上的小燈發亮。"


def pick(look):
    """定案：候選圖成為主視覺，並記錄畫風文字供後續上色使用。"""
    src = LOOKS.parent / "candidates" / f"{look}.png"
    if look not in _yaml(LOOKS)["looks"] or not src.exists():
        raise AstraError(f"沒有這個候選畫風: {look}")
    shutil.copy(src, STYLE)
    text = LOOKS.read_text(encoding="utf-8")
    LOOKS.write_text(re.sub(r"(?m)^selected:.*$", f"selected: {look}", text), encoding="utf-8")
    print("已定案:", look)


def _look():
    d = _yaml(LOOKS)
    return f"畫風：{d['looks'][d['selected']]['prompt']}\n" if d["selected"] else ""


def paint(spec, out, model, shots):
    full = spec
    for s in full["shots"]:
        if shots and s["id"] not in shots:
            continue
        spec = staged(full, s.get("state"))
        i = s["id"]
        seen = visible(spec, s)
        sheets = [(c, wardrobe(s, c)) for c in seen]
        sheets = [(c, p) for c, p in sheets if p.exists()]
        place, room = _place_ref(spec, s)
        refs = "".join(f"圖 {n}：{c} 的轉面設定圖，臉、髮型、服裝必須與它一致。\n" for n, (c, _) in enumerate(sheets, 4))
        if room.exists():
            sheets.append(("set", room))
            refs += f"圖 {len(sheets) + 3}：場景設定圖，牆面、家具、聖誕布置的材質與顏色以它為準，位置仍以灰模為準。\n"
        for key, who, text in (("extras", EXTRAS, "配角設定圖，由左到右是" + "、".join(EXTRAS)), ("animals", ANIMALS, "動物設定圖")):
            path = DESIGNS.parent / f"{key}.png"
            if path.exists() and set(seen) & set(who):
                sheets.append((key, path))
                refs += f"圖 {len(sheets) + 3}：{text}；造型與服裝以它為準。\n"
        gone = f"設定圖裡有、但這一鏡已經不存在，絕對不要畫：{s['absent']}\n" if s.get("absent") else ""
        hand = f"手勢例外（只改手臂與手，站位與身體方向不變）：{s['gesture']}\n" if s.get("gesture") else ""
        prompt = f"""你是動畫主視覺設計。使用 $imagegen 內建生圖工具，把灰模畫成 1 張分鏡完稿。
圖 1：灰模，構圖的唯一基準（編輯對象）。
圖 2：深度圖，越白越近，只用來判斷前後關係。
圖 3：主視覺定稿，只參考線條、上色方式與臉部畫法；構圖、場景與光線不要參考它。
{refs}{_look()}鏡頭：{_shot_text(s)}（畫出這一鏡最具代表性的一格；運鏡、音樂、轉場僅供理解情緒）
畫面中只有以下角色與動物，不要增加其他有臉的人：
{_cast(spec, seen) or '（沒有角色）'}
灰模中深色橢圓柱狀的人形是遠景群眾，畫成失焦或背對的剪影。
場景：{_yaml(ROOT / "assets/sets/designs.yaml").get(place, "")}
光線：{_light(spec, s)}
{KEEP}
{hand}{gone}若你認為構圖該調整，請用文字說明，不要直接改圖。"""
        reply, images = ask(prompt, [out / f"{i}_clay.png", out / f"{i}_depth.png", STYLE, *(p for _, p in sheets)], model)
        final = out / f"{i}_final.png"
        _save(images, reply, final)
        compare(out / f"{i}_clay.png", final, out / f"{i}_compare.png")
        if reply.strip():
            (out / f"{i}_note.md").write_text(reply, encoding="utf-8")


def compare(clay, final, dest):
    """把灰模輪廓以紅線疊在完稿上，用來看構圖有沒有跑掉。"""
    with Image.open(clay) as c, Image.open(final) as f:
        size, base = c.size, c.convert("RGB").filter(ImageFilter.GaussianBlur(1.5))
        if abs(f.width / f.height - size[0] / size[1]) > 0.03:
            print(f"注意: {final.name} 比例為 {f.width}x{f.height}，與灰模不同，疊圖會有拉伸")
        art = f.convert("RGB").resize(size)
    r, g, b = base.filter(ImageFilter.FIND_EDGES).split()
    edge = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > 14 else 0)
    edge.paste(0, (0, 0, size[0], 2))
    edge = edge.filter(ImageFilter.MaxFilter(3))
    art.paste((255, 30, 30), mask=edge)
    art.save(dest)
    print("疊圖比對:", dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["status", "review", "explore", "pick", "style", "paint", "all"])
    ap.add_argument("scene", nargs="?", default="scenes/sc010")
    ap.add_argument("--shots", nargs="+")
    ap.add_argument("--look", nargs="+", help="explore: 只畫指定畫風；pick: 定案的畫風")
    ap.add_argument("--model", default=MODEL)
    a = ap.parse_args()
    try:
        spec = load(a.scene)
        unknown = set(a.shots or []) - {s["id"] for s in spec["shots"]}
        if unknown:
            raise AstraError(f"找不到鏡頭: {sorted(unknown)}")
        bad = set(a.look or []) - set(_yaml(LOOKS)["looks"])
        if bad:
            raise AstraError(f"找不到畫風: {sorted(bad)}")
        if a.step == "pick":
            if len(a.look or []) != 1:
                raise AstraError("pick 需要剛好一個 --look")
            return pick(a.look[0])
        print(require_login())
        out = ROOT / "output" / spec["scene"]["id"]
        if a.step in ("review", "all"):
            review(spec, out, a.model)
        if a.step == "explore":
            shot = next(s for s in spec["shots"] if not a.shots or s["id"] == a.shots[0])
            explore(spec, out, a.model, shot, a.look)
        if a.step == "style" or (a.step in ("paint", "all") and not STYLE.exists()):
            style(spec, out, a.model)       # 已有定稿就沿用，避免每次畫風都變
        if a.step in ("paint", "all"):
            paint(spec, out, a.model, a.shots)
            print("分鏡表:", sheet.write(spec, out))
    except (AstraError, SpecError) as e:
        sys.exit(f"[錯誤] {e}")


if __name__ == "__main__":
    main()
