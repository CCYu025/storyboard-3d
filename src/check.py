"""空間檢查：浮空、穿模、鏡頭構圖與遮擋。回傳錯誤訊息清單。"""
from itertools import combinations

import numpy as np

from .solve import Part

TOUCH = 0.02           # 小於 2cm 的重疊視為接觸
CONTACT = 0.035        # 坐著的人與椅子、手與杯子允許稍多


def penetration(a, b):
    """兩個有向包圍盒的穿透深度（分離軸定理）；未相交回傳 0。"""
    d = b.center - a.center
    axes = [*a.rot.T, *b.rot.T]
    axes += [np.cross(x, y) for x in a.rot.T for y in b.rot.T]
    best = np.inf
    for ax in axes:
        n = np.linalg.norm(ax)
        if n < 1e-6:
            continue
        ax = ax / n
        reach = np.abs(a.rot.T @ ax) @ a.size / 2 + np.abs(b.rot.T @ ax) @ b.size / 2
        best = min(best, reach - abs(d @ ax))
        if best <= 0:
            return 0.0
    return float(best)


def collisions(ents, objs):
    contact = {frozenset((i, o[k])) for i, o in objs.items() for k in ("reach",) if k in o}
    contact |= {frozenset((i, o["place"][k])) for i, o in objs.items() for k in ("sit_on", "hang_on") if k in o["place"]}
    box = {i: [(p.corners().min(0), p.corners().max(0)) for p in e.parts] for i, e in ents.items()}
    err = []
    for a, b in combinations(ents.values(), 2):
        limit = CONTACT if frozenset((a.id, b.id)) in contact else TOUCH
        worst = (0.0, "", "")
        for p, (pl, ph) in zip(a.parts, box[a.id]):
            for q, (ql, qh) in zip(b.parts, box[b.id]):
                if (pl < qh).all() and (ql < ph).all():
                    worst = max(worst, (penetration(p, q), p.name, q.name))
        if worst[0] > limit:
            err.append(f"穿模: {a.id}({worst[1]}) 與 {b.id}({worst[2]}) 重疊 {worst[0] * 100:.0f}cm")
    return err


def supports(ents, objs, catalog, set_):
    err = []
    x0, y0, x1, y1 = set_["floor"]
    for i, o in objs.items():
        e, asset = ents[i], catalog["props"].get(o["asset"], {})
        x, y, z = e.pos
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            err.append(f"出界: {i} 不在場景地板範圍內")
        if "on" in o["place"]:
            base = ents[o["place"]["on"]]
            half = np.array(catalog["props"][objs[base.id]["asset"]]["surface"]["size"]) / 2
            local = (np.vstack([p.corners() for p in e.parts]) - base.pos) @ np.column_stack(
                [[np.cos(base.yaw), np.sin(base.yaw), 0], [-np.sin(base.yaw), np.cos(base.yaw), 0]])
            if (np.abs(local) > half + 1e-6).any():
                err.append(f"浮空: {i} 超出 {base.id} 的檯面邊緣")
        elif asset.get("mount") == "ceiling":
            if abs(z - set_["ceiling"]) > 0.01:
                err.append(f"浮空: {i} 沒有掛在天花板上（z={z:.2f}）")
        elif asset.get("mount") == "wall":
            pts = np.vstack([p.corners() for p in e.parts])
            lo, hi = pts.min(0) - 0.02, pts.max(0) + 0.02
            if not any((p.corners().min(0) <= hi).all() and (p.corners().max(0) >= lo).all() for p in ents["set"].parts):
                err.append(f"浮空: {i} 沒有貼著牆面或窗台")
        elif not {"sit_on", "hang_on"} & set(o["place"]):
            low = min(p.corners()[:, 2].min() for p in e.parts)
            if low > 0.015 and any(      # 放在窗台等場景平面上
                    abs(p.corners()[:, 2].max() - low) < 0.015 and (np.abs((e.pos - p.center)[:2]) <= p.size[:2] / 2 + 0.01).all()
                    for p in ents["set"].parts):
                continue
            if abs(low) > 0.015:
                err.append(f"{'浮空' if low > 0 else '陷入地面'}: {i} 底部高度 {low:+.2f}m")
    return err


def clearance(ents, objs, catalog, set_):
    """落地道具不可侵入動線淨空區；掛牆與吊掛的不算。"""
    err = []
    for name, (x0, y0, x1, y1) in set_.get("keep_clear", {}).items():
        zone = Part("zone", name, "box", np.array([(x0 + x1) / 2, (y0 + y1) / 2, 1.0]), np.eye(3), np.array([x1 - x0, y1 - y0, 2.0]), "")
        for e in ents.values():
            if e.kind == "prop" and "hang_on" not in objs[e.id]["place"] and "mount" not in catalog["props"][objs[e.id]["asset"]] and (d := max(penetration(p, zone) for p in e.parts)) > TOUCH:
                err.append(f"擋住動線: {e.id} 侵入「{name}」淨空區 {d * 100:.0f}cm")
    return err


def ray_hit(origin, target, part):
    """線段是否穿過包圍盒；回傳進入點比例 0~1，沒有則 None。"""
    o = part.rot.T @ (origin - part.center)
    d = part.rot.T @ (target - origin)
    h = part.size / 2
    lo, hi = 0.0, 1.0
    for k in range(3):
        if abs(d[k]) < 1e-9:
            if abs(o[k]) > h[k]:
                return None
            continue
        a, b = sorted(((-h[k] - o[k]) / d[k], (h[k] - o[k]) / d[k]))
        lo, hi = max(lo, a), min(hi, b)
        if lo > hi:
            return None
    return lo


def shot_checks(shot, cam, ents):
    err = []
    subjects = shot.get("subjects") or ([shot["subject"]] if "subject" in shot else [])
    for i in subjects:
        e, part = ents[i], "頭部"
        aim = e.head
        if aim is None:                    # 道具沒有頭，改看外框中心
            pts, part = np.vstack([p.corners() for p in e.parts]), "中心"
            aim = (pts.min(0) + pts.max(0)) / 2
        u, v, z = cam.project(aim)[0]
        if not (z > 0 and 0.03 < u < 0.97 and 0.03 < v < 0.97):
            err.append(f"{shot['id']}: {i} 的{part}不在畫面內")
            continue
        for e in ents.values():
            if e.id != i and any(ray_hit(cam.pos, aim, p) is not None for p in e.parts):
                err.append(f"{shot['id']}: {i} 的{'臉' if part == '頭部' else part}被 {e.id} 擋住")
    if "over" in shot:
        pts = np.vstack([p.corners() for p in ents[shot["over"]].parts if p.name in ("head", "torso", "upper_arm_l", "upper_arm_r")])
        uv = cam.project(pts)
        inside = (uv[:, 2] > 0) & (np.abs(uv[:, 0] - 0.5) < 0.5) & (np.abs(uv[:, 1] - 0.5) < 0.5)
        if not inside.any():
            err.append(f"{shot['id']}: 前景的 {shot['over']} 沒有入鏡")
    for e in ents.values():
        if any((np.abs(p.rot.T @ (cam.pos - p.center)) < p.size / 2 + 0.05).all() for p in e.parts):
            err.append(f"{shot['id']}: 攝影機卡在 {e.id} 裡")
    return err


def axis_side(shot, cam, ents, objs):
    """回傳 (兩位角色, 攝影機在軸線哪一側)；沒有軸線或幾乎在線上則為 None。"""
    if shot["type"] == "ots":
        pair = [shot["over"], shot["subject"]]
    elif shot["type"] in ("wide", "insert", "view"):
        pair = (shot.get("subjects") or [])[:2]
    else:
        pair = [shot["subject"], objs[shot["subject"]].get("facing")]
    if len({*map(str, pair)}) < 2 or any(p not in ents or ents[p].kind != "character" for p in pair):
        return None
    a, b = sorted(pair)
    line, to = (ents[b].head - ents[a].head)[:2], (cam.pos - ents[a].head)[:2]
    s = (line[0] * to[1] - line[1] * to[0]) / np.linalg.norm(line)     # 攝影機與軸線的距離（帶正負號）
    return None if abs(s) < 0.1 else ((a, b), s > 0)


def axis_checks(shots, cams, ents, objs):
    err, side = [], {}
    for shot, cam in zip(shots, cams):
        r = axis_side(shot, cam, ents, objs)
        if r is None:
            continue
        pair, s = r
        if side.get(pair, s) != s and not shot.get("cross_axis"):
            err.append(f"{shot['id']}: 越過 {pair[0]} 與 {pair[1]} 的 180 度軸線（刻意越軸請加 cross_axis: true）")
        else:
            side[pair] = s
    return err


def run_all(spec, ents, cams):
    objs = {o["id"]: o for o in spec["scene"]["objects"]}
    set_ = spec["catalog"]["sets"][spec["scene"]["set"]]
    err = supports(ents, objs, spec["catalog"], set_) + collisions(ents, objs) + clearance(ents, objs, spec["catalog"], set_)
    err += axis_checks(spec["shots"], cams, ents, objs)
    for shot, cam in zip(spec["shots"], cams):
        err += shot_checks(shot, cam, ents)
    return err
