import copy

import numpy as np
import pytest

from src import check, spec as sp
from src.camera import make_camera
from src.solve import Part, solve

SCENE = sp.ROOT / "scenes/sc010"


@pytest.fixture
def spec():
    return sp.load(SCENE)


def obj(spec, i):
    return next(o for o in spec["scene"]["objects"] if o["id"] == i)


def run(spec):
    assert sp.validate(spec) == []
    ents = solve(spec)
    cams = [make_camera(s, ents) for s in spec["shots"]]
    return ents, cams, check.run_all(spec, ents, cams)


def test_scene_is_clean(spec):
    ents, cams, err = run(spec)
    assert err == []
    assert ents["ann"].look @ ents["ben"].look == pytest.approx(-1)      # 互相對視


def test_hand_reaches_cup(spec):
    ents, _, _ = run(spec)
    hand = next(p for p in ents["ann"].parts if p.name == "hand_r")
    assert np.linalg.norm((hand.center - ents["cup_a"].pos)[:2]) < 0.09


def test_screen_direction_is_kept(spec):
    """全景中 Ann 在左、Ben 在右；過肩也一樣。"""
    ents, cams, _ = run(spec)
    for c in cams[:2]:
        assert c.project(ents["ann"].head)[0, 0] < c.project(ents["ben"].head)[0, 0]


def test_one_line_move_updates_everything(spec):
    before, cams0, _ = run(copy.deepcopy(spec))
    obj(spec, "ben")["place"] = {"at": "window_spot"}
    after, cams1, err = run(spec)
    assert err == []
    assert np.allclose(before["table"].pos, after["table"].pos)
    assert after["ben"].head[2] > before["ben"].head[2] + 0.3            # 自動改為站姿
    assert all(not np.allclose(a.pos, b.pos) for a, b in zip(cams0, cams1))


def test_moving_table_carries_group(spec):
    before, _, _ = run(copy.deepcopy(spec))
    obj(spec, "table")["place"] = {"at": [0.5, 1.3]}
    after, _, err = run(spec)
    assert err == []
    for i in ("chair_a", "cup_a", "ann", "ben"):
        assert np.allclose(after[i].pos - before[i].pos, [0.5, -0.2, 0])


@pytest.mark.parametrize("target,place,word", [
    ("chair_b", {"at": [0.2, 1.5]}, "穿模"),
    ("table", {"at": [0, 1.5, 0.3]}, "浮空"),
    ("lamp", {"at": [0, 1.5, 2.0]}, "浮空"),
    ("counter", {"at": [9, 0]}, "出界"),
    ("counter", {"at": [-0.2, -1.2]}, "攝影機卡在"),
])
def test_spatial_errors(spec, target, place, word):
    if word == "攝影機卡在":
        spec["shots"] = [dict(spec["shots"][0], **{"from": 180, "height": 0.8})]
        cam = make_camera(spec["shots"][0], solve(spec))
        place = {"at": [float(cam.pos[0]), float(cam.pos[1])]}
    obj(spec, target)["place"] = place
    assert any(word in e for e in run(spec)[2])


def test_occlusion(spec):
    obj(spec, "ben")["place"] = {"at": [-0.6, -0.8]}       # 站在全景機位與 Ann 之間
    assert any("被 ben 擋住" in e for e in run(spec)[2])


def test_cup_off_table_edge(spec):
    obj(spec, "cup_a")["place"]["m"] = 0.38
    assert any("檯面邊緣" in e for e in check.supports(
        solve(spec), {o["id"]: o for o in spec["scene"]["objects"]}, spec["catalog"], spec["catalog"]["sets"]["cafe_corner"]))


def test_unreachable_cup(spec):
    obj(spec, "cup_a")["place"]["m"] = 0.0
    with pytest.raises(sp.SpecError, match="手構不到"):
        solve(spec)


def test_circular_reference(spec):
    obj(spec, "table")["place"] = {"from": "chair_a", "dir": "east", "m": 0.75}
    with pytest.raises(sp.SpecError, match="循環引用"):
        solve(spec)


def test_validation_reports_all(spec):
    obj(spec, "ann")["pose"] = "stand"
    obj(spec, "ben")["facing"] = "nobody"
    spec["shots"][2]["size"] = "HUGE"
    text = "\n".join(sp.validate(spec))
    assert "不符" in text and "nobody" in text and "HUGE" in text


def test_penetration_depth():
    def box(x):
        return Part("a", "p", "box", np.array([x, 0, 0.0]), np.eye(3), np.ones(3), "#000000")
    assert check.penetration(box(0), box(0.9)) == pytest.approx(0.1)
    assert check.penetration(box(0), box(1.1)) == 0


def test_crossing_axis(spec):
    spec["shots"][1]["shoulder"] = "right"
    assert any("180 度軸線" in e for e in run(spec)[2])
    spec["shots"][1]["cross_axis"] = True
    err = [e for e in run(spec)[2] if "180 度軸線" in e]
    assert len(err) == 1 and err[0].startswith("sh030")      # 跳回原側也算一次越軸


def test_ots_keeps_standing_head_in_frame(spec):
    obj(spec, "ben")["place"] = {"at": "window_spot"}
    ents, cams, err = run(spec)
    hair = next(p for p in ents["ben"].parts if p.name == "hair")
    assert err == [] and cams[1].project(hair.corners())[:, 1].max() < 1


def test_turnaround_views(spec):
    from src.sheets import turnaround_entities
    ents, cam = turnaround_entities(spec, "ben")
    v = [ents[f"v{n}"] for n in range(4)]
    assert np.allclose(v[0].look, [0, -1, 0]) and np.allclose(v[2].look, [-1, 0, 0]) and np.allclose(v[3].look, [0, 1, 0])
    uv = cam.project(np.vstack([p.corners() for e in v for p in e.parts]))
    assert uv[:, :2].min() > 0.01 and uv[:, :2].max() < 0.99      # 四個角度完整入鏡


def test_coat_follows_chair(spec):
    before, _, _ = run(copy.deepcopy(spec))
    obj(spec, "chair_b")["place"]["m"] = 0.85
    after, _, _ = run(spec)
    assert np.allclose(after["coat_ben"].pos - before["coat_ben"].pos, [0.1, 0, 0])


def test_wall_item_must_touch_wall(spec):
    obj(spec, "shelf")["place"] = {"at": [2.1, 1.8, 1.35]}
    assert any("沒有貼著牆面" in e for e in run(spec)[2])


def test_empty_set_and_prop_cells(spec):
    from src import setsheets
    ents = setsheets.empty_set(spec)
    assert all(e.kind != "character" for e in ents.values()) and "tree" in ents
    for a in sum(setsheets.SHEETS.values(), []):
        cell, cam = setsheets.prop_cell(spec, a)
        uv = cam.project(np.vstack([p.corners() for e in cell.values() for p in e.parts]))
        assert uv[:, :2].min() > 0 and uv[:, :2].max() < 1, a


def test_table_in_front_of_door_is_rejected(spec):
    obj(spec, "table_2")["place"] = {"at": [-3.0, -1.9]}
    assert any("擋住動線: table_2 侵入「門口」" in e for e in run(spec)[2])


def test_mv_states_and_timing():
    from src import astra
    from src.cli import prepare
    full, groups, err = prepare(sp.ROOT / "scenes/mv010")
    assert err == [] and sum(s["seconds"] for s in full["shots"]) == pytest.approx(60)
    by = {n: g for n, _, g, _ in groups}
    assert "ben" not in by["alone"] and by["back"]["cat"].pos[2] == pytest.approx(0.92)       # 貓坐在窗台
    assert "star_tree" in by["memory"] and "table" not in by["memory"]                        # 回憶整個換景
    shot = next(s for s in full["shots"] if s["title"] == "忍住")
    assert astra.visible(sp.staged(full, "alone"), shot) == ["ann"]


def test_unknown_state_is_reported():
    full = sp.load(sp.ROOT / "scenes/mv010")
    full["shots"][0]["state"] = "nope"
    assert any("找不到狀態 nope" in e for e in sp.validate(full))


def test_score_matches_the_cut():
    import runpy
    score = runpy.run_path(str(sp.ROOT / "scenes/mv010/score.py"))
    full, t, start = sp.load(sp.ROOT / "scenes/mv010"), 0, {}
    for s in full["shots"]:
        start[s["title"]], t = t, t + s["counts"]
    assert t == score["BEATS"] and full["scene"]["bpm"] == score["BPM"]
    notes = [(k, n[0]) for k, v in score["compose"]().items() for n in v]
    quiet, memory = start["擋路的貓"], start["去年的雪"]
    assert not [n for n in notes if quiet <= n[1] < memory]                      # 貓擋路時全部靜音
    assert min(b for k, b in notes if k == "music_box") == memory                # 音樂盒從回憶才出現
    assert min(b for k, b in notes if k == "bell") == start["回來"]


def test_every_mv_camera_move_is_clear():
    from src import motion
    all_shots = motion.shots("scenes/mv010")
    assert [e for s in all_shots for e in motion.check(s)] == []
    for s in all_shots:                                          # 第一格必須就是完稿的機位
        cam, walk, _ = s.at(0)
        assert np.allclose(cam.pos, s.cam.pos) and all(np.allclose(d, 0) for d in walk.values())


def test_camera_moves_go_the_named_way():
    from src.camera import Camera
    from src.motion import move_camera
    cam = Camera("t", np.array([0, -5.0, 1]), np.array([0, 0, 1.0]), 35)      # 朝北看，右手邊是東
    go = lambda **by: move_camera(cam, by, 1)
    assert np.allclose(go(dolly=1).pos, [0, -4, 1]) and np.allclose(go(truck=1).pos, [1, -5, 1])
    assert go(pan=10).target[0] > 0 and go(tilt=10).target[2] > 1 and go(orbit=20).pos[0] > 0
    assert np.isclose(np.linalg.norm(go(orbit=20).pos - cam.target), 5)


def test_motion_check_catches_a_collision():
    from src import motion
    s = next(x for x in motion.shots("scenes/mv010") if x.id == "mv030")
    s.m = {**s.m, "by": {"pedestal": -2}}
    assert any("撞到" in e for e in motion.check(s))
