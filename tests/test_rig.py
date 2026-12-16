"""tests/test_rig.py —— 关节树 / FK / IK / 关键姿势 / 烘焙 / 曝光表 单测（纯 Python）"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from geom import Mat
from rig import Rig, mirror_pose, solve_two_bone
from anbuild import Doc


def approx_mat(m, expected, eps=1e-6):
    for x, y in zip(m.to_tuple(), expected.to_tuple()):
        assert abs(x - y) <= eps, f"{m} != {expected}"


def make_arm_rig():
    rig = Rig()
    rig.joint("chest", parent=None, at=(100, 100))
    rig.joint("shoulder_L", parent="chest", at=(-60, -40))
    rig.joint("elbow_L", parent="shoulder_L", at=(0, 70))
    rig.joint("wrist_L", parent="elbow_L", at=(0, 65))
    return rig


def test_fk_world_matrix():
    rig = make_arm_rig()
    # 初始：shoulder 在 (40,60)，elbow 在 (40,130)，wrist 在 (40,195)
    assert rig.world("shoulder_L").apply((0, 0)) == pytest.approx((40, 60))
    assert rig.world("elbow_L").apply((0, 0)) == pytest.approx((40, 130))
    assert rig.world("wrist_L").apply((0, 0)) == pytest.approx((40, 195))
    # shoulder 转 90°（顺时针）：elbow 局部 (0,70) -> (-70,0) 相对 shoulder
    rig.pose({"shoulder_L": 90})
    assert rig.world("elbow_L").apply((0, 0)) == pytest.approx((40 - 70, 60))
    # wrist 继续沿肩旋转后的方向：shoulder 处旋转 90°，elbow->wrist 偏移 (0,65) 同样旋转
    assert rig.world("wrist_L").apply((0, 0)) == pytest.approx((40 - 135, 60))


def test_limits_clamp():
    rig = Rig()
    rig.joint("j", limits=(-30, 45))
    rig.pose({"j": 100})
    assert rig.joints["j"].angle == 45
    rig.pose({"j": -100})
    assert rig.joints["j"].angle == -30


def test_mirror_pose():
    p = {"shoulder_L": 20, "elbow_L": -35, "chest": 5}
    m = mirror_pose(p)
    assert m == {"shoulder_R": -20, "elbow_R": 35, "chest": -5}
    assert mirror_pose(m) == p


def test_mirror_world_symmetry():
    rig = Rig()
    rig.joint("chest", at=(100, 100))
    rig.joint("shoulder_L", parent="chest", at=(-50, -30))
    rig.joint("shoulder_R", parent="chest", at=(50, -30))
    rig.pose({"shoulder_L": 30})
    rig.pose(mirror_pose({"shoulder_L": 30}))
    pl = rig.world("shoulder_L").apply((0, 40))
    pr = rig.world("shoulder_R").apply((0, 40))
    assert pl[0] + pr[0] == pytest.approx(200)
    assert pl[1] == pytest.approx(pr[1])


def test_two_bone_solver_reachable():
    target = (36, 48)          # 距根 60px，在 50+50 可达范围内
    root_frame, mid_frame, ok = solve_two_bone((0, 0), (0, 50), (0, 50), target, bend=1)
    assert ok

    def end_pos(bend):
        rf, mf, _ = solve_two_bone((0, 0), (0, 50), (0, 50), target, bend=bend)
        phi = math.radians(90)   # 骨骼偏移 (0,50) 在局部坐标中的方向
        a1 = math.radians(rf) + phi
        mid = (50 * math.cos(a1), 50 * math.sin(a1))
        a2 = math.radians(rf + mf) + phi
        return (mid[0] + 50 * math.cos(a2), mid[1] + 50 * math.sin(a2))
    for bend in (1, -1):
        ex, ey = end_pos(bend)
        assert (ex, ey) == pytest.approx(target, abs=1e-6)


import math  # noqa: E402


def test_ik_end_effector_reaches_target():
    rig = make_arm_rig()
    # shoulder(40,60) -> elbow len 70 -> wrist len 65；目标在肩附近 100px 内
    target = (100, 120)
    ok = rig.ik("wrist_L", target, bend=1)
    assert ok
    wpos = rig.world("wrist_L").apply((0, 0))
    assert wpos == pytest.approx(target, abs=1e-6)
    # 另一弯曲方向也能到达同一目标，但肘部在另一侧
    rig2 = make_arm_rig()
    rig2.ik("wrist_L", target, bend=-1)
    e1 = rig.world("elbow_L").apply((0, 0))
    e2 = rig2.world("elbow_L").apply((0, 0))
    assert rig2.world("wrist_L").apply((0, 0)) == pytest.approx(target, abs=1e-6)
    assert e1 != pytest.approx(e2)


def test_ik_unreachable_straightens():
    rig = make_arm_rig()
    ok = rig.ik("wrist_L", (40, 60 + 500), bend=1)
    assert ok is False
    wpos = rig.world("wrist_L").apply((0, 0))
    # 超距时自然伸直：沿目标方向、长度 70+65
    assert wpos == pytest.approx((40, 60 + 135), abs=1e-3)


def test_keys_interpolate_angles():
    rig = make_arm_rig()
    rig.key(1, angles={"shoulder_L": 0, "elbow_L": 0}, easing="linear")
    rig.key(11, angles={"shoulder_L": 100, "elbow_L": -40})
    m6 = rig.matrices_at(6)
    # t=0.5 -> shoulder=50, elbow=-20
    rig.pose({"shoulder_L": 50, "elbow_L": -20})
    approx_mat(m6["elbow_L"], rig.world("elbow_L"), 1e-9)


def test_keys_ik_target_interpolation():
    rig = make_arm_rig()
    rig.key(1, ik={"wrist_L": ((100, 120), 1)}, easing="linear")
    rig.key(11, ik={"wrist_L": ((120, 140), 1)})
    w6 = rig.matrices_at(6)["wrist_L"].apply((0, 0))
    assert w6 == pytest.approx((110, 130), abs=1e-3)


def test_bake_folds_static_segments_and_writes_matrices():
    doc = Doc(640, 480, 24, "#FFFFFF")
    doc.symbol_shape("sym_torso", lambda d: d.rect(-20, -30, 40, 60, "#336699"))
    doc.symbol_shape("sym_arm", lambda d: d.rect(-5, 0, 10, 60, "#FF9F0A"))
    rig = Rig()
    rig.joint("chest", at=(320, 240))
    rig.joint("shoulder", parent="chest", at=(20, -20))
    rig.part("torso", "sym_torso", joint="chest", layer="body", origin=(0, 0))
    rig.part("arm", "sym_arm", joint="shoulder", layer="arm", origin=(0, 0))
    rig.key(1, angles={"shoulder": 0})
    rig.key(11, angles={"shoulder": 90})
    rig.key(21, angles={"shoulder": 90})   # 10..21 静止段应折叠

    stats = rig.bake(doc, total_frames=21, step=1, easing="linear")
    assert doc.layer_frames["body"] and len(doc.layer_frames["body"]) == 1   # 静止：只写 1 帧
    assert stats["folded"] > 0
    arm_frames = sorted(e[0] for e in doc.layer_frames["arm"])
    # 帧 1..11 每帧变化（10 个关键帧），11..21 折叠
    assert arm_frames[0] == 0 and arm_frames[-1] == 10
    assert len(arm_frames) == 11

    # 校验第 6 帧（index 5）手臂矩阵 = rig 在帧 6 的世界矩阵
    inst = next(x for idx, x, _ in doc.layer_frames["arm"] if idx == 5)
    m = re.search(r'<Matrix ([^>]*)/>', inst).group(1)
    attrs = dict(re.findall(r'(\w+)="([^"]*)"', m))
    w = rig.matrices_at(6)["shoulder"]
    assert float(attrs["a"]) == pytest.approx(w.a, abs=1e-4)
    assert float(attrs["b"]) == pytest.approx(w.b, abs=1e-4)
    assert float(attrs["tx"]) == pytest.approx(w.tx, abs=1e-3)
    assert float(attrs["ty"]) == pytest.approx(w.ty, abs=1e-3)


def test_bake_step_downsampling():
    doc = Doc()
    doc.symbol_shape("sym", lambda d: d.rect(-5, -5, 10, 10, "#FF0000"))
    rig = Rig()
    rig.joint("j", at=(100, 100))
    rig.part("p", "sym", joint="j", layer="L")
    rig.key(1, angles={"j": 0})
    rig.key(11, angles={"j": 90})
    rig.bake(doc, total_frames=11, step=2)
    idxs = sorted(e[0] for e in doc.layer_frames["L"])
    assert idxs == [0, 2, 4, 6, 8, 10]


def test_expose_and_follow():
    doc = Doc()
    doc.symbol_shape("mouth_a", lambda d: d.ellipse(0, 0, 5, 5, "#FF0000"))
    doc.symbol_shape("mouth_o", lambda d: d.ellipse(0, 0, 5, 5, "#0000FF"))
    doc.layer("mouth")
    follow = Mat.translate(100, 50) @ Mat.rotate(90)
    doc.expose("mouth", {1: "mouth_a", 5: ("mouth_o", 10, 0, 0), 9: ("mouth_a", 0, 20)}, follow=lambda f: follow)
    entries = doc.layer_frames["mouth"]
    assert [e[0] for e in entries] == [0, 4, 8]
    inst = entries[0][1]
    m = re.search(r'<Matrix ([^>]*)/>', inst).group(1)
    attrs = dict(re.findall(r'(\w+)="([^"]*)"', m))
    # follow · T(0,0) = T(100,50) · R(90)
    assert float(attrs["a"]) == pytest.approx(0, abs=1e-6)
    assert float(attrs["b"]) == pytest.approx(1, abs=1e-6)
    assert float(attrs["tx"]) == pytest.approx(100, abs=1e-3)
    assert float(attrs["ty"]) == pytest.approx(50, abs=1e-3)
    # 第二帧：follow · T(10,0)：局部 (10,0) 旋转 90° -> (0,10) 平移 -> (100,60)
    m2 = re.search(r'<Matrix ([^>]*)/>', entries[1][1]).group(1)
    a2 = dict(re.findall(r'(\w+)="([^"]*)"', m2))
    assert float(a2["tx"]) == pytest.approx(100, abs=1e-3)
    assert float(a2["ty"]) == pytest.approx(60, abs=1e-3)


def test_rig_expose_follows_joint_in_bake():
    doc = Doc()
    doc.symbol_shape("sym", lambda d: d.rect(-5, -5, 10, 10, "#FF0000"))
    doc.symbol_shape("m_a", lambda d: d.rect(-3, -3, 6, 6, "#00FF00"))
    rig = Rig()
    rig.joint("head", at=(200, 100))
    rig.part("h", "sym", joint="head", layer="head")
    rig.key(1, angles={"head": 0})
    rig.key(11, angles={"head": 90})
    rig.expose("mouth", {1: "m_a", 6: ("m_a", 20, 0)}, follow="head")
    rig.bake(doc, total_frames=11, step=1, easing="linear")
    entries = doc.layer_frames["mouth"]
    assert [e[0] for e in entries] == [0, 5]
    # 帧 6：head 已转 45°，口型位置 = R(45)·(20,0) + (200,100)
    m = re.search(r'<Matrix ([^>]*)/>', entries[1][1]).group(1)
    attrs = dict(re.findall(r'(\w+)="([^"]*)"', m))
    c = math.cos(math.radians(45))
    s = math.sin(math.radians(45))
    assert float(attrs["tx"]) == pytest.approx(200 + 20 * c, abs=1e-2)
    assert float(attrs["ty"]) == pytest.approx(100 + 20 * s, abs=1e-2)
