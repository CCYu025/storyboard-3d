"""運鏡：由第一格機位推算每一格的攝影機，並產生標示圖、結束畫面、3D 預演影片與提示詞。

用法: python -m src.motion scenes/mv010 {check,boards,previs,join} [--shots mv010] [--fps 12]
資料來源是 scenes/<id>/motion.yaml；完稿固定當作第一格，所以可直接用於「圖生影片」。
"""
import argparse
import copy
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .camera import ASPECT, SENSOR, Camera, make_camera
from .check import collisions, ray_hit
from .solve import UP, rot_z, solve
from .spec import ROOT, SpecError, _yaml, load, staged
from .sheet import timed

MOVES = {"dolly", "truck", "pedestal", "pan", "tilt", "orbit"}
FIELDS = {"move", "by", "lock", "when", "ease", "focus", "walk", "keep", "beats", "prompt"}
NAMES = {"ann": "Ann", "ben": "Ben", "cat": "貓", "cup_a": "Ann 的杯子", "cup_b": "Ben 的杯子"}
STYLE = ("Japanese cel-shaded anime, clean line art, two-tone shadows. Use the input image as the exact first frame and keep its character designs, "
         "costumes, props, room layout, screen direction and lighting. One continuous shot. No cuts, no new characters, no text, no morphing.")


def _turn(v, axis, deg):
    """繞任意軸旋轉（Rodrigues）。"""
    a = np.radians(deg)
    return v * np.cos(a) + np.cross(axis, v) * np.sin(a) + axis * (axis @ v) * (1 - np.cos(a))


def move_camera(cam, by, k, lock=False):
    """從 cam 出發、完成 k（0~1）比例的移動。"""
    g = {m: by.get(m, 0) * k for m in MOVES}
    r, _, f = cam.axes
    pos = cam.pos + f * g["dolly"] + r * g["truck"] + UP * g["pedestal"]
    if g["orbit"]:
        pos = cam.target + rot_z(np.radians(g["orbit"])) @ (pos - cam.target)
    if lock or g["orbit"]:
        return Camera(cam.id, pos, cam.target, cam.lens)
    look = _turn(_turn(f, r, g["tilt"]), UP, -g["pan"])
    return Camera(cam.id, pos, pos + look * np.linalg.norm(cam.target - cam.pos), cam.lens)


def progress(m, beat):
    a, b = m.get("when", (0, 1))
    x = float(np.clip((beat - a) / (b - a), 0, 1))
    return 1 - (1 - x) ** 3 if m.get("ease") == "stop" else x * x * (3 - 2 * x)


def _depth(cam, e):
    c = e.head if e.head is not None else np.mean([p.center for p in e.parts], axis=0)
    return float((c - cam.pos) @ cam.axes[2])


class Shot:
    def __init__(self, full, s, m):
        self.s, self.m, self.id = s, m, s["id"]
        self.spec = staged(full, s.get("state"))
        self.ents, self.beats = solve(self.spec), s["counts"]
        self.cam = make_camera(s, self.ents)

    def at(self, beat):
        """該拍的 (攝影機, {物件: 位移}, 對焦距離或 None)。"""
        cam = move_camera(self.cam, self.m.get("by", {}), progress(self.m, beat), self.m.get("lock"))
        walk = {i: np.array([*d, 0.0]) * beat / self.beats for i, d in self.m.get("walk", {}).items()}
        focus = None
        if "focus" in self.m:
            a, b, t0, t1 = self.m["focus"]
            k = progress({"when": (t0, t1)}, beat)
            focus = _depth(cam, self.ents[a]) * (1 - k) + _depth(cam, self.ents[b]) * k
        return cam, walk, focus

    def moved(self, beat):
        ents = dict(self.ents)
        for i, d in self.at(beat)[1].items():
            e = ents[i] = copy.copy(ents[i])
            e.parts, e.pos = [copy.copy(p) for p in e.parts], e.pos + d
            e.head = None if e.head is None else e.head + d
            for p in e.parts:
                p.center = p.center + d
        return ents

    @property
    def still(self):
        return not ({"by", "walk"} & set(self.m)) and ("focus" not in self.m or self.m["focus"][0] == self.m["focus"][1])


def shots(scene_dir):
    full, data = load(scene_dir), _yaml(ROOT / scene_dir / "motion.yaml")
    ids = [s["id"] for s in full["shots"]]
    err = [f"motion.yaml 缺少 {i}" for i in ids if i not in data] + [f"motion.yaml 有多餘的 {i}" for i in data if i not in ids]
    for i, m in data.items():
        err += [f"{i}: 不認得的欄位 {k}" for k in set(m) - FIELDS] + [f"{i}: 不認得的運鏡 {k}" for k in set(m.get("by", {})) - MOVES]
        err += [f"{i}: 缺少 {k}" for k in ("move", "beats", "prompt", "keep") if k not in m]
    if err:
        raise SpecError("\n".join(err))
    return [Shot(full, s, data[s["id"]]) for s in full["shots"]]


def check(sh):
    """攝影機路徑不能穿過東西，走位不能撞到東西，結束時主體仍要看得到。"""
    err, last = [], None
    for beat in np.linspace(0, sh.beats, 13):
        cam, ents = sh.at(beat)[0], sh.moved(beat)
        for e in ents.values():
            for p in e.parts:
                if (np.abs(p.rot.T @ (cam.pos - p.center)) < p.size / 2 + 0.05).all() or (last is not None and ray_hit(last, cam.pos, p) is not None):
                    err.append(f"{sh.id}: 運鏡在第 {beat:.1f} 拍撞到 {e.id}")
        last = cam.pos
    cam, ents = sh.at(sh.beats)[0], sh.moved(sh.beats)
    for i in sh.m["keep"]:
        e = ents[i]
        aim = e.head if e.head is not None else np.mean([p.center for p in e.parts], axis=0)
        if i == "star_tree":                    # 主體是樹頂的星星
            aim = max(e.parts, key=lambda p: p.center[2]).center
        u, v, z = cam.project(aim)[0]
        if not (z > 0 and 0.03 < u < 0.97 and 0.03 < v < 0.97):
            err.append(f"{sh.id}: 結束畫面看不到 {i}（u={u:.2f}, v={v:.2f}）")
        elif any(ray_hit(cam.pos, aim, p) is not None for x in ents.values() if x.id != i for p in x.parts):
            err.append(f"{sh.id}: 結束畫面的 {i} 被擋住")
    if sh.m.get("walk"):
        err += [f"{sh.id}: 走位後{x}" for x in collisions(ents, {o["id"]: o for o in sh.spec["scene"]["objects"]})]
    if "focus" in sh.m and not sh.still:
        a, b = (_depth(sh.cam, sh.ents[i]) for i in sh.m["focus"][:2])
        if sh.m["focus"][0] != sh.m["focus"][1] and max(a, b) < min(a, b) * 1.3:
            err.append(f"{sh.id}: 焦點轉移的兩個目標深度太接近（{a:.1f}m、{b:.1f}m），看不出變化")
    marks = [b for x in sh.m["beats"] for b in x[:2]]
    if marks[0] != 0 or marks[-1] != sh.beats or marks[1:-1:2] != marks[2::2]:
        err.append(f"{sh.id}: beats 必須從 0 連續排到 {sh.beats}")
    return sorted(set(err))


def describe(sh):
    """可量化的運鏡說明。"""
    by, sec = sh.m.get("by", {}), 60 / sh.spec["scene"]["bpm"]
    names = {"dolly": ("前進", "後退", "m"), "truck": ("右移", "左移", "m"), "pedestal": ("上升", "下降", "m"),
             "pan": ("右搖", "左搖", "°"), "tilt": ("上仰", "下俯", "°"), "orbit": ("環繞", "反向環繞", "°")}
    parts = [f"{names[k][0 if v > 0 else 1]} {abs(v):g}{names[k][2]}" for k, v in by.items()]
    if parts:
        a, b = sh.m.get("when", (0, 1))
        end = sh.at(sh.beats)[0]
        scale = np.linalg.norm(sh.cam.target - sh.cam.pos) / np.linalg.norm(sh.cam.target - end.pos)
        parts.append(f"{a * sec:.1f}–{b * sec:.1f} 秒" + ("，急停" if sh.m.get("ease") == "stop" else "，緩起緩停"))
        if abs(scale - 1) > .03:
            parts.append(f"主體大小變為 {scale * 100:.0f}%")
    if "focus" in sh.m and sh.m["focus"][0] != sh.m["focus"][1]:
        a, b, x, y = sh.m["focus"]
        parts.append(f"焦點 {NAMES.get(a, a)} → {NAMES.get(b, b)}（{x * sec:.1f}–{y * sec:.1f} 秒）")
    return sh.m["move"] + ("（" + "；".join(parts) + "）" if parts else "（攝影機完全不動）")


def prompt(sh):
    return f"{sh.m['prompt']} {STYLE}"


# ---------- 標示圖 ----------
def _font(size):
    try:
        path = subprocess.run(["fc-match", "-f", "%{file}", "sans:lang=zh-tw"], capture_output=True, text=True).stdout
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


def _arrow(d, a, b, color, w=6):
    a, b = np.array(a, float), np.array(b, float)
    n = np.linalg.norm(b - a)
    if n < 6:
        return
    f = (b - a) / n
    side, h = np.array([-f[1], f[0]]), min(20, n * .6)
    d.line([*a, *(b - f * h * .6)], fill=color, width=w)
    d.polygon([tuple(b), tuple(b - f * h + side * h * .55), tuple(b - f * h - side * h * .55)], fill=color)


def board(sh, image, out):
    """綠框 = 開始、紅框 = 結束、黃箭頭 = 人物走位、藍圈 = 焦點轉移。"""
    W, H, end = 1280, 720, sh.at(sh.beats)[0]
    px = lambda cam, p: (lambda q: (q[0] * W, (1 - q[1]) * H))(cam.project(p)[0])
    r, u, f = end.axes
    z = float((sh.cam.target - end.pos) @ f)               # 在原目標所在的深度比較前後框
    hw = z * SENSOR / 2 / end.lens
    quad = [px(sh.cam, end.pos + f * z + r * hw * x + u * hw / ASPECT * y) for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
    pad = 40 + int(max(0, *(max(-x, x - W) for x, _ in quad), *((max(-y, y - H)) * ASPECT for _, y in quad)))
    pw, ph, strip = W + pad * 2, H + int(pad * 2 / ASPECT), int(120 * (W + pad * 2) / 1360)
    zoom = strip / 120
    im = Image.new("RGB", (pw, ph + strip), "#20242b")
    ox, oy = pad, int(pad / ASPECT)
    im.paste(Image.open(image).convert("RGB").resize((W, H)), (ox, oy))
    d = ImageDraw.Draw(im)
    at = lambda p: (p[0] + ox, p[1] + oy)
    d.rectangle([ox, oy, ox + W, oy + H], outline="#35d07f", width=6)
    if "by" in sh.m:
        q = [at(p) for p in quad]
        d.line([*q, q[0]], fill="#ff4d4d", width=6, joint="curve")
        for a, b in zip([(ox, oy), (ox + W, oy), (ox + W, oy + H), (ox, oy + H)], q):
            _arrow(d, a, b, "#ff4d4d", 4)
    for i, step in sh.m.get("walk", {}).items():
        if i == "umbrella":
            continue
        p = sh.ents[i].pos + UP * .05
        _arrow(d, at(px(sh.cam, p)), at(px(sh.cam, p + np.array([*step, 0]))), "#ffd23f", 8)
    if "focus" in sh.m and sh.m["focus"][0] != sh.m["focus"][1]:
        pts = []
        for n, i in enumerate(sh.m["focus"][:2], 1):
            e = sh.ents[i]
            x, y = at(px(sh.cam, e.head if e.head is not None else np.mean([p.center for p in e.parts], axis=0)))
            pts.append((x, y))
            d.ellipse([x - 34, y - 34, x + 34, y + 34], outline="#49b6ff", width=6)
            d.text((x + 38, y - 40), str(n), font=_font(34), fill="#49b6ff", stroke_width=3, stroke_fill="black")
        _arrow(d, *pts, "#49b6ff", 4)
    d.text((24, ph + 12 * zoom), f"{sh.id} {sh.s['title']}　{sh.beats * 60 / sh.spec['scene']['bpm']:.1f} 秒　{sh.s['lens']}mm", font=_font(int(30 * zoom)), fill="white")
    text, size = describe(sh), int(28 * zoom)
    while d.textlength(text, font=_font(size)) > pw - 48:
        size -= 1
    d.text((24, ph + 62 * zoom), text, font=_font(size), fill="#ffd9a0")
    im.save(out, quality=92)


# ---------- 3D 預演 ----------
def previs(sh, out, fps, size=(854, 480), samples=4):
    """逐格渲染灰模。沒有任何動態的鏡頭只算一格再重複。"""
    import bpy
    from mathutils import Matrix, Vector

    from . import render as R
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine, sc.cycles.device = "CYCLES", "CPU"
    sc.render.resolution_x, sc.render.resolution_y = size
    sc.render.use_persistent_data = True                       # 靜態場景不必每格重建
    sc.cycles.samples, sc.cycles.use_denoising = samples, True
    sc.cycles.denoising_quality, sc.cycles.denoising_prefilter = "FAST", "NONE"
    sc.cycles.max_bounces = 3
    sc.view_settings.view_transform = "Standard"
    sc.render.image_settings.file_format = "PNG"
    world = sc.world = bpy.data.worlds.new("world")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background") or world.node_tree.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (0.75, 0.82, 0.9, 1), 0.9
    groups = {}
    for e in sh.ents.values():
        for p in e.parts:
            R._primitive(p)
            owner = e.id if e.id in sh.m.get("walk", {}) else None
            groups.setdefault((owner, p.pass_light), []).append(bpy.context.object)
    walkers = {}
    for (owner, _), obs in groups.items():                     # 合併零件：否則每格都要重算數百個倒角
        bpy.ops.object.select_all(action="DESELECT")
        for o in obs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = obs[0]
        bpy.ops.object.convert(target="MESH")
        bpy.ops.object.join()
        if owner:
            walkers.setdefault(owner, []).append((obs[0], obs[0].location.copy()))
    bpy.ops.object.light_add(type="SUN", rotation=(np.radians(40), np.radians(-18), 0))
    bpy.context.object.data.energy, bpy.context.object.data.angle = 2.2, 0.15
    data = bpy.data.cameras.new("cam")
    data.sensor_width, data.clip_start = SENSOR, 0.05
    ob = sc.camera = bpy.data.objects.new("cam", data)
    sc.collection.objects.link(ob)
    frames = out / "frames" / sh.id
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir(parents=True)
    total = round(sh.beats * 60 / sh.spec["scene"]["bpm"] * fps)
    for n in range(1 if sh.still else total):
        cam, walk, focus = sh.at(n / max(total - 1, 1) * sh.beats)
        r, u, f = cam.axes
        M = np.eye(4)
        M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, u, -f, cam.pos
        ob.matrix_world, data.lens = Matrix(M.tolist()), cam.lens
        data.dof.use_dof = focus is not None
        if focus is not None:
            data.dof.focus_distance, data.dof.aperture_fstop = focus, 0.8
        for i, d in walk.items():
            for part, home in walkers[i]:
                part.location = home + Vector(d)
        sc.render.filepath = str(frames / f"{n:04d}.png")
        bpy.ops.render.render(write_still=True)
    for n in range(1, total if sh.still else 0):
        shutil.copy(frames / "0000.png", frames / f"{n:04d}.png")
    (out / "end").mkdir(exist_ok=True)
    Image.open(frames / f"{total - 1:04d}.png").convert("RGB").save(out / "end" / f"{sh.id}.jpg", quality=92)
    (out / "clips").mkdir(exist_ok=True)
    _encode(frames, fps, out / "clips" / f"{sh.id}.mp4")


def _encode(frames, fps, dest, audio=None):
    extra = ["-i", str(audio), "-c:a", "aac", "-b:a", "192k", "-shortest"] if audio else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", str(frames / "%04d.png"), *extra, "-c:v", "libx264", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest)], check=True)


def join(all_shots, out, fps, audio):
    """把各鏡接成一支，畫面下方標出鏡號與運鏡，並配上試聽音樂。"""
    tmp = out / "frames" / "_all"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    n, big, small = 0, _font(24), _font(18)
    for sh, (_, a, b) in zip(all_shots, timed([x.s for x in all_shots])):
        files = sorted((out / "frames" / sh.id).glob("*.png"))
        if not files:
            raise SpecError(f"{sh.id} 還沒有預演，請先執行 previs")
        stop = round(b * fps)                  # 用累計時間取整，避免每鏡誤差累積
        for k in range(stop - n):
            im = Image.new("RGB", (854, 544), "#20242b")
            im.paste(Image.open(files[min(k, len(files) - 1)]), (0, 0))
            d = ImageDraw.Draw(im)
            d.text((12, 486), f"{sh.id} {sh.s['title']}", font=big, fill="white")
            d.text((12, 517), describe(sh), font=small, fill="#ffd9a0")
            d.text((775, 490), f"{(n + k) / fps:05.2f}s", font=small, fill="#9fb3c8")
            im.save(tmp / f"{n + k:04d}.png", compress_level=1)
        n = stop
    _encode(tmp, fps, out / "previs.mp4", audio if audio.exists() else None)
    shutil.rmtree(tmp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("step", choices=["check", "boards", "previs", "join"])
    ap.add_argument("--shots", nargs="+")
    ap.add_argument("--fps", type=int, default=12)
    a = ap.parse_args()
    try:
        every = shots(a.scene)
        todo = [s for s in every if not a.shots or s.id in a.shots]
        if errors := [e for s in todo for e in check(s)]:
            sys.exit("[運鏡檢查未通過]\n" + "\n".join(errors))
        print(f"運鏡檢查通過：{len(todo)} 鏡")
        src = ROOT / "output" / every[0].spec["scene"]["id"]
        out = src / "motion"
        out.mkdir(parents=True, exist_ok=True)
        if a.step == "boards":
            (out / "boards").mkdir(exist_ok=True)
            for s in todo:
                board(s, src / f"{s.id}_final.png", out / "boards" / f"{s.id}.jpg")
        elif a.step == "previs":
            for s in todo:
                previs(s, out, a.fps)
        elif a.step == "join":
            join(every, out, a.fps, ROOT / a.scene / "music/guide.mp3")
    except SpecError as e:
        sys.exit(f"[錯誤] {e}")


if __name__ == "__main__":
    main()
