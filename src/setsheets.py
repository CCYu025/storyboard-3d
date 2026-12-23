"""場景與道具設定圖。

用法: python -m src.setsheets {clay,sets,props} scenes/sc010 [--only master]
      python -m src.setsheets {extra-clay,extra} scenes/mv010 [--only street] [--photos 實景照...]
"""
import argparse
import copy
import sys

import numpy as np
from PIL import Image

from . import astra
from .camera import SENSOR, Camera
from .solve import solve
from .spec import ROOT, SpecError, _yaml, load, staged

OUT = ROOT / "output/setsheets"
# 空景機位：名稱 -> (位置, 目標, 焦段, 說明)
VIEWS = {
    "master": ([-0.3, -4.0, 1.80], [-0.1, 1.5, 1.10], 24, "從南側看向北側窗戶的全景"),
    "door_side": ([1.9, 0.9, 1.65], [-3.6, -0.75, 1.05], 24, "從窗邊看向西側的入口門與靠牆座位"),
    "counter_side": ([-3.3, -1.6, 1.60], [2.9, -0.55, 1.05], 24, "客人剛進門的視角，正對東側吧檯，左側是窗邊座位"),
    "south_side": ([1.0, 1.9, 1.75], [-0.7, -4.4, 0.95], 24, "從窗邊看向南側的長沙發座位、書架與洗手間門"),
}
OVERVIEW = ([0, -7.4, 15.8], [0, -0.75, 0.3], 36)     # 娃娃屋俯瞰：拿掉天花板與南牆，一次看完整間店
TOP = "拿掉天花板與南牆的娃娃屋俯瞰，用來說明整間店的格局；沒有屋頂，店外是純淺灰背景"
EVENING = "傍晚版本：窗外是深藍色的雪夜，室內改由吊燈、燈串與蠟燭的暖光照明，影子方向跟著這些光源。"
SHEETS = {
    "props_main": ["table_square", "chair", "cup", "pendant_lamp", "candle_glass", "coat_draped"],
    "props_xmas": ["xmas_tree", "gift_boxes", "wreath", "poinsettia", "garland_short", "wall_shelf"],
}
NAMES = {
    "table_square": "木方桌", "chair": "木椅", "cup": "白色馬克杯（分鏡中沒有把手也可以加上）", "pendant_lamp": "吊燈",
    "candle_glass": "玻璃杯蠟燭", "coat_draped": "搭在椅背上的墨綠色男用羊毛大衣", "xmas_tree": "聖誕樹（紅、金、銀球飾與暖白小燈，頂端金色星星）",
    "gift_boxes": "三個禮物盒", "wreath": "松枝紅果花圈與酒紅緞帶", "poinsettia": "小盆聖誕紅",
    "garland_short": "松枝燈串", "wall_shelf": "木製壁架（咖啡豆罐、杯子、書、小盆栽）",
}


def empty_set(spec):
    """拿掉角色，保留所有布景。"""
    s = copy.deepcopy(spec)
    chars = {o["id"] for o in s["scene"]["objects"] if o["asset"] in s["catalog"]["characters"]}
    s["scene"]["objects"] = [o for o in s["scene"]["objects"] if o["id"] not in chars]
    return solve(s)


def prop_cell(spec, asset):
    """單一道具：左 3/4、右正面，依尺寸自動取景。"""
    s = copy.deepcopy(spec)
    s["catalog"]["sets"] = {"blank": {"color": "#ffffff", "floor": [-3, -3, 3, 3], "ceiling": 0, "parts": []}}
    probe = np.vstack([np.abs(np.array(p["at"])[:2]) + np.array(p["size"])[:2] / 2 for p in s["catalog"]["props"][asset]["parts"]])
    gap = float(np.linalg.norm(probe.max(0))) * 1.08
    s["scene"] = {"set": "blank", "objects": [
        {"id": "a", "asset": asset, "place": {"at": [-gap, 0]}, "facing": 215},
        {"id": "b", "asset": asset, "place": {"at": [gap, 0]}, "facing": "south"}]}
    ents = solve(s)
    pts = np.vstack([p.corners() for e in ents.values() for p in e.parts])
    mid = (pts.min(0) + pts.max(0)) / 2
    span = max(np.ptp(pts[:, 0]), np.ptp(pts[:, 2]) * 16 / 9) * 1.22
    lens = 135
    back = np.array([0, -1.0, 0.22])
    return ents, Camera(asset, mid + back * span * lens / SENSOR, mid, lens)


def dollhouse(spec):
    ents = empty_set(spec)
    set_ = spec["catalog"]["sets"][spec["scene"]["set"]]
    top, south = set_["ceiling"], set_["floor"][1]
    ents["set"].parts = [p for p in ents["set"].parts if not p.pass_light]
    objs = {o["id"]: spec["catalog"]["props"].get(o["asset"], {}) for o in spec["scene"]["objects"]}
    return {i: e for i, e in ents.items() if i == "set" or not (
        objs[i].get("mount") == "ceiling" or objs[i].get("mount") == "wall" and e.pos[1] < south + 0.1)}


# 只有 mv010 用到的地點：名稱 -> (狀態, 位置, 目標, 焦段, 說明)
WORLDS = {
    "street": (None, [6.2, 11.2, 3.6], [-1.6, 2.6, 1.7], 26, "從對街看向轉角咖啡廳的北面與街道"),
    "plaza": ("memory", [0, -34, 1.7], [0, 0, 11.0], 22, "從廣場南側仰望聖誕樹，左右對稱"),
}


def world(spec, name):
    """空景：拿掉角色、動物與手持物。"""
    s = staged(spec, WORLDS[name][0])
    cast = {o["id"] for o in s["scene"]["objects"] if o["asset"] in s["catalog"]["characters"] or o["id"] in astra.ANIMALS}
    ents = solve(s)
    drop = cast | {o["id"] for o in s["scene"]["objects"] if o["place"].get("hang_on") in cast}
    return s, {i: e for i, e in ents.items() if i not in drop}


def lineup(spec, name):
    """配角一字排開；動物每隻畫 3/4 與正側面。"""
    s = copy.deepcopy(spec)
    s["scene"].pop("states", None)
    asset = {o["id"]: o["asset"] for o in s["scene"]["objects"]}
    s["catalog"]["sets"] = {"blank": {"color": "#ffffff", "floor": [-9, -9, 9, 9], "ceiling": 0, "parts": []}}
    if name == "extras":
        objs = [{"id": c, "asset": asset[c], "place": {"at": [(n - 3) * 0.72, 0]}, "facing": 190} for n, c in enumerate(astra.EXTRAS)]
        objs[5]["place"]["at"][0] += 0.1
    else:
        objs = [{"id": f"{c}{k}", "asset": asset[c], "place": {"at": [x, 0]}, "facing": f}
                for c, k, x, f in (("cat", 0, -0.75, 205), ("cat", 1, -0.35, "west"), ("dog", 0, 0.12, 215), ("dog", 1, 0.75, "west"))]
    s["scene"].update(set="blank", objects=objs)
    ents = solve(s)
    pts = np.vstack([p.corners() for e in ents.values() for p in e.parts])
    mid = (pts.min(0) + pts.max(0)) / 2
    span = max(np.ptp(pts[:, 0]), np.ptp(pts[:, 2]) * 16 / 9) * 1.12
    return ents, Camera(name, mid + np.array([0, -1, 0.03]) * span * 200 / SENSOR, mid, 200)


def extra_clay(spec, only):
    from . import render
    OUT.mkdir(parents=True, exist_ok=True)
    for n in only or [*WORLDS, "extras", "animals"]:
        if n in WORLDS:
            _, p, t, f, _ = WORLDS[n]
            render.render(world(spec, n)[1], [Camera(n, np.array(p, float), np.array(t, float), f)], OUT, samples=8)
        else:
            ents, cam = lineup(spec, n)
            render.render(ents, [cam], OUT, samples=8, depth=False)


def paint_coat(model):
    """Ben 外出時的服裝：在定稿轉面圖上加穿大衣。"""
    ben = astra.DESIGNS.parent / "ben"
    prompt = f"""你是動畫角色設計。使用 $imagegen 內建生圖工具，畫 1 張換裝轉面設定圖。
圖 1：Ben 的定稿轉面圖。人物、四個角度的排列、比例、姿勢、臉、髮型、線條與上色方式完全照它。
{astra._look()}唯一的改變：在原本的毛衣、襯衫、長褲外面，加穿一件墨綠色羊毛雙排釦大衣。寬翻領，深金色釦子，長度到膝蓋上方，
左右各一個帶蓋口袋，背面有腰帶扣片與下襬開衩；前襟敞開，看得到裡面的深藍毛衣與白襯衫領。沒有圍巾與帽子。
純淺灰背景，沒有文字與邊框。輸出 16:9 橫式。生圖後不需要複製或另存檔案，程式會自動取用。"""
    reply, new = astra.ask(prompt, [ben / "turnaround.png"], model)
    astra._save(new, reply, ben / "coat.png")


def paint_extra(spec, name, model, photos=()):
    if name == "ben_coat":
        return paint_coat(model)
    if name in WORLDS:
        s = staged(spec, WORLDS[name][0])
        dest = ROOT / "assets/sets" / s["scene"]["set"] / f"{name}.png"
        look = _yaml(ROOT / "assets/sets/designs.yaml")[s["scene"]["set"]]
        images = [OUT / f"{name}_clay.png", OUT / f"{name}_depth.png", ROOT / "assets/sets/cafe_corner/evening.png", *photos]
        photo = "圖 4 起：實景照片，只參考建築與燈飾的造型、配色；忽略照片裡的文字、吉祥物與人物。\n" if photos else ""
        prompt = f"""你是動畫美術設計。使用 $imagegen 內建生圖工具，畫 1 張場景美術設定圖。
圖 1：3D 灰模，鏡頭與物件位置的唯一基準。圖 2：深度圖，越白越近。圖 3：已定稿的店內設定圖，只參考畫風與上色。
{photo}{astra._look()}場景：{look}
視角：{WORLDS[name][4]}。光線：{astra._light(s, {'id': name, 'type': 'view', 'at': WORLDS[name][1], 'look': WORLDS[name][2], 'lens': 26, 'ref': name, 'state': WORLDS[name][0]})}
要求：沒有任何有臉的人；{'深色柱狀人形畫成遠處群眾的剪影。' if name == 'plaza' else '街上沒有人。'}物件數量與位置照灰模。沒有文字與邊框。輸出 16:9 橫式。
生圖後不需要複製或另存檔案，程式會自動取用。"""
    else:
        looks, ids = _yaml(astra.DESIGNS), astra.EXTRAS if name == "extras" else astra.ANIMALS
        dest = astra.DESIGNS.parent / f"{name}.png"
        images = [OUT / f"{name}_clay.png", astra.DESIGNS.parent / "ann/turnaround.png"]
        what = "由左到右依序為下列角色的全身站姿，身高比例照灰模；男路人的傘收起來拿在手上" if name == "extras" else "由左到右：貓 3/4 正面、貓正側面、狗 3/4 正面、狗正側面；同一隻的花紋必須一致"
        prompt = f"""你是動畫角色設計。使用 $imagegen 內建生圖工具，畫 1 張設定圖。
圖 1：3D 灰模，位置、姿勢與大小比例的基準。圖 2：主角設定圖，線條、上色方式與細節程度必須一致，但不要畫出這位主角。
{astra._look()}內容：{what}。
""" + "\n".join(f"- {i}：{looks[i]}" for i in ids) + """
純淺灰背景，沒有文字、箭頭或邊框。輸出 16:9 橫式。生圖後不需要複製或另存檔案，程式會自動取用。"""
    reply, new = astra.ask(prompt, images, model)
    astra._save(new, reply, dest)


def clay(spec, only):
    from . import render
    OUT.mkdir(parents=True, exist_ok=True)
    views = [Camera(k, np.array(p, float), np.array(t, float), f) for k, (p, t, f, _) in VIEWS.items() if not only or k in only]
    if views:
        render.render(empty_set(spec), views, OUT, samples=8)
    if not only or "overview" in only:
        p, t, f = OVERVIEW
        render.render(dollhouse(spec), [Camera("overview", np.array(p, float), np.array(t, float), f)], OUT, samples=8, depth=False)
    for sheet, assets in SHEETS.items():
        if only and sheet not in only:
            continue
        grid = Image.new("RGB", (1920, 720), "white")
        for n, a in enumerate(assets):
            ents, cam = prop_cell(spec, a)
            render.render(ents, [cam], OUT, samples=6, depth=False)
            with Image.open(OUT / f"{a}_clay.png") as im:
                grid.paste(im.convert("RGB").resize((636, 357)), (n % 3 * 641, n // 3 * 362))
        grid.save(OUT / f"{sheet}_clay.png")


def paint_set(spec, name, model):
    set_id = spec["scene"]["set"]
    folder = ROOT / "assets/sets" / set_id
    base = "master" if name == "evening" else name
    top = name == "overview"
    images = [OUT / f"{base}_clay.png", OUT / f"{base}_{'clay' if top else 'depth'}.png", astra.STYLE]
    extra = ""
    if name != "master":
        images.append(folder / "master.png")
        extra = "圖 4：已定稿的場景設定圖，同一間咖啡廳，材質、顏色與布置風格必須一致；它看不到的牆面依文字設定。\n"
    prompt = f"""你是動畫美術設計。使用 $imagegen 內建生圖工具，畫 1 張場景美術設定圖。
圖 1：3D 灰模，鏡頭與所有家具、道具位置的唯一基準。{"圖 2：與圖 1 相同。" if top else "圖 2：深度圖，越白越近。"}
圖 3：主視覺，只參考畫風與上色方式，家具擺法不要參考它。
{extra}{astra._look()}場景：{_yaml(ROOT / 'assets/sets/designs.yaml')[set_id]}
視角：{TOP if top else VIEWS[base][3]}。{EVENING if name == 'evening' else '光線：冬季午後的淡暖陽光只從北側窗戶進來，燈串與吊燈發出柔和暖光。'}
要求：沒有任何人物。桌椅、樹、禮物、花圈、燈串、層架、衣帽架、椅背上的外套的數量與位置照灰模，不增加大型物件。
背景美術要精緻：木紋、灰泥牆、玻璃霧氣、松針與球飾的質感清楚，維持賽璐璐動畫背景的手繪感。沒有文字與邊框。輸出 16:9 橫式。
生圖後不需要複製或另存檔案，程式會自動取用。"""
    reply, new = astra.ask(prompt, images, model)
    astra._save(new, reply, folder / f"{name}.png")


def paint_props(spec, name, model):
    folder = ROOT / "assets/sets" / spec["scene"]["set"]
    items = "、".join(f"第 {n} 格 {NAMES[a]}" for n, a in enumerate(SHEETS[name], 1))
    prompt = f"""你是動畫道具設計師。使用 $imagegen 內建生圖工具，畫 1 張道具設定圖。
圖 1：3D 灰模，2 列 3 欄共 6 格，每格左邊是 3/4 視角、右邊是正面。排列、角度、比例照灰模。
圖 2：已定稿的場景設定圖，材質、顏色與畫風必須一致。
{astra._look()}內容（由左到右、由上到下）：{items}。
要求：每格兩個角度是同一件物品，細節一致；木紋、金屬、陶瓷、布料、松針的質感清楚。
純淺灰背景，沒有人物、文字、箭頭或色票。輸出橫式。
生圖後不需要複製或另存檔案，程式會自動取用。"""
    reply, new = astra.ask(prompt, [OUT / f"{name}_clay.png", folder / "master.png"], model)
    astra._save(new, reply, folder / f"{name}.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["clay", "sets", "props", "extra-clay", "extra"])
    ap.add_argument("scene")
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--photos", nargs="+", default=[], help="extra: 場景實景參考照")
    ap.add_argument("--model", default=astra.MODEL)
    a = ap.parse_args()
    try:
        spec = load(a.scene)
        names = {"clay": [*VIEWS, "overview", *SHEETS], "sets": [*VIEWS, "overview", "evening"], "props": list(SHEETS),
                 "extra-clay": [*WORLDS, "extras", "animals"], "extra": [*WORLDS, "extras", "animals", "ben_coat"]}[a.step]
        if set(a.only or []) - set(names):
            raise SpecError(f"--only 可用: {names}")
        if a.step == "clay":
            return clay(spec, a.only)
        if a.step == "extra-clay":
            return extra_clay(spec, a.only)
        astra.require_login()
        for n in a.only or names:
            if a.step == "extra":
                paint_extra(spec, n, a.model, a.photos if n in WORLDS else ())
                continue
            (paint_set if a.step == "sets" else paint_props)(spec, n, a.model)
    except (astra.AstraError, SpecError) as e:
        sys.exit(f"[錯誤] {e}")


if __name__ == "__main__":
    main()
