"""把關係解算成世界座標，輸出基本形狀清單（Part）。

碰撞檢查、俯視圖與 Blender 都使用同一份 Part，不會各算各的。
"""
from dataclasses import dataclass

import numpy as np

from .spec import COMPASS, SpecError

UP = np.array([0.0, 0.0, 1.0])


@dataclass
class Part:
    owner: str
    name: str
    shape: str          # box / cylinder / cone / sphere / capsule
    center: np.ndarray
    rot: np.ndarray     # 3x3，欄向量為局部 xyz 軸
    size: np.ndarray    # 局部軸向的外接尺寸
    color: str
    pass_light: bool = False   # 看得到但不擋光

    def corners(self):
        s = np.array(np.meshgrid([-1, 1], [-1, 1], [-1, 1])).reshape(3, -1).T
        return self.center + (s * self.size / 2) @ self.rot.T


@dataclass
class Entity:
    id: str
    kind: str           # set / prop / character
    pos: np.ndarray
    yaw: float          # 弧度；0 = 面向 -Y，逆時針為正
    parts: list
    head: np.ndarray = None
    look: np.ndarray = None   # 頭部朝向（水平單位向量）


def rot_z(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def bearing(v):
    """方位（0=north, 順時針）轉水平單位向量。"""
    a = np.radians(COMPASS.get(v, v) if isinstance(v, str) else v)
    return np.array([np.sin(a), np.cos(a), 0.0])


def yaw_of(d):
    """使正面 (-Y) 轉向 d 所需的 yaw。"""
    return float(np.arctan2(d[0], -d[1]))


def flat(v, where):
    v = np.array([v[0], v[1], 0.0])
    n = np.linalg.norm(v)
    if n < 1e-6:
        raise SpecError(f"{where}: 兩者位置重疊，無法決定方向")
    return v / n


def solve(spec):
    """回傳 {id: Entity}，場景本身的 id 為 "set"。"""
    cat, scene = spec["catalog"], spec["scene"]
    set_ = cat["sets"][scene["set"]]
    objs = {o["id"]: o for o in scene["objects"]}
    pos, busy, yaws = {}, [], {}

    def locate(i):
        """遞迴解位置；被引用者先解，循環引用直接報錯。"""
        if i in pos:
            return pos[i]
        if i in busy:
            raise SpecError("循環引用: " + " -> ".join(busy + [i]))
        busy.append(i)
        p = objs[i]["place"]
        asset = cat["props"].get(objs[i]["asset"], {})
        if "at" in p:
            v = set_["marks"][p["at"]] if isinstance(p["at"], str) else p["at"]
            z = v[2] if len(v) == 3 else (set_["ceiling"] if asset.get("mount") == "ceiling" else 0)
            r = np.array([v[0], v[1], z], float)
        elif "from" in p:
            r = locate(p["from"]) + bearing(p["dir"]) * p["m"]
            r[2] = 0
        elif "on" in p:
            base = locate(p["on"])
            r = base + UP * cat["props"][objs[p["on"]]["asset"]]["surface"]["z"]
            if "toward" in p:
                r = r + flat(locate(p["toward"]) - base, f"{i}.place") * p["m"]
            elif "dir" in p:
                r = r + bearing(p["dir"]) * p["m"]
        else:
            r = locate(p.get("sit_on") or p["hang_on"]).copy()
        busy.pop()
        pos[i] = r
        return r

    for i in objs:
        locate(i)

    def aim(i):
        f = objs[i].get("facing")
        if f is None:
            return None
        return flat(pos[f] - pos[i], f"{i}.facing") if f in objs else bearing(f)

    for i, o in objs.items():
        seat = o["place"].get("sit_on") or o["place"].get("hang_on")
        d = aim(seat or i)      # 坐著的人與搭著的外套跟椅子方向
        yaws[i] = 0.0 if d is None else yaw_of(d)

    out = {"set": Entity("set", "set", np.zeros(3), 0.0, _parts("set", set_, np.zeros(3), 0.0))}
    for i, o in objs.items():
        if o["asset"] in cat["props"]:
            out[i] = Entity(i, "prop", pos[i], yaws[i], _parts(i, cat["props"][o["asset"]], pos[i], yaws[i]))
    for i, o in objs.items():
        if o["asset"] in cat["characters"]:
            out[i] = _character(i, o, spec, objs, pos, yaws[i], aim(i))
    return out


def _parts(owner, asset, pos, yaw):
    R = rot_z(yaw)
    res = []
    for n, p in enumerate(asset["parts"]):
        size = np.array(p["size"], float)
        if "to" in p:               # 斜向零件：由 at 拉到 to，size = [寬, 厚]
            a, b = np.array(p["at"], float), np.array(p["to"], float)
            res.append(Part(owner, f"part{n}", p["shape"], pos + R @ (a + b) / 2, R @ _bone_rot(b - a),
                            np.array([size[0], size[1], np.linalg.norm(b - a)]), p.get("color", asset["color"]), p.get("pass_light", False)))
            continue
        c = np.array(p["at"], float) + UP * size[2] / 2
        res.append(Part(owner, f"part{n}", p["shape"], pos + R @ c, R, size, p.get("color", asset["color"]), p.get("pass_light", False)))
    return res


def _dir(angles, side):
    p, o = np.radians(angles)
    return np.array([side * np.sin(o), -np.sin(p) * np.cos(o), -np.cos(p) * np.cos(o)])


def _bone_rot(d):
    """局部 Z 對齊骨頭方向的旋轉矩陣。"""
    z = d / np.linalg.norm(d)
    ref = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    y = np.cross(z, ref)
    y /= np.linalg.norm(y)
    return np.column_stack([np.cross(y, z), y, z])


def two_bone_ik(s, t, a, b, pole):
    """已知肩與手腕，求手肘位置。構不到時拋錯，而不是默默拉長手臂。"""
    v = t - s
    d = np.linalg.norm(v)
    if d > a + b or d < abs(a - b):
        raise SpecError(f"手構不到目標（距離 {d:.2f}m，臂長 {a + b:.2f}m）")
    u = v / d
    x = (a * a - b * b + d * d) / (2 * d)
    q = pole - u * (pole @ u)
    return s + u * x + q / np.linalg.norm(q) * np.sqrt(max(a * a - x * x, 0))


def _character(i, o, spec, objs, pos, yaw, look):
    cat = spec["catalog"]
    c = cat["characters"][o["asset"]]
    H, color = c["height"], c["color"]
    seat = o["place"].get("sit_on")
    pose = spec["poses"][o.get("pose", "sit" if seat else "stand")]
    R, base = rot_z(yaw), pos[i]
    thigh_r, ankle, shin_l, thigh_l = 0.043 * H, 0.045 * H, 0.235 * H, 0.245 * H
    # 以下為角色局部座標：正面 -Y，左手邊 +X
    if seat:
        s = cat["props"][objs[seat]["asset"]]["seat"]
        hip = np.array([s[0], s[1], s[2] + thigh_r])
    else:
        hip = np.array([0, 0, ankle + (shin_l + thigh_l) * np.cos(np.radians(2))])
    parts = []

    def add(name, shape, center, rot, size, col=color):
        parts.append(Part(i, name, shape, base + R @ np.asarray(center, float), R @ rot, np.array(size, float), col))

    def bone(name, p, q, r):
        d = q - p
        add(name, "capsule", (p + q) / 2, _bone_rot(d), [2 * r, 2 * r, np.linalg.norm(d) + 2 * r])

    I = np.eye(3)
    t = np.radians(pose["torso"])
    spine = np.array([0, -np.sin(t), np.cos(t)])
    lean = np.column_stack([[1, 0, 0], np.cross(spine, [1, 0, 0]), spine])
    neck = hip + spine * 0.295 * H
    add("pelvis", "box", hip, I, [0.17 * H, 0.10 * H, 0.08 * H])
    add("torso", "box", hip + spine * 0.165 * H, lean, [0.20 * H, 0.105 * H, 0.25 * H])
    bone("neck", neck - spine * 0.01 * H, neck + spine * 0.04 * H, 0.028 * H)

    head = neck + np.array([0, -0.01 * H, 0.105 * H])
    turn = 0.0
    if look is not None:
        turn = (yaw_of(look) - yaw + np.pi) % (2 * np.pi) - np.pi
        turn = float(np.clip(turn, -np.radians(80), np.radians(80)))   # 頸部活動極限
    hr = rot_z(turn)
    add("head", "sphere", head, hr, [0.095 * H, 0.115 * H, 0.135 * H], "#e3c4a8")
    add("hair", "sphere", head + hr @ np.array([0, 0.016 * H, 0.014 * H]), hr, [0.103 * H, 0.105 * H, 0.125 * H], "#4a3728")
    add("nose", "sphere", head + hr @ np.array([0, -0.058 * H, -0.005 * H]), hr, [0.014 * H, 0.02 * H, 0.024 * H], "#d3a98a")
    for side in (1, -1):
        add("eye", "sphere", head + hr @ np.array([side * 0.02 * H, -0.050 * H, 0.010 * H]), hr, [0.012 * H] * 3, "#222222")

    for side, tag in ((1, "l"), (-1, "r")):
        h = hip + np.array([side * 0.052 * H, 0, 0])
        knee = h + _dir(pose["thigh"], side) * thigh_l
        shin = _dir(pose["shin"], side)
        drop = (knee[2] - ankle) / shin_l
        if -shin[2] > drop:                 # 腿比椅子高：小腿往前伸，避免腳穿地
            a = np.arccos(np.clip(drop, -1, 1))
            shin = np.array([0, -np.sin(a), -np.cos(a)])
        foot = knee + shin * shin_l
        bone(f"thigh_{tag}", h, knee, thigh_r)
        bone(f"shin_{tag}", knee, foot, 0.028 * H)
        add(f"foot_{tag}", "box", foot + np.array([0, -0.04 * H, -ankle / 2]), I, [0.05 * H, 0.14 * H, ankle], "#3a3a3a")

        sh = hip + spine * 0.27 * H + np.array([side * 0.125 * H, 0, 0])
        la, lf = 0.17 * H, 0.155 * H
        if tag == "r" and "reach" in o:
            g = cat["props"][objs[o["reach"]]["asset"]]["grip"]
            goal = R.T @ (pos[o["reach"]] + UP * g["z"] - base)
            back = flat(sh - goal, f"{i}.reach")
            wrist = goal + back * (g["radius"] + 0.022 * H)
            try:
                elbow = two_bone_ik(sh, wrist, la, lf, np.array([side * 0.5, 0, -1.0]))
            except SpecError as e:
                raise SpecError(f"{i} -> {o['reach']}: {e}") from None
        else:
            elbow = sh + _dir(pose["upper_arm"], side) * la
            wrist = elbow + _dir(pose["forearm"], side) * lf
        bone(f"upper_arm_{tag}", sh, elbow, 0.025 * H)
        bone(f"forearm_{tag}", elbow, wrist, 0.020 * H)
        add(f"hand_{tag}", "sphere", wrist, I, [0.044 * H] * 3, "#e3c4a8")

    f = R @ hr @ np.array([0, -1.0, 0])
    return Entity(i, "character", base, yaw, parts, base + R @ head, f)
