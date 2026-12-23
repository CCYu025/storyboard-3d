"""鏡頭語彙（wide / ots / single）轉成攝影機位置，並提供投影。"""
from dataclasses import dataclass

import numpy as np

from .solve import UP, bearing, flat, rot_z
from .spec import SIZES, SpecError

SENSOR = 36.0          # mm，全片幅寬
ASPECT = 16 / 9


@dataclass
class Camera:
    id: str
    pos: np.ndarray
    target: np.ndarray
    lens: float

    @property
    def axes(self):
        """右、上、前。"""
        f = self.target - self.pos
        f = f / np.linalg.norm(f)
        r = np.cross(f, UP)
        r /= np.linalg.norm(r)
        return r, np.cross(r, f), f

    def project(self, pts):
        """回傳 (u, v, depth)；畫面內為 0~1，v 由下往上。"""
        r, u, f = self.axes
        d = np.atleast_2d(pts) - self.pos
        z = d @ f
        safe = np.where(z > 1e-6, z, np.nan)
        k = self.lens / SENSOR
        return np.column_stack([0.5 + k * (d @ r) / safe, 0.5 + k * ASPECT * (d @ u) / safe, z])


def make_camera(shot, ents):
    kind, lens = shot["type"], shot["lens"]
    if kind == "view":
        return Camera(shot["id"], np.array(shot["at"], float), np.array(shot["look"], float), lens)
    if kind in ("wide", "insert"):
        pts = np.vstack([p.corners() for i in shot["subjects"] for p in ents[i].parts])
        mid = (pts.min(0) + pts.max(0)) / 2
        back, fill = bearing(shot["from"]), shot.get("fill", 0.7)
        for d in np.arange(0.35, 20, 0.05):      # 由近到遠，找第一個裝得下主體的距離
            pos = mid + back * d
            pos[2] = shot.get("height", 1.5)
            cam = Camera(shot["id"], pos, mid, lens)
            uv = cam.project(pts)
            if (uv[:, 2] > 0.1).all() and (np.abs(uv[:, :2] - 0.5) <= fill / 2).all():
                return cam
        raise SpecError(f"{shot['id']}: 20m 內無法容納所有主體")
    subj = ents[shot["subject"]]
    if kind == "ots":
        over = ents[shot["over"]]
        fwd = flat(subj.head - over.head, shot["id"])
        left = np.cross(UP, fwd)
        side = left if shot["shoulder"] == "left" else -left
        back, out = shot.get("back", 1.05), shot.get("side", 0.42)
        pos = over.head - fwd * back + side * out + UP * 0.04
        # 沿兩人頭部連線的斜率升降機位，一站一坐時前景的頭才不會出鏡
        gap = np.linalg.norm((over.head - subj.head)[:2])
        pos[2] = max(0.3, pos[2] + (over.head[2] - subj.head[2]) / gap * back)
        # 主體放在三分線附近，另一側留給前景肩膀
        target = subj.head - side * 0.12 - UP * 0.10
        return Camera(shot["id"], pos, target, lens)
    frame_h = SIZES[shot["size"]]
    dist = frame_h * lens * ASPECT / SENSOR
    # 上緣保留約 12% 頭上空間；FS 時畫面中心自然落在身體中段
    top = max(p.corners()[:, 2].max() for p in subj.parts if p.name in ("head", "hair"))
    target = np.array([subj.head[0], subj.head[1], top - frame_h * 0.38])
    out = rot_z(np.radians(shot.get("angle", 0))) @ subj.look
    pos = target + out * dist
    # 視線留白：角色看向畫面哪一側，就把主體往反側移（正側面時約移 14% 畫面寬）
    right = np.cross(-out, UP)
    shift = right * (subj.look @ right) * 0.14 * frame_h * ASPECT
    pos, target = pos + shift, target + shift
    return Camera(shot["id"], pos, target, lens)
