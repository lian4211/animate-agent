"""tests/test_pose_drive.py —— 姿态重定向 / 关键点格式 / 平滑 / 重采样 / 烘焙 单测"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pytest

import pose_drive as pd


# ---------------------------------------------------------------- 工具
def landmarks_from_rig(rig):
    """从 rig 当前姿势的世界矩阵反推关键点（像素坐标）"""
    names = ["shoulder_L", "elbow_L", "wrist_L", "shoulder_R", "elbow_R", "wrist_R",
             "hip_L", "knee_L", "ankle_L", "hip_R", "knee_R", "ankle_R", "head"]
    out = {}
    for n in names:
        p = rig.world(n).apply((0, 0))
        out["nose" if n == "head" else n] = [p[0], p[1]]
    return out


# ---------------------------------------------------------------- 重定向回环
def test_retarget_roundtrip():
    doc, rig = pd.build_demo_doc()
    # 帧 1：静止（锚点）
    rest_lm = landmarks_from_rig(rig)
    # 帧 2：复合姿势（头保持 0，其余多关节 + 根平移）
    pose = {"pelvis": 5, "chest": 10, "shoulder_L": 30, "elbow_L": -40,
            "shoulder_R": -20, "elbow_R": 25, "hip_L": 15, "knee_L": 20,
            "hip_R": -25, "knee_R": 35}
    rig.pose(pose)
    rig.translate(12, -8)
    posed_lm = landmarks_from_rig(rig)

    frames = pd.retarget_frames([rest_lm, posed_lm])
    assert len(frames) == 2
    f1, f2 = frames
    for n in pose:
        assert f1["angles"][n] == pytest.approx(0.0, abs=1e-6), n
        assert f2["angles"][n] == pytest.approx(pose[n], abs=1e-6), n
    # 根平移：帧1=0，帧2=(12,-8)
    assert f1["root"] == pytest.approx((0.0, 0.0), abs=1e-6)
    assert f2["root"] == pytest.approx((12.0, -8.0), abs=1e-6)


def test_retarget_scale_and_mirror():
    doc, rig = pd.build_demo_doc()
    rest_lm = landmarks_from_rig(rig)
    rig.pose({"shoulder_L": 30, "elbow_L": -40})
    rig.translate(10, 4)
    posed_lm = landmarks_from_rig(rig)
    frames = pd.retarget_frames([rest_lm, posed_lm], scale=2.0)
    assert frames[1]["root"] == pytest.approx((20.0, 8.0), abs=1e-6)
    # 镜像：L/R 交换且 x 取反 -> 左臂 30 度映射到右臂 -30 度（符号取反）
    mframes = pd.retarget_frames([rest_lm, posed_lm], mirror=True)
    assert mframes[1]["angles"]["shoulder_R"] == pytest.approx(-30.0, abs=1e-6)
    assert mframes[1]["angles"]["elbow_R"] == pytest.approx(40.0, abs=1e-6)
    assert mframes[1]["root"] == pytest.approx((-10.0, 4.0), abs=1e-6)


def test_retarget_missing_landmarks_hold_last():
    f1 = {"shoulder_L": [100, 100], "elbow_L": [100, 172], "wrist_L": [100, 238],
          "shoulder_R": [200, 100], "elbow_R": [200, 172], "wrist_R": [200, 238],
          "hip_L": [140, 200], "hip_R": [180, 200],
          "knee_L": [140, 288], "knee_R": [180, 288]}
    # 帧 2 手臂抬起（肘左移 90 度），帧 3 缺手臂关键点应沿用帧 2 角度
    f2 = dict(f1)
    f2["elbow_L"] = [100 - 72, 100]      # 水平向左 -> 相对静止(向下) 旋转 +90?
    f3 = {k: v for k, v in f2.items() if not k.endswith("_L") or k in ("hip_L", "knee_L")}
    frames = pd.retarget_frames([f1, f2, f3])
    a2 = frames[1]["angles"]["shoulder_L"]
    assert abs(a2) > 1.0
    assert frames[2]["angles"]["shoulder_L"] == pytest.approx(a2, abs=1e-9)


# ---------------------------------------------------------------- 关键点格式
def test_mediapipe_to_named():
    pts = [[0.0, 0.0, 0.0] for _ in range(33)]
    pts[0] = [0.5, 0.1, 0.0]      # nose
    pts[11] = [0.25, 0.4, 0.0]    # left_shoulder
    pts[12] = [0.75, 0.4, 0.0]    # right_shoulder
    pts[13] = [0.2, 0.55, 0.0]    # left_elbow
    pts[14] = [0.8, 0.55, 0.0]    # right_elbow
    named = pd.mediapipe_to_named(pts, 640, 480)
    assert named["nose"] == pytest.approx((320.0, 48.0))
    assert named["shoulder_L"] == pytest.approx((160.0, 192.0))
    assert named["shoulder_R"] == pytest.approx((480.0, 192.0))
    assert named["elbow_L"] == pytest.approx((128.0, 264.0))
    assert named["elbow_R"] == pytest.approx((512.0, 264.0))


def test_normalize_frames_both_formats():
    named = {"fps": 12, "frames": [{"landmarks": {"nose": [1, 2], "hip_L": [3, 4]}}]}
    fps, fr = pd.normalize_frames(named)
    assert fps == 12 and fr[0]["nose"] == (1.0, 2.0)
    pts = [[0.5, 0.5, 0.0] for _ in range(33)]
    pts[0] = [0.5, 0.2, 0.0]
    raw = {"fps": 24, "width": 320, "height": 240,
           "frames": [{"pose_landmarks": pts}]}
    fps2, fr2 = pd.normalize_frames(raw)
    assert fps2 == 24 and fr2[0]["nose"] == pytest.approx((160.0, 48.0))
    # dict 包裹的 pose_landmarks.landmark 也可解析
    raw3 = {"fps": 24, "width": 320, "height": 240,
            "frames": [{"pose_landmarks": {"landmark": [{"x": 0.5, "y": 0.2, "z": 0}
                                                         for _ in range(33)]}}]}
    _, fr3 = pd.normalize_frames(raw3)
    assert fr3[0]["nose"] == pytest.approx((160.0, 48.0))


def test_normalize_frames_bad_format():
    with pytest.raises(ValueError):
        pd.normalize_frames({"frames": [{"foo": 1}]})


# ---------------------------------------------------------------- 平滑 / 重采样
def test_smooth_series():
    noisy = [0.0, 10.0, 0.0, 10.0, 0.0]
    assert pd.smooth_series(noisy, 0) == noisy
    sm = pd.smooth_series(noisy, 3)
    assert len(sm) == len(noisy)
    assert sm[2] == pytest.approx(20 / 3, abs=1e-6)     # (10+0+10)/3
    assert max(sm) < 10.0 and min(sm) > 0.0 or sm[0] == pytest.approx(5.0)


def test_apply_to_rig_resample_and_cap():
    doc, rig = pd.build_demo_doc()
    poses = [{"frame": i, "angles": {"shoulder_L": i * 10.0}, "root": (i * 1.0, 0.0)}
             for i in range(1, 4)]          # 3 帧 @12fps
    info = pd.apply_to_rig(rig, poses, fps_in=12, fps_out=24)
    assert info["frames"] == 5              # (3-1)*2+1
    assert info["keys"] == 5
    assert sorted(rig.keys) == [1, 2, 3, 4, 5]
    # 源帧 1/2/3 值为 10/20/30；输出帧 3 对应源索引 1（值 20）
    assert rig.keys[3]["angles"]["shoulder_L"] == pytest.approx(20.0, abs=1e-6)
    assert rig.keys[5]["angles"]["shoulder_L"] == pytest.approx(30.0, abs=1e-6)
    assert rig.keys[3]["root"][0] == pytest.approx(2.0, abs=1e-6)
    # max_frames 截断
    doc2, rig2 = pd.build_demo_doc()
    info2 = pd.apply_to_rig(rig2, poses, fps_in=24, fps_out=24, max_frames=2)
    assert info2["frames"] == 2 and sorted(rig2.keys) == [1, 2]


# ---------------------------------------------------------------- 端到端（不出 Animate）
def test_run_from_landmarks_json(tmp_path):
    doc, rig = pd.build_demo_doc()
    rest_lm = landmarks_from_rig(rig)
    rig.pose({"shoulder_L": 45, "elbow_L": -30, "hip_R": 20, "knee_R": 25})
    rig.translate(6, -4)
    posed_lm = landmarks_from_rig(rig)
    data = {"fps": 24, "frames": [
        {"landmarks": rest_lm}, {"landmarks": posed_lm},
        {"landmarks": posed_lm},
    ]}
    kp = tmp_path / "kp.json"
    kp.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "driven.fla"
    res = pd.run(landmarks_path=str(kp), out_fla=str(out), fps=24)
    assert res["ok"] and res["source"] == "landmarks"
    assert res["frames"] == 3
    assert out.is_file() and out.stat().st_size > 1000
    assert res["bake"]["keyframes_written"] > 0
    # 产物可被 xfl_analyze 读取（说明 FLA 结构合法）
    import xfl_analyze
    rep = xfl_analyze.analyze(str(out), verbose=False)
    assert rep is not None


def test_main_video_missing_dep_returns_2(tmp_path):
    rc = pd.main(["--video", str(tmp_path / "nope.mp4"), "-o", str(tmp_path / "x.fla")])
    assert rc == 2


def test_build_demo_doc_parts_and_layers():
    doc, rig = pd.build_demo_doc()
    assert len(rig.joints) == len(pd.HUMANOID_JOINTS)
    assert len(rig.parts) == len(pd._DEMO_PARTS)
    for p in rig.parts:
        assert p.layer in doc.layer_frames
