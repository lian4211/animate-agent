# -*- coding: utf-8 -*-
"""
metrics.py —— 语义验证指标：轮廓 IoU / 关键点误差 / 关节角速度与抖动

定位：`visreg` 只能回答"画面有没有变"，本模块回答"姿势像不像、动作顺不顺"。
核心函数只依赖标准库（可传入纯 Python 列表/字典）；PNG 读写用 Pillow 懒加载，
未安装 Pillow 时其余指标仍可用。

命令行：
  python metrics.py iou  <frame_a.png> <frame_b.png>     # 两帧 alpha 轮廓 IoU
  python metrics.py kp   <pred.json> <ref.json>          # 关键点误差（{name: [x,y]}）
  python metrics.py rig  <rig_dump.json>                 # 关节角度序列统计（抖动/角速度）
  python metrics.py flicker <png_dir> [pattern]          # 逐帧差分找孤立单帧闪烁
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

__all__ = [
    "mask_from_alpha", "mask_stats", "boundary", "bbox_of_mask", "chamfer",
    "iou_png", "keypoint_errors", "angle_series_stats", "rig_angles",
    "rig_angular_stats", "flicker_scan", "flicker_scan_dir",
]


# ================================================================ 轮廓 / 掩码
def mask_from_alpha(alpha, threshold=8):
    """把 alpha 序列（0..255 或 0..1 浮点）二值化为 0/1 列表"""
    out = []
    for v in alpha:
        if isinstance(v, float) and v <= 1.0:
            out.append(1 if v * 255.0 > threshold else 0)
        else:
            out.append(1 if v > threshold else 0)
    return out


def mask_stats(a, b):
    """二值掩码集合指标：a、b 为等长 0/1 序列。返回 IoU / Dice / 面积等。"""
    if len(a) != len(b):
        raise ValueError(f"mask size mismatch: {len(a)} vs {len(b)}")
    inter = area_a = area_b = 0
    for x, y in zip(a, b):
        if x:
            area_a += 1
            if y:
                inter += 1
        if y:
            area_b += 1
    union = area_a + area_b - inter
    iou = (inter / union) if union else 1.0
    dice = (2.0 * inter / (area_a + area_b)) if (area_a + area_b) else 1.0
    return {"iou": round(iou, 6), "dice": round(dice, 6),
            "intersection": inter, "union": union,
            "area_a": area_a, "area_b": area_b}


def bbox_of_mask(mask, w, h):
    """返回掩码包围盒 (x0, y0, x1, y1)（右/下开区间），空掩码返回 None"""
    x0, y0, x1, y1 = w, h, -1, -1
    for i, v in enumerate(mask):
        if not v:
            continue
        x, y = i % w, i // w
        if x < x0:
            x0 = x
        if x > x1:
            x1 = x
        if y < y0:
            y0 = y
        if y > y1:
            y1 = y
    if x1 < 0:
        return None
    return (x0, y0, x1 + 1, y1 + 1)


def boundary(mask, w, h):
    """掩码边界像素列表（4 邻域至少一个在掩码外，图像边缘外视为外）"""
    pts = []
    for i, v in enumerate(mask):
        if not v:
            continue
        x, y = i % w, i // w
        if (x == 0 or x == w - 1 or y == 0 or y == h - 1
                or not mask[i - 1] or not mask[i + 1]
                or not mask[i - w] or not mask[i + w]):
            pts.append((x, y))
    return pts


def _thin(points, max_points):
    n = len(points)
    if n <= max_points:
        return points
    step = n / float(max_points)
    return [points[int(i * step)] for i in range(max_points)]


def _nearest_mean(src, dst):
    if not src or not dst:
        return 0.0
    total = 0.0
    for x, y in src:
        best = 1e18
        for u, v in dst:
            d = (x - u) * (x - u) + (y - v) * (y - v)
            if d < best:
                best = d
        total += math.sqrt(best)
    return total / len(src)


def chamfer(pts_a, pts_b, max_points=400):
    """双向平均最近距离（像素）：衡量两条轮廓形状差异，0 表示完全重合。
    点集过大时等间隔抽样到 max_points 控制 O(n·m) 开销。"""
    a = _thin(list(pts_a), max_points)
    b = _thin(list(pts_b), max_points)
    ab = _nearest_mean(a, b)
    ba = _nearest_mean(b, a)
    return {"mean": round((ab + ba) / 2.0, 4),
            "a_to_b": round(ab, 4), "b_to_a": round(ba, 4),
            "points_a": len(a), "points_b": len(b)}


# ================================================================ PNG 级指标
def iou_png(png_a, png_b, threshold=8):
    """两帧 PNG 的 alpha 轮廓 IoU（懒加载 Pillow）。返回 mask_stats 风格 dict，
    额外含 size 一致性与 bbox。用于渲染帧 vs 参考帧的剪影重合度评估。"""
    from PIL import Image, ImageChops
    ia = Image.open(png_a).convert("RGBA")
    ib = Image.open(png_b).convert("RGBA")
    if ia.size != ib.size:
        return {"ok": False, "error": f"size mismatch: {ia.size} vs {ib.size}"}
    a = ia.getchannel("A").point(lambda v: 255 if v > threshold else 0)
    b = ib.getchannel("A").point(lambda v: 255 if v > threshold else 0)
    inter_img = ImageChops.darker(a, b)
    union_img = ImageChops.lighter(a, b)
    inter = inter_img.histogram()[255]
    union = union_img.histogram()[255]
    area_a = a.histogram()[255]
    area_b = b.histogram()[255]
    iou = (inter / union) if union else 1.0
    dice = (2.0 * inter / (area_a + area_b)) if (area_a + area_b) else 1.0
    return {"ok": True, "iou": round(iou, 6), "dice": round(dice, 6),
            "intersection": inter, "union": union,
            "area_a": area_a, "area_b": area_b,
            "size": list(ia.size)}


# ================================================================ 关键点
def _as_points(obj):
    """{name: [x, y]} 或 [(x, y), ...] -> {name: (x, y)}"""
    if isinstance(obj, dict):
        return {k: (float(v[0]), float(v[1])) for k, v in obj.items()}
    return {str(i): (float(p[0]), float(p[1])) for i, p in enumerate(obj)}


def keypoint_errors(pred, ref):
    """关键点平均像素误差。pred/ref 为 {name: [x,y]} 或点列表，按共同键计算。
    返回 mean/median/max/rmse 与逐点误差（px）。"""
    p = _as_points(pred)
    r = _as_points(ref)
    common = [k for k in r if k in p]
    if not common:
        raise ValueError("no common keypoints")
    per = {}
    errs = []
    for k in common:
        dx = p[k][0] - r[k][0]
        dy = p[k][1] - r[k][1]
        e = math.hypot(dx, dy)
        per[k] = round(e, 4)
        errs.append(e)
    s = sorted(errs)
    n = len(s)
    median = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0
    return {"n": n, "mean": round(sum(errs) / n, 4), "median": round(median, 4),
            "max": round(max(errs), 4),
            "rmse": round(math.sqrt(sum(e * e for e in errs) / n), 4),
            "per_point": per}


# ================================================================ 关节角统计
def _wrap180(a):
    while a > 180.0:
        a -= 360.0
    while a < -180.0:
        a += 360.0
    return a


def angle_series_stats(series):
    """单关节逐帧角度序列（度）的平滑度指标：
    mean/max 绝对角速度（度/帧）、平均绝对角加速度（抖动，越小越平滑）、
    运动范围（度）。"""
    vals = [float(v) for v in series]
    if len(vals) < 2:
        return {"frames": len(vals), "mean_speed": 0.0, "max_speed": 0.0,
                "jitter": 0.0, "range": 0.0}
    vel = [_wrap180(vals[i + 1] - vals[i]) for i in range(len(vals) - 1)]
    acc = [vel[i + 1] - vel[i] for i in range(len(vel) - 1)]
    abs_v = [abs(v) for v in vel]
    return {
        "frames": len(vals),
        "mean_speed": round(sum(abs_v) / len(abs_v), 4),
        "max_speed": round(max(abs_v), 4),
        "jitter": round(sum(abs(a) for a in acc) / len(acc), 4) if acc else 0.0,
        "range": round(max(vals) - min(vals), 4),
    }


def rig_angles(rig, frames):
    """从 Rig 逐帧世界矩阵提取各关节的屏幕旋转角（度，atan2(b, a)）。
    返回 {joint: [deg per frame]}。"""
    out = {n: [] for n in rig.joints}
    for f in frames:
        mats = rig.matrices_at(f)
        for n, m in mats.items():
            out[n].append(math.degrees(math.atan2(m.b, m.a)))
    return out


def rig_angular_stats(rig, frames=None, joints=None):
    """整副骨架的角速度/抖动统计：返回 {joint: stats} 与 overall 汇总"""
    frames = list(frames) if frames is not None else list(range(1, (rig._sorted_keys()[-1]) + 1))
    ang = rig_angles(rig, frames)
    names = list(joints) if joints else list(ang)
    per = {}
    for n in names:
        if n in ang:
            per[n] = angle_series_stats(ang[n])
    if per:
        overall = {
            "frames": len(frames),
            "mean_speed": round(sum(v["mean_speed"] for v in per.values()) / len(per), 4),
            "max_speed": round(max(v["max_speed"] for v in per.values()), 4),
            "jitter": round(sum(v["jitter"] for v in per.values()) / len(per), 4),
        }
    else:
        overall = {"frames": len(frames), "mean_speed": 0.0, "max_speed": 0.0, "jitter": 0.0}
    return {"joints": per, "overall": overall}


# ================================================================ 闪烁检测（逐帧差分）
def _frame_diff(a, b, size=(240, 135)):
    """两帧（PIL Image 或路径）缩小后的平均绝对差（0..255）"""
    from PIL import Image, ImageChops
    ia = a if hasattr(a, "getdata") else Image.open(a)
    ib = b if hasattr(b, "getdata") else Image.open(b)
    ia = ia.convert("RGB").resize(size)
    ib = ib.convert("RGB").resize(size)
    d = ImageChops.difference(ia, ib)
    px = list(d.get_flattened_data()) if hasattr(d, "get_flattened_data") else list(d.getdata())
    return sum(sum(p) for p in px) / float(len(px) * 3)


def flicker_scan(frames, size=(240, 135), k=3.0, min_diff=0.05):
    """扫描帧序列里的「孤立单帧闪烁」并给出逐帧差分曲线。

    frames：按顺序排列的帧（PIL.Image 或文件路径，帧号 = 下标 + 1）。
    判据：帧 f 的进入差分 D[f]=diff(f-1,f) 与离开差分 D[f+1]=diff(f,f+1) 都大于邻域中位数
    的 k 倍，且大于 min_diff，同时跨过该帧的差分 skip=diff(f-1,f+1) 远小于前两者之和
    （说明画面「跳出去又跳回来」，是闪烁而不是持续运动）。

    返回 {"frames": n, "diffs": [D[2..n]], "spikes": [{"frame","in","out","skip","ratio"}]}
    """
    n = len(frames)
    if n < 4:
        return {"frames": n, "diffs": [], "spikes": []}
    D = [0.0] * (n + 1)                       # D[f] = diff(f-1, f)，f 从 2 起
    for f in range(2, n + 1):
        D[f] = _frame_diff(frames[f - 2], frames[f - 1], size)
    spikes = []
    for f in range(3, n):
        nb = [D[j] for j in range(max(2, f - 3), min(n + 1, f + 5)) if j not in (f, f + 1)]
        nb.sort()
        base = nb[len(nb) // 2] if nb else 0.0
        d_in, d_out = D[f], D[f + 1]
        skip = _frame_diff(frames[f - 2], frames[f], size)
        if d_in > k * (base + 1e-9) and d_out > k * (base + 1e-9) \
                and d_in > min_diff and d_out > min_diff and skip < 0.5 * (d_in + d_out):
            spikes.append({"frame": f, "in": round(d_in, 4), "out": round(d_out, 4),
                           "skip": round(skip, 4),
                           "ratio": round((d_in + d_out) / (skip + 1e-6), 2)})
    return {"frames": n, "diffs": [round(D[f], 4) for f in range(2, n + 1)],
            "spikes": spikes}


def flicker_scan_dir(png_dir, pattern="render_out%04d.png", start=1, end=None, **kw):
    """对目录里按 pattern 编号的帧序列做 flicker_scan"""
    frames = []
    i = start
    while end is None or i <= end:
        fp = os.path.join(png_dir, pattern % i)
        if not os.path.exists(fp):
            break
        frames.append(fp)
        i += 1
    return flicker_scan(frames, **kw)


# ================================================================ CLI
def _main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    cmd = argv[1]
    if cmd == "iou" and len(argv) >= 4:
        out = iou_png(argv[2], argv[3])
    elif cmd == "kp" and len(argv) >= 4:
        pred = json.load(open(argv[2], encoding="utf-8"))
        ref = json.load(open(argv[3], encoding="utf-8"))
        out = keypoint_errors(pred, ref)
    elif cmd == "rig" and len(argv) >= 3:
        data = json.load(open(argv[2], encoding="utf-8"))
        if isinstance(data, dict) and "series" in data:
            out = {k: angle_series_stats(v) for k, v in data["series"].items()}
        elif isinstance(data, dict):
            out = {k: angle_series_stats(v) for k, v in data.items()
                   if isinstance(v, list)}
        else:
            out = {"error": "expect {joint: [angles...]}"}
    elif cmd == "flicker" and len(argv) >= 3:
        pat = argv[3] if len(argv) >= 4 else "render_out%04d.png"
        out = flicker_scan_dir(argv[2], pat)
        out = {"frames": out["frames"], "spikes": out["spikes"]}
    else:
        out = {"error": "usage: metrics.py iou a.png b.png | kp pred.json ref.json | "
                        "rig angles.json | flicker <png_dir> [pattern]"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
