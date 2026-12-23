"""用假的 codex 執行檔驗證串接流程；不連線，也不代表 Astra 的實際畫質。"""
import os
import sys

import pytest
from PIL import Image

from src import astra, spec as sp

FAKE = '''#!{py}
import os, pathlib, sys
a = sys.argv[1:]
log = pathlib.Path(os.environ["FAKE_LOG"])
if a[:2] == ["login", "status"]:
    print(os.environ["FAKE_STATUS"]); sys.exit()
assert "OPENAI_API_KEY" not in os.environ
log.write_text(" ".join(a) + "\\n" + sys.stdin.read(), encoding="utf-8")
print('{{"type":"thread.started","thread_id":"t-1"}}')
pathlib.Path(a[a.index("-o") + 1]).write_text("ok", encoding="utf-8")
if os.environ.get("FAKE_IMAGE"):
    from PIL import Image
    for t, c in (("t-1", "green"), ("other", "blue")):
        d = pathlib.Path(os.environ["CODEX_HOME"], "generated_images", t); d.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1280, 720), c).save(d / "x.png")
'''

pytestmark = pytest.mark.skipif(os.name == "nt", reason="假執行檔使用 shebang")


@pytest.fixture
def env(tmp_path, monkeypatch):
    exe = tmp_path / "bin/codex"
    exe.parent.mkdir()
    exe.write_text(FAKE.format(py=sys.executable), encoding="utf-8")
    exe.chmod(0o755)
    for k, v in {"PATH": str(exe.parent), "CODEX_HOME": str(tmp_path / "home"), "FAKE_LOG": str(tmp_path / "log"),
                 "FAKE_STATUS": "Logged in using ChatGPT", "FAKE_IMAGE": "1", "OPENAI_API_KEY": "x"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(astra, "STYLE", tmp_path / "style.png")
    for n in ("topview", *(f"sh0{i}0_{k}" for i in (1, 2, 3) for k in ("clay", "depth"))):
        Image.new("RGB", (1280, 720), "gray").save(tmp_path / f"{n}.png")
    return tmp_path


def test_review_style_paint(env):
    spec = sp.load(sp.ROOT / "scenes/sc010")
    astra.require_login()
    astra.review(spec, env, astra.MODEL)
    assert (env / "astra_review.md").read_text(encoding="utf-8") == "ok"
    astra.style(spec, env, astra.MODEL)
    astra.paint(spec, env, astra.MODEL, ["sh020"])
    log = (env / "log").read_text(encoding="utf-8")
    assert "gpt-6.3-astra" in log and "sh020_clay.png" in log and "style.png" in log
    with Image.open(env / "sh020_final.png") as im:
        assert im.getpixel((5, 5)) == (0, 128, 0)       # 取到本次對話的圖，不是別人的
    assert (env / "sh020_compare.png").exists() and not (env / "sh010_final.png").exists()
    astra.paint(spec, env, astra.MODEL, ["sh020"])
    assert (env / "sh020_final_v1.png").exists()        # 舊版保留


def test_api_key_login_is_refused(env, monkeypatch):
    monkeypatch.setenv("FAKE_STATUS", "Logged in using an API key")
    with pytest.raises(astra.AstraError, match="codex login"):
        astra.require_login()


def test_no_image_is_an_error(env, monkeypatch):
    monkeypatch.delenv("FAKE_IMAGE")
    with pytest.raises(astra.AstraError, match="沒有產生圖片"):
        astra.style(sp.load(sp.ROOT / "scenes/sc010"), env, astra.MODEL)


def test_evening_light_and_day_light():
    from src import astra
    from src.spec import ROOT, load
    spec = load(ROOT / "scenes/sc010")
    by = {s["id"]: astra._light(spec, s) for s in spec["shots"]}
    assert all("雪夜" in t and "陽光只" not in t for t in by.values())
    assert "畫面右上方" in by["sh020"]           # 吊燈在 Ann 的東側，過肩鏡頭裡位於她的右方
    spec["scene"]["time"] = "day"
    assert "陽光" in astra._light(spec, spec["shots"][0])
