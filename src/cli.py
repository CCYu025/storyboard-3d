"""用法: python -m src.cli scenes/sc010 [--check] [--shots sh020] [--samples 16]"""
import argparse
import sys

from . import check, topview
from .camera import make_camera
from .solve import solve
from .spec import ROOT, SpecError, load, stages


def prepare(scene_dir):
    """回傳 (spec, [(狀態名, 子 spec, 物件, 攝影機)], 錯誤)。"""
    spec, groups, errors = load(scene_dir), [], []
    for name, sub in stages(spec):
        ents = solve(sub)
        cams = [make_camera(s, ents) for s in sub["shots"]]
        groups.append((name, sub, ents, cams))
        errors += [f"[{name}] {e}" if name else e for e in check.run_all(sub, ents, cams)]
    return spec, groups, errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--check", action="store_true", help="只檢查並輸出俯視圖，不需要 Blender")
    ap.add_argument("--samples", type=int, default=16)
    ap.add_argument("--shots", nargs="+", help="只重新渲染指定鏡頭")
    a = ap.parse_args()
    try:
        spec, groups, errors = prepare(a.scene)
    except SpecError as e:
        sys.exit(f"[格式或解算錯誤]\n{e}")
    out = ROOT / "output" / spec["scene"]["id"]
    out.mkdir(parents=True, exist_ok=True)
    for name, sub, ents, cams in groups:
        topview.draw(ents, cams, spec["catalog"]["sets"][sub["scene"]["set"]], out / f"topview{'_' + name if name else ''}.png")
    if errors:
        sys.exit("[空間檢查未通過]\n" + "\n".join(errors) + f"\n俯視圖: {out}")
    unknown = set(a.shots or []) - {s["id"] for s in spec["shots"]}
    if unknown:
        sys.exit(f"找不到鏡頭: {sorted(unknown)}")
    print("空間檢查通過")
    if a.check:
        return
    from . import render, sheet      # 延後匯入：--check 不需要安裝 bpy
    for name, _, ents, cams in groups:
        if not a.shots or any(c.id in a.shots for c in cams):
            render.render(ents, cams, out, a.samples, name=name or "scene", only=a.shots)
    if any(not (out / f"{s['id']}_clay.png").exists() for s in spec["shots"]):
        print("部分鏡頭尚未渲染，略過分鏡表")
        return
    print("完成:", sheet.write(spec, out))


if __name__ == "__main__":
    main()
