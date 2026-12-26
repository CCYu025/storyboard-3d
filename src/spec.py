"""讀取 YAML 並驗證格式。錯誤一次全部列出，方便 AI 一輪修完。"""
import copy
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
COMPASS = {"north": 0, "east": 90, "south": 180, "west": 270}
PLACE_KEYS = {  # 主鍵 -> (必填, 選填)
    "at": (set(), set()),
    "from": ({"dir", "m"}, set()),
    "on": (set(), {"toward", "dir", "m"}),
    "sit_on": (set(), set()),
    "hang_on": (set(), set()),
}
SHOT_KEYS = {
    "wide": ({"subjects", "from"}, {"height", "fill"}),
    "insert": ({"subjects", "from"}, {"height", "fill"}),      # 同 wide，但主體可以是道具
    "view": ({"at", "look"}, {"subjects"}),                    # 直接指定機位與目標，用於街景等建立鏡頭
    "ots": ({"over", "subject", "shoulder"}, {"back", "side"}),
    "single": ({"subject", "size"}, {"angle"}),
}
SHOT_COMMON = {"id", "type", "lens", "seconds", "action", "dialogue", "cross_axis",
               "state", "counts", "ref", "wear", "gesture", "absent", "framing", "title", "move", "emotion", "music", "cut"}
SIZES = {"ECU": 0.26, "CU": 0.48, "MCU": 0.70, "MS": 1.05, "FS": 2.1}  # 畫面高度涵蓋公尺數


class SpecError(Exception):
    pass


class _Loader(yaml.SafeLoader):
    """YAML 1.1 會把 on/off/yes/no 當布林值；這裡只認 true/false，欄位 on 才能用。"""


_Loader.yaml_implicit_resolvers = {
    ch: [(tag, rx) for tag, rx in rs if tag != "tag:yaml.org,2002:bool"]
    for ch, rs in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$"), list("tf"))


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_dir(v):
    return is_num(v) or (isinstance(v, str) and v in COMPASS)


def _yaml(path):
    try:
        return yaml.load(Path(path).read_text(encoding="utf-8"), _Loader)
    except (OSError, yaml.YAMLError) as e:
        raise SpecError(f"無法讀取 {path}: {e}") from e


def load(scene_dir):
    scene_dir = Path(scene_dir)
    spec = {
        "scene": _yaml(scene_dir / "scene.yaml"),
        "shots": _yaml(scene_dir / "shots.yaml"),
        "catalog": _yaml(ROOT / "assets/catalog.yaml"),
        "poses": _yaml(ROOT / "assets/poses.yaml"),
    }
    scene = spec["scene"]
    if isinstance(scene, dict) and "base" in scene:        # 沿用另一場的布景，只寫差異
        base = _yaml(scene_dir.parent / str(scene.pop("base")) / "scene.yaml")
        extra = scene.pop("add", [])
        spec["scene"] = scene = {**base, **scene}
        scene["objects"] = [*scene["objects"], *extra]
    sets = spec["catalog"]["sets"]
    for s in sets.values():                                # 場景可延伸另一個場景（例如店內 + 街道）
        if "extends" in s:
            b = sets[s["extends"]]
            s.update({**b, **s, "parts": b["parts"] + s["parts"], "marks": {**b.get("marks", {}), **s.get("marks", {})}})
    for s in spec["shots"] if isinstance(spec["shots"], list) else []:
        if isinstance(s, dict) and is_num(s.get("counts")) and is_num(scene.get("bpm")):
            s["seconds"] = s["counts"] * 60 / scene["bpm"]
    motion = scene_dir / "motion.yaml"                      # 運鏡只寫在 motion.yaml，這裡帶出名稱給分鏡表與上色使用
    if motion.exists():
        moves = _yaml(motion)
        for s in spec["shots"]:
            s.setdefault("move", moves.get(s["id"], {}).get("move", ""))
    errors = validate(spec)
    if errors:
        raise SpecError("\n".join(errors))
    return spec


def staged(spec, state):
    """套用站位狀態，回傳只含該狀態鏡頭的 spec。覆寫值 null 代表移除物件或欄位。"""
    sub = {**spec, "scene": copy.deepcopy(spec["scene"])}
    change = (sub["scene"].pop("states", None) or {}).get(state) or {}
    if "set" in change:                    # 整個換景：state 可直接給 set 與 objects
        sub["scene"].update(set=change["set"], objects=copy.deepcopy(change["objects"]))
    objs = []
    for o in sub["scene"]["objects"]:
        diff = change.get(o["id"], {})
        if diff is not None:
            objs.append({k: v for k, v in {**o, **diff}.items() if v is not None})
    sub["scene"]["objects"] = objs
    sub["shots"] = [s for s in spec["shots"] if s.get("state") == state]
    return sub


def stages(spec):
    """依出現順序列出 (狀態名, spec)；沒有使用狀態的場景只有一組。"""
    return [(n, staged(spec, n)) for n in dict.fromkeys(s.get("state") for s in spec["shots"])]


def _keys(where, d, required, optional, err):
    for k in sorted(required - set(d)):
        err.append(f"{where}: 缺少 {k}")
    for k in sorted(set(d) - required - optional):
        err.append(f"{where}: 不認得的欄位 {k}")


def validate(spec):
    scene, shots = spec["scene"], spec["shots"]
    if not (isinstance(scene, dict) and isinstance(scene.get("states"), dict) and isinstance(shots, list)
            and all(isinstance(s, dict) for s in shots) and isinstance(scene.get("objects"), list)):
        return _validate(spec)
    err, ids = [], [s.get("id") for s in shots]
    known = {o.get("id") for o in scene["objects"]}
    err += [f"{i}: 鏡頭 id 重複" for i in sorted({str(i) for i in ids if ids.count(i) > 1})]
    err += [f"{s.get('id')}: 找不到狀態 {s['state']}" for s in shots if s.get("state") is not None and s["state"] not in scene["states"]]
    for n, change in scene["states"].items():
        here = {o.get("id") for o in (change or {}).get("objects", [])} | {"set", "objects"} if "set" in (change or {}) else known
        err += [f"states.{n}: 找不到物件 {i}" for i in sorted(set(change or {}) - here)]
    for n, sub in stages(spec):
        err += [f"[{n or '初始'}] {e}" for e in _validate(sub)]
    return err


def _validate(spec):
    err = []
    scene, shots, cat = spec["scene"], spec["shots"], spec["catalog"]
    if not isinstance(scene, dict) or not isinstance(scene.get("objects"), list):
        return ["scene.yaml: 必須包含 objects 清單"]
    if not isinstance(shots, list) or not shots:
        return ["shots.yaml: 必須是非空清單"]
    _keys("scene", scene, {"id", "title", "set", "objects"}, {"time", "bpm"}, err)
    if scene.get("time", "day") not in ("day", "evening"):
        err.append(f"scene.time: {scene['time']} 必須是 day 或 evening")
    set_ = cat["sets"].get(scene.get("set"))
    if set_ is None:
        err.append(f"scene: 找不到場景資產 {scene.get('set')}")
    objs = {}
    for o in scene["objects"]:
        if not isinstance(o, dict) or not isinstance(o.get("id"), str):
            err.append(f"objects: 每個物件都要有文字 id: {o}")
        elif o["id"] in objs:
            err.append(f"{o['id']}: id 重複")
        else:
            objs[o["id"]] = o
    chars = {i for i, o in objs.items() if o.get("asset") in cat["characters"]}

    def ref(where, target, pool=objs, kind="物件"):
        if not isinstance(target, str) or target not in pool:
            err.append(f"{where}: 找不到{kind} {target}")
            return False
        return True

    for i, o in objs.items():
        _keys(i, o, {"id", "asset", "place"}, {"facing", "pose", "reach"}, err)
        if i not in chars and o.get("asset") not in cat["props"]:
            err.append(f"{i}: 找不到資產 {o.get('asset')}")
        _place(i, o.get("place"), objs, chars, cat, set_, ref, err)
        f = o.get("facing")
        if f is not None and not is_dir(f):
            ref(f"{i}.facing", f)
        if i in chars:
            sitting = isinstance(o.get("place"), dict) and "sit_on" in o["place"]
            name = o.get("pose", "sit" if sitting else "stand")
            pose = spec["poses"].get(name)
            if pose is None:
                err.append(f"{i}: 找不到姿勢 {name}")
            else:
                if bool(pose.get("seated")) != sitting:
                    err.append(f"{i}: 姿勢 {name} 與 place 不符（坐姿必須搭配 sit_on）")
                if bool(pose.get("reach")) != ("reach" in o):
                    err.append(f"{i}: reach 必須搭配伸手姿勢，反之亦然")
            if "reach" in o and ref(f"{i}.reach", o["reach"]):
                if "grip" not in cat["props"].get(objs[o["reach"]].get("asset"), {}):
                    err.append(f"{i}.reach: {o['reach']} 沒有 grip，不能抓取")
        elif "pose" in o or "reach" in o:
            err.append(f"{i}: 只有角色能設定 pose / reach")

    seen = set()
    for n, s in enumerate(shots):
        if not isinstance(s, dict) or not isinstance(s.get("type"), str) or s["type"] not in SHOT_KEYS:
            err.append(f"shots[{n}]: type 必須是 {sorted(SHOT_KEYS)}")
            continue
        w = str(s.get("id", f"shots[{n}]"))
        if w in seen:
            err.append(f"{w}: 鏡頭 id 重複")
        seen.add(w)
        req, opt = SHOT_KEYS[s["type"]]
        _keys(w, s, req | {"id", "type", "lens"}, opt | SHOT_COMMON, err)
        for k in ("lens", "height", "fill", "angle", "seconds", "counts", "back", "side"):
            if k in s and (not is_num(s[k]) or (k in ("lens", "fill", "back", "side") and s[k] <= 0)):
                err.append(f"{w}: {k} 數值不正確")
        if not isinstance(s.get("cross_axis", False), bool):
            err.append(f"{w}: cross_axis 必須是 true 或 false")
        many = s["type"] in ("wide", "insert")
        subs = s.get("subjects", []) if many else [s.get(k) for k in ("subject", "over") if k in s]
        if s["type"] == "view":
            subs = s.get("subjects") or []
            if not all(isinstance(s.get(k), list) and len(s[k]) == 3 and all(map(is_num, s[k])) for k in ("at", "look")):
                err.append(f"{w}: at 與 look 必須是 [x, y, z]")
        if many and (not isinstance(subs, list) or not subs):
            err.append(f"{w}: subjects 必須是非空清單")
            subs = []
        for c in subs:
            ref(w, c, *((objs, "物件") if s["type"] in ("insert", "view") else (chars, "角色")))
        if many and "from" in s and not is_dir(s["from"]):
            err.append(f"{w}: from 必須是方位名稱或角度")
        if s["type"] == "single" and s.get("size") not in SIZES:
            err.append(f"{w}: size {s.get('size')} 不正確，必須是 {list(SIZES)}")
        if s["type"] == "ots":
            if s.get("shoulder") not in ("left", "right"):
                err.append(f"{w}: shoulder 必須是 left 或 right")
            if s.get("over") == s.get("subject"):
                err.append(f"{w}: over 與 subject 不能是同一人")
    return err


def _place(i, p, objs, chars, cat, set_, ref, err):
    main = [k for k in PLACE_KEYS if isinstance(p, dict) and k in p]
    if len(main) != 1:
        err.append(f"{i}.place: 必須剛好使用一種關係 {list(PLACE_KEYS)}")
        return
    k, v = main[0], p[main[0]]
    _keys(f"{i}.place", p, PLACE_KEYS[k][0] | {k}, PLACE_KEYS[k][1], err)
    if "m" in p and not is_num(p["m"]):
        err.append(f"{i}.place: m 必須是數字")
    if k == "at":
        if isinstance(v, str):
            if set_ and v not in set_.get("marks", {}):
                err.append(f"{i}.place: 場景沒有站位 {v}")
        elif not (isinstance(v, list) and len(v) in (2, 3) and all(map(is_num, v))):
            err.append(f"{i}.place: at 必須是站位名稱或 [x, y] / [x, y, z]")
        return
    if not ref(f"{i}.place", v):
        return
    asset = cat["props"].get(objs[v].get("asset"), {})
    if k in ("from", "on") and "dir" in p and not is_dir(p["dir"]):
        err.append(f"{i}.place: dir 必須是方位名稱或角度")
    if k == "on":
        if "surface" not in asset:
            err.append(f"{i}.place: {v} 沒有檯面")
        if ("toward" in p) + ("dir" in p) != ("m" in p):
            err.append(f"{i}.place: m 必須搭配 toward 或 dir 其中之一")
        if "toward" in p:
            ref(f"{i}.place.toward", p["toward"])
    if k == "hang_on" and not asset.get("back") and v not in chars:
        err.append(f"{i}.place: {v} 沒有椅背可以搭")
    if k == "sit_on":
        if i not in chars:
            err.append(f"{i}.place: 只有角色能使用 sit_on")
        if "seat" not in asset:
            err.append(f"{i}.place: {v} 不能坐")
