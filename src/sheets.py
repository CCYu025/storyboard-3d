"""角色設定圖：灰模轉面 → Astra 轉面圖 → 表情集。

用法: python -m src.sheets {clay,outfit,turnaround,expressions} scenes/sc010 [--chars ann]
"""
import argparse
import copy
import sys

import numpy as np

from . import astra
from .camera import SENSOR, Camera
from .solve import solve
from .spec import ROOT, SpecError, load

CHARS = ROOT / "assets/characters"
OUT = ROOT / "output/sheets"
VIEWS = [("正面", 180), ("3/4 側面", 225), ("正側面", 270), ("背面", 0)]    # 名稱、面向的方位
SPAN = 3.7            # 畫面寬度涵蓋的公尺數
LENS = 400            # 用超長焦近似正投影，四個角度沒有透視變形
FACES = ["平靜（預設）", "猶豫不安", "溫柔微笑", "驚訝", "忍住眼淚的難過", "生氣但克制"]


def turnaround_entities(spec, char):
    """把同一角色擺成四個角度，沿用正式布景的解算流程。"""
    asset = next(o["asset"] for o in spec["scene"]["objects"] if o["id"] == char)
    s = copy.deepcopy(spec)
    s["catalog"]["sets"] = {"blank": {"color": "#ffffff", "floor": [-3, -3, 3, 3], "ceiling": 3, "parts": []}}
    step = SPAN / len(VIEWS)
    s["scene"] = {"set": "blank", "objects": [
        {"id": f"v{n}", "asset": asset, "place": {"at": [(n - (len(VIEWS) - 1) / 2) * step, 0]}, "facing": deg}
        for n, (_, deg) in enumerate(VIEWS)]}
    mid = np.array([0, 0, 0.93])
    return solve(s), Camera(f"{char}_turnaround", mid + [0, -SPAN * LENS / SENSOR, 0], mid, LENS)


def clay(spec, chars):
    from . import render
    OUT.mkdir(parents=True, exist_ok=True)
    for c in chars:
        ents, cam = turnaround_entities(spec, c)
        render.render(ents, [cam], OUT, depth=False)


def _need(path, hint):
    if not path.exists():
        raise astra.AstraError(f"缺少 {path.relative_to(ROOT)}，{hint}")
    return path


def _design(char):
    text = astra._yaml(astra.DESIGNS).get(char)
    if not text:
        raise astra.AstraError(f"designs.yaml 沒有 {char} 的外觀設定")
    return text


DETAIL = """服裝細節標準（時裝畫等級，但仍是賽璐璐描線與平塗）：
- 針織：畫出實際的織紋走向與粗細，羅紋領口、門襟、袖口、下襬要和主體織紋區分，邊緣有厚度。
- 布料：依材質區分皺褶，針織柔軟堆疊、西裝褲垂墜俐落並有褶線；肘、腰、膝的皺褶符合受力。
- 做工：車縫線、口袋、釦子、褲耳、皮帶孔與帶釦、鞋面拼接、雕花與鞋帶都要清楚。
- 層次：內外層之間有投影與空隙，看得出誰疊在誰外面。陰影最多兩階，不要變成寫實照片。
"""


def outfit(char, model):
    """時裝細節圖：一個全身加局部特寫，作為服裝的最高標準。"""
    photos = sorted(OUT.glob(f"{char}_outfit_*.jpg"))
    prompt = f"""你是動畫服裝設計師。使用 $imagegen 內建生圖工具，畫 1 張時裝型錄風格的服裝細節設定圖。
圖 1：已定稿的臉、髮型與畫風，必須是同一個人；服裝以下方文字為準。
圖 2 起：真實服裝照片。忠實參考款式、版型、織法、材質與做工，顏色依文字；不要描繪照片中的人。
{astra._look()}角色 {char}：{_design(char)}
{DETAIL}版面：左側約三分之一是完整全身（頭到鞋不可裁切），時裝照般自然的 3/4 站姿；
右側三分之二是 6 格局部特寫，2 列 3 欄：領口、門襟或衣身織紋、袖口、下襬與腰頭、褲子（褶線與口袋）、鞋子。
特寫必須和全身是同一套衣服。純淺灰背景，沒有文字、箭頭或色票。輸出 16:9 橫式。
生圖後不需要複製或另存檔案，程式會自動取用。"""
    reply, new = astra.ask(prompt, [_need(CHARS / char / "ref.png", "請先放入定稿圖"), *photos], model)
    astra._save(new, reply, CHARS / char / "outfit.png")


def turnaround(char, model):
    # 選用：output/sheets/<角色>_outfit_*.jpg 是裁掉臉部的服裝照片，不進 git
    photos = sorted(OUT.glob(f"{char}_outfit_*.jpg"))
    sheet = CHARS / char / "outfit.png"
    if sheet.exists():      # 有細節圖就以它為準，不再直接看照片
        photos = [sheet]
        wear = "圖 3：已定稿的服裝細節圖，款式、織紋、配色與做工必須完全一致。\n"
    else:
        wear = (f"圖 3 起共 {len(photos)} 張：真實服裝照片。只參考款式、版型、材質與層次，顏色依文字；不要描繪照片中的人。\n"
                if photos else "")
    prompt = f"""你是動畫角色設計師。使用 $imagegen 內建生圖工具，畫 1 張動畫製作用的角色轉面設定圖。
圖 1：3D 灰模，由左到右是 {'、'.join(n for n, _ in VIEWS)}。這是角度、站位、身高與全身比例的唯一基準。
圖 2：已定稿的臉、髮型與畫風，必須是同一個人；服裝以下方文字為準。
{wear}{astra._look()}角色 {char}：{_design(char)}
要求：
- 同一個角色的四個全身站姿，順序與方向和灰模完全相同，頭頂與腳底各自對齊同一水平線。
- 四個角度的髮型、服裝層次、釦子、口袋、鞋子、配色必須一致。
{DETAIL}- 中性表情、雙手自然下垂，手上沒有物品。身體比例可以比灰模自然，但身高不變。
- 純淺灰背景，均勻打光，沒有場景、文字、箭頭、色票或邊框。輸出 16:9 橫式。
生圖後不需要複製或另存檔案，程式會自動取用。"""
    images = [_need(OUT / f"{char}_turnaround_clay.png", "請先執行 clay"), _need(CHARS / char / "ref.png", "請先放入定稿圖"), *photos]
    reply, new = astra.ask(prompt, images, model)
    astra._save(new, reply, CHARS / char / "turnaround.png")


def expressions(char, model):
    prompt = f"""你是動畫角色設計師。使用 $imagegen 內建生圖工具，畫 1 張角色表情設定圖。
圖 1：已定稿的轉面圖，服裝以它為準。圖 2：已定稿的臉與畫風。必須是同一個人。
{astra._look()}角色 {char}：{_design(char)}
要求：
- 2 列 3 欄共 6 個胸上頭像，大小一致、間距平均，都是微側的 3/4 正面。
- 依序為（由左到右、由上到下）：{'、'.join(FACES)}。
- 領口與肩膀的針織紋理要和轉面圖一樣清楚。
- 表情差異要清楚，但符合角色內斂的個性，不誇張、不用漫畫符號。
- 純淺灰背景，沒有文字、格線或邊框。輸出 16:9 橫式。
生圖後不需要複製或另存檔案，程式會自動取用。"""
    images = [_need(CHARS / char / "turnaround.png", "請先執行 turnaround"), _need(CHARS / char / "ref.png", "請先放入定稿圖")]
    reply, new = astra.ask(prompt, images, model)
    astra._save(new, reply, CHARS / char / "expressions.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["clay", "outfit", "turnaround", "expressions"])
    ap.add_argument("scene")
    ap.add_argument("--chars", nargs="+")
    ap.add_argument("--model", default=astra.MODEL)
    a = ap.parse_args()
    try:
        spec = load(a.scene)
        known = [o["id"] for o in spec["scene"]["objects"] if o["asset"] in spec["catalog"]["characters"]]
        chars = a.chars or known
        if set(chars) - set(known):
            raise SpecError(f"場景裡沒有角色: {sorted(set(chars) - set(known))}")
        if a.step == "clay":
            return clay(spec, chars)
        astra.require_login()
        for c in chars:
            {"outfit": outfit, "turnaround": turnaround, "expressions": expressions}[a.step](c, a.model)
    except (astra.AstraError, SpecError) as e:
        sys.exit(f"[錯誤] {e}")


if __name__ == "__main__":
    main()
