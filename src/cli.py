"""用法: python -m src.cli scenes/sc010 [--check] [--shots sh020] [--samples 16]"""
import argparse
import sys

from . import check, topview
from .camera import make_camera
from .solve import solve
from .spec import ROOT, SpecError, load


def prepare(scene_dir):
    spec = load(scene_dir)
    ents = solve(spec)
    cams = [make_camera(s, ents) for s in spec["shots"]]
    return spec, ents, cams, check.run_all(spec, ents, cams)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--check", action="store_true", help="只檢查並輸出俯視圖，不需要 Blender")
    ap.add_argument("--samples", type=int, default=16)
    ap.add_argument("--shots", nargs="+", help="只重新渲染指定鏡頭")
    a = ap.parse_args()
    try:
        spec, ents, cams, errors = prepare(a.scene)
    except SpecError as e:
        sys.exit(f"[格式或解算錯誤]\n{e}")
    out = ROOT / "output" / spec["scene"]["id"]
    out.mkdir(parents=True, exist_ok=True)
    topview.draw(ents, cams, spec["catalog"]["sets"][spec["scene"]["set"]], out / "topview.png")
    if errors:
        sys.exit("[空間檢查未通過]\n" + "\n".join(errors) + f"\n俯視圖: {out / 'topview.png'}")
    unknown = set(a.shots or []) - {c.id for c in cams}
    if unknown:
        sys.exit(f"找不到鏡頭: {sorted(unknown)}")
    print("空間檢查通過")
    if a.check:
        return
    from . import render, sheet      # 延後匯入：--check 不需要安裝 bpy
    render.render(ents, [c for c in cams if not a.shots or c.id in a.shots], out, a.samples)
    if any(not (out / f"{c.id}_clay.png").exists() for c in cams):
        print("部分鏡頭尚未渲染，略過分鏡表")
        return
    print("完成:", sheet.write(spec, out))


if __name__ == "__main__":
    main()
