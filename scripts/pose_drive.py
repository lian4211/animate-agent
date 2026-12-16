# -*- coding: utf-8 -*-
"""
scripts/pose_drive.py —— 视频/关键点姿态驱动 rig（P2 可选数据通道）

流程：参考视频（MediaPipe Pose，可选依赖）或关键点 JSON
      → 逐帧骨骼朝向重定向（减静止角/镜像/缩放/平滑）
      → rig.key() 关键姿势序列 → rig.bake 逐帧烘焙 → FLA

说明：
  · 核心重定向/烘焙只依赖本仓库（零第三方依赖），不需要装 MediaPipe 也能跑；
  · 视频模式需要 opencv-python + mediapipe（MediaPipe 暂不支持 Python 3.13，
    请用系统 Python 3.12 建独立 venv 安装：pip install mediapipe opencv-python）；
  · 关键点 JSON 格式（两种都支持）：
      1) 命名像素坐标：
         {"fps": 24, "width": 640, "height": 480,
          "frames": [{"frame": 1, "landmarks": {"shoulder_L": [x, y], ...}}, ...]}
      2) MediaPipe 原始 33 点（归一化坐标，自动乘 width/height 映射）：
         {"fps": 24, "width": 640, "height": 480,
          "frames": [{"pose_landmarks": [[x, y, z], ...]}]}

用法：
  python scripts/pose_drive.py --landmarks kp.json -o driven.fla
  python scripts/pose_drive.py --landmarks kp.json -o driven.fla --fps 24 --smooth 3 --mirror
  python scripts/pose_drive.py --video ref.mp4 -o driven.fla --max-frames 120
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

__all__ = [
    "HUMANOID", "MP_INDEX", "mediapipe_to_named", "normalize_frames",
    "retarget_frames", "smooth_series", "apply_to_rig", "build_demo_doc",
    "run", "extract_video_landmarks",
]

# ================================================================ 骨架规格
# 关节表：(name, parent, offset, rest_angle, limits)
# 与 smoke_character P1 同一套命名（pelvis/chest/head/shoulder_L/.../ankle_R）
HUMANOID_JOINTS = [
    ("pelvis", None, (0, 0), 0.0, None),
    ("chest", "pelvis", (0, -90), 0.0, None),
    ("head", "chest", (0, -60), 0.0, None),
    ("shoulder_L", "chest", (-52, -30), 0.0, None),
    ("elbow_L", "shoulder_L", (0, 72), 0.0, None),
    ("wrist_L", "elbow_L", (0, 66), 0.0, None),
    ("shoulder_R", "chest", (52, -30), 0.0, None),
    ("elbow_R", "shoulder_R", (0, 72), 0.0, None),
    ("wrist_R", "elbow_R", (0, 66), 0.0, None),
    ("hip_L", "pelvis", (-28, 0), 0.0, None),
    ("knee_L", "hip_L", (0, 88), 0.0, None),
    ("ankle_L", "knee_L", (0, 86), 0.0, None),
    ("hip_R", "pelvis", (28, 0), 0.0, None),
    ("knee_R", "hip_R", (0, 88), 0.0, None),
    ("ankle_R", "knee_R", (0, 86), 0.0, None),
]

# 骨骼朝向观测表：(关节, 起点关键点, 终点关键点, 参考向量(静止时该关节局部骨向量))
# 计算：世界朝向 θ = atan2(终点-起点)，φ = atan2(参考向量)，
#       关节世界旋转 A = θ - φ - Σ(祖先 A)，rig 角度差 = A - rest_angle
HUMANOID_BONES = [
    ("pelvis", "hip_L", "hip_R", (56, 0)),
    ("chest", "shoulder_L", "shoulder_R", (104, 0)),
    ("head", "shoulder_mid", "nose", (0, -1)),
    ("shoulder_L", "shoulder_L", "elbow_L", (0, 72)),
    ("elbow_L", "elbow_L", "wrist_L", (0, 66)),
    ("shoulder_R", "shoulder_R", "elbow_R", (0, 72)),
    ("elbow_R", "elbow_R", "wrist_R", (0, 66)),
    ("hip_L", "hip_L", "knee_L", (0, 88)),
    ("knee_L", "knee_L", "ankle_L", (0, 86)),
    ("hip_R", "hip_R", "knee_R", (0, 88)),
    ("knee_R", "knee_R", "ankle_R", (0, 86)),
]

HUMANOID = {
    "joints": HUMANOID_JOINTS,
    "bones": HUMANOID_BONES,
    "root": "pelvis",
    "anchor_pair": ("hip_L", "hip_R"),
    "parent": {n: p for n, p, _, _, _ in HUMANOID_JOINTS},
    "rest": {n: r for n, _, _, r, _ in HUMANOID_JOINTS},
    "limits": {n: lim for n, _, _, _, lim in HUMANOID_JOINTS if lim},
    "scale": 1.0,
}

# MediaPipe Pose 33 点下标 → 命名
MP_INDEX = {
    "nose": 0,
    "left_ear": 7, "right_ear": 8,
    "left_shoulder": 11, "right_shoulder": 12,
    "left_elbow": 13, "right_elbow": 14,
    "left_wrist": 15, "right_wrist": 16,
    "left_hip": 23, "right_hip": 24,
    "left_knee": 25, "right_knee": 26,
    "left_ankle": 27, "right_ankle": 28,
}

_DEMO_PARTS = [
    # (name, joint, layer, shape_fn)
    ("torso", "chest", "char_torso", lambda d: d.rect(-28, 0, 56, 90, "#3E7BD6")),
    ("head", "head", "char_head", lambda d: d.ellipse(0, 0, 26, 28, "#FFD3A3")),
    ("arm_L_up", "shoulder_L", "arm_L_up", lambda d: d.rect(-9, 0, 18, 72, "#F08A24")),
    ("arm_L_lo", "elbow_L", "arm_L_lo", lambda d: d.rect(-8, 0, 16, 66, "#FFB86B")),
    ("arm_R_up", "shoulder_R", "arm_R_up", lambda d: d.rect(-9, 0, 18, 72, "#F08A24")),
    ("arm_R_lo", "elbow_R", "arm_R_lo", lambda d: d.rect(-8, 0, 16, 66, "#FFB86B")),
    ("leg_L_up", "hip_L", "leg_L_up", lambda d: d.rect(-11, 0, 22, 88, "#3B4F73")),
    ("leg_L_lo", "knee_L", "leg_L_lo", lambda d: d.rect(-10, 0, 20, 86, "#5A7199")),
    ("leg_R_up", "hip_R", "leg_R_up", lambda d: d.rect(-11, 0, 22, 88, "#3B4F73")),
    ("leg_R_lo", "knee_R", "leg_R_lo", lambda d: d.rect(-10, 0, 20, 86, "#5A7199")),
]


def _wrap180(a):
    while a > 180.0:
        a -= 360.0
    while a < -180.0:
        a += 360.0
    return a


# ================================================================ 关键点输入
def mediapipe_to_named(points, width, height):
    """MediaPipe 33 点（归一化或像素）→ 命名像素坐标 dict"""
    def _xy(i):
        p = points[i]
        if isinstance(p, dict):
            p = p.get("landmark", p)
            x, y = float(p["x"]), float(p["y"])
        else:
            x, y = float(p[0]), float(p[1])
        return (x * width, y * height)

    out = {}
    for name, idx in MP_INDEX.items():
        if idx < len(points):
            side = ""
            if name.startswith("left_"):
                side = "_L"
            elif name.startswith("right_"):
                side = "_R"
            base = name.replace("left_", "").replace("right_", "")
            key = base + side if side else base
            if key == "ear":
                continue
            out[key] = list(_xy(idx))
    return out


def normalize_frames(data, width=640, height=480):
    """统一关键点 JSON 为 (fps, [named dict])。兼容命名格式与 MediaPipe 原始格式。"""
    fps = float(data.get("fps", 24))
    w = float(data.get("width", width))
    h = float(data.get("height", height))
    frames = data.get("frames") or []
    out = []
    for fr in frames:
        if "landmarks" in fr and isinstance(fr["landmarks"], dict):
            named = {k: (float(v[0]), float(v[1])) for k, v in fr["landmarks"].items()}
        elif "pose_landmarks" in fr:
            pl = fr["pose_landmarks"]
            if isinstance(pl, dict):
                pl = pl.get("landmark", [])
            named = mediapipe_to_named(pl, w, h)
        else:
            raise ValueError("frame 缺少 landmarks / pose_landmarks 字段")
        out.append(named)
    return fps, out


# ================================================================ 重定向
def _mid(pts, a, b):
    if a in pts and b in pts:
        return ((pts[a][0] + pts[b][0]) / 2.0, (pts[a][1] + pts[b][1]) / 2.0)
    return None


def _get(pts, name):
    if name == "hip_mid":
        return _mid(pts, "hip_L", "hip_R")
    if name == "shoulder_mid":
        return _mid(pts, "shoulder_L", "shoulder_R")
    return pts.get(name)


def retarget_frames(named_frames, spec=HUMANOID, scale=1.0, mirror=False,
                    anchor="first"):
    """逐帧把关键点重定向为 rig 角度差 + 根平移。

    返回 [{"frame": i(1起), "angles": {joint: deg}, "root": (dx, dy)}]
    """
    parent = spec["parent"]
    rest = spec["rest"]
    bone_map = {b[0]: b for b in spec["bones"]}
    scale = float(scale if scale is not None else spec.get("scale", 1.0))

    # 镜像：交换 L/R 关键点并取反 x
    def _mirror(pts):
        out = {}
        for k, (x, y) in pts.items():
            if k.endswith("_L"):
                nk = k[:-2] + "_R"
            elif k.endswith("_R"):
                nk = k[:-2] + "_L"
            else:
                nk = k
            out[nk] = (x, y)
        return out

    frames = []
    last = {n: 0.0 for n, _, _, _, _ in spec["joints"]}
    last_root = (0.0, 0.0)
    anchor_pt = None
    for fi, pts in enumerate(named_frames, start=1):
        if mirror:
            pts = _mirror(pts)
        if mirror:
            pts = {k: (-x, y) for k, (x, y) in pts.items()}
        A = {}
        # 按层级安全顺序（父先于子）解算：世界旋转 A 逐级累加
        order = [n for n, _, _, _, _ in spec["joints"]]
        for jn in order:
            got = False
            spec_b = bone_map.get(jn)
            if spec_b is not None:
                _, p_from, p_to, ref = spec_b
                pf, pt = _get(pts, p_from), _get(pts, p_to)
                if pf is not None and pt is not None:
                    dx, dy = pt[0] - pf[0], pt[1] - pf[1]
                    if abs(dx) + abs(dy) > 1e-6:
                        theta = math.degrees(math.atan2(dy, dx))
                        phi = math.degrees(math.atan2(ref[1], ref[0]))
                        anc = 0.0
                        cur = parent.get(jn)
                        while cur is not None:
                            anc += A.get(cur, 0.0)
                            cur = parent.get(cur)
                        A[jn] = _wrap180(theta - phi - anc)
                        last[jn] = _wrap180(A[jn] - rest.get(jn, 0.0))
                        got = True
            if not got:
                # 该帧缺关键点：沿用上一帧角度（保持祖先和一致）
                A[jn] = _wrap180(last[jn] + rest.get(jn, 0.0))
        # 根平移：骨盆位置（两髋中点）相对锚点帧的位移
        hm = _mid(pts, spec["anchor_pair"][0], spec["anchor_pair"][1])
        if hm is not None:
            if anchor_pt is None:
                anchor_pt = hm
            last_root = ((hm[0] - anchor_pt[0]) * scale, (hm[1] - anchor_pt[1]) * scale)
        angles = {n: _wrap180(A.get(n, 0.0) - rest.get(n, 0.0)) for n in order}
        frames.append({"frame": fi, "angles": angles, "root": last_root})
    return frames


def smooth_series(values, window=0):
    """移动平均平滑（window 为奇数；<=1 不平滑）"""
    w = int(window)
    n = len(values)
    if w <= 1 or n == 0:
        return list(values)
    half = w // 2
    out = []
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        out.append(sum(values[lo:hi]) / float(hi - lo))
    return out


def apply_to_rig(rig, poses, fps_in=24.0, fps_out=24.0, smooth=0, max_frames=None,
                 easing="linear"):
    """把 retarget_frames 输出写入 rig 关键姿势（按 fps 重采样 + 可选平滑）。"""
    if not poses:
        raise ValueError("no poses")
    # 时间轴重采样：输入帧 i 对应输出帧 round((i-1)/fps_in*fps_out)+1
    ratio = float(fps_out) / float(fps_in) if fps_in else 1.0
    total_src = len(poses)
    total_out = int(round((total_src - 1) * ratio)) + 1 if ratio != 1.0 else total_src
    if max_frames:
        total_out = min(total_out, int(max_frames))
    names = list(poses[0]["angles"].keys())

    def _sample(series, t_index):
        # 线性插值源序列
        i0 = int(math.floor(t_index))
        i1 = min(total_src - 1, i0 + 1)
        frac = t_index - i0
        return series[i0] + (series[i1] - series[i0]) * frac

    series = {n: smooth_series([p["angles"].get(n, 0.0) for p in poses], smooth)
              for n in names}
    root_x = smooth_series([p["root"][0] for p in poses], smooth)
    root_y = smooth_series([p["root"][1] for p in poses], smooth)

    count = 0
    for f in range(1, total_out + 1):
        ti = (f - 1) / ratio if ratio else (f - 1)
        ti = min(ti, total_src - 1)
        angles = {n: _sample(series[n], ti) for n in names}
        rx = _sample(root_x, ti)
        ry = _sample(root_y, ti)
        rig.key(f, angles=angles, root=(rx, ry), easing=easing)
        count += 1
    return {"keys": count, "frames": total_out, "fps_in": fps_in, "fps_out": fps_out}


# ================================================================ 演示工程
def build_demo_doc(width=640, height=480, fps=24, bg="#101820", root_pos=(320, 280)):
    """用简单色块元件搭一个演示人形 rig（不依赖 SVG/素材），返回 (doc, rig)"""
    from anbuild import Doc
    from rig import Rig
    doc = Doc(width, height, fps, bg)
    rig = Rig()
    # 根关节放在 root_pos
    first = True
    for name, parent, off, rest, lim in HUMANOID_JOINTS:
        if first:
            rig.joint(name, parent=None, at=root_pos, rest_angle=rest, limits=lim)
            first = False
        else:
            rig.joint(name, parent=parent, at=off, rest_angle=rest, limits=lim)
    for pname, joint, layer, shape_fn in _DEMO_PARTS:
        lib = "sym_" + pname
        doc.symbol_shape(lib, shape_fn)
        doc.layer(layer, color="#5B00C7")
        rig.part(pname, lib, joint=joint, layer=layer, origin=(0, 0))
    return doc, rig


def extract_video_landmarks(video_path, max_frames=None, fps_out=24.0):
    """用 MediaPipe Pose 抽帧提取关键点（可选依赖）。返回归一化 JSON 结构"""
    try:
        import cv2
        import mediapipe as mp
    except Exception as e:
        raise RuntimeError(
            "视频模式需要 opencv-python 与 mediapipe（MediaPipe 暂不支持 Python 3.13，"
            "请用 Python 3.12 venv 安装：pip install mediapipe opencv-python）。"
            f"当前缺少：{type(e).__name__}: {e}") from e
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频：{video_path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    step = max(1, int(round(src_fps / fps_out)))
    frames = []
    idx = 0
    pose = mp.solutions.pose.Pose(static_image_mode=False, model_complexity=1)
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                res = pose.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                if res.pose_landmarks:
                    lms = [[lm.x, lm.y, lm.z] for lm in res.pose_landmarks.landmark]
                    frames.append({"pose_landmarks": lms})
                    if max_frames and len(frames) >= max_frames:
                        break
            idx += 1
    finally:
        pose.close()
        cap.release()
    return {"fps": fps_out, "width": w, "height": h, "frames": frames}


# ================================================================ 主流程
def run(landmarks_path=None, video_path=None, out_fla=None, fps=24.0, smooth=0,
        mirror=False, scale=1.0, max_frames=None, compile_fla=False,
        landmarks_data=None):
    if landmarks_data is None:
        if video_path:
            landmarks_data = extract_video_landmarks(video_path, max_frames=max_frames,
                                                     fps_out=fps)
        elif landmarks_path:
            landmarks_data = json.load(open(landmarks_path, encoding="utf-8"))
        else:
            raise ValueError("需要 landmarks_path 或 video_path")
    fps_in, named = normalize_frames(landmarks_data)
    if not named:
        raise ValueError("没有可用关键点帧")
    poses = retarget_frames(named, spec=HUMANOID, scale=scale, mirror=mirror)
    doc, rig = build_demo_doc(fps=int(fps))
    info = apply_to_rig(rig, poses, fps_in=fps_in, fps_out=fps, smooth=smooth,
                        max_frames=max_frames)
    stats = rig.bake(doc, total_frames=info["frames"], step=1, easing="linear")
    doc.layer("AS3_代码", color="#9933CC")
    doc.as3("AS3_代码", "/* pose_drive demo */\nstop();")
    out_fla = os.path.abspath(out_fla or os.path.join(HERE, "..", "probe",
                                                      "pose_drive", "driven.fla"))
    os.makedirs(os.path.dirname(out_fla), exist_ok=True)
    doc.save(out_fla, total_frames=info["frames"])
    res = {"ok": True, "fla": out_fla, "frames": info["frames"],
           "keys": info["keys"], "bake": stats,
           "source": "video" if video_path else "landmarks"}
    if compile_fla:
        r = doc.publish_and_render(render_dir=os.path.dirname(out_fla), timeout=180)
        res["bridge"] = r
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="视频/关键点姿态驱动 rig → 烘焙 FLA")
    ap.add_argument("--landmarks", default=None, help="关键点 JSON 路径")
    ap.add_argument("--video", default=None, help="参考视频路径（需 mediapipe+opencv）")
    ap.add_argument("-o", "--out", default=None, help="输出 FLA 路径")
    ap.add_argument("--fps", type=float, default=24.0, help="输出动画帧率")
    ap.add_argument("--smooth", type=int, default=0, help="角度平滑窗口（奇数）")
    ap.add_argument("--mirror", action="store_true", help="左右镜像")
    ap.add_argument("--scale", type=float, default=1.0, help="根位移缩放")
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--compile", action="store_true", help="保存后编译渲染验证")
    a = ap.parse_args(argv)
    try:
        res = run(landmarks_path=a.landmarks, video_path=a.video, out_fla=a.out,
                  fps=a.fps, smooth=a.smooth, mirror=a.mirror, scale=a.scale,
                  max_frames=a.max_frames, compile_fla=a.compile)
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"},
                         ensure_ascii=False))
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
