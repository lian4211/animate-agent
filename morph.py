"""
morph.py —— 闭合轮廓重采样 / 对齐 / 插值 / 逐帧烘焙（零第三方依赖）

用于口型形变、眼部开合、布料/头发形状过渡等拓扑一致的轮廓过渡：
  1. 等弧长重采样为 N 点（N=48~128，按周长自适应）；
  2. 统一绕向，并旋转起点使总位移最小；
  3. 逐帧对顶点坐标插值（可套缓动），每帧输出一条闭合轮廓；
  4. bake_morph() 逐帧烘焙成 XFL 形状关键帧。
拓扑差异过大（整体转面等）请改用曝光表切换，不做 morph。
"""
import math

from geom import ease
from svg2xfl import SubPath, PathData

__all__ = ["ContourMorph", "resample_closed", "align_closed", "polygon_area",
           "morph_points", "bake_morph"]


def polygon_area(pts):
    """有向面积（>0 为屏幕坐标系下的顺时针）"""
    s = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def resample_closed(pts, n):
    """闭合折线等弧长重采样为 n 个点（首尾不重复）"""
    if len(pts) < 3:
        raise ValueError("need at least 3 points for a closed contour")
    if len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
        pts = pts[:-1]
    m = len(pts)
    seg_len = []
    total = 0.0
    for i in range(m):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % m]
        d = math.hypot(x1 - x0, y1 - y0)
        seg_len.append(d)
        total += d
    if total < 1e-9:
        return [tuple(pts[0])] * n
    step = total / n
    out = []
    idx = 0
    acc = 0.0
    for k in range(n):
        target = k * step
        while idx < m - 1 and acc + seg_len[idx] < target:
            acc += seg_len[idx]
            idx += 1
        d = seg_len[idx]
        t = 0.0 if d < 1e-12 else (target - acc) / d
        x0, y0 = pts[idx]
        x1, y1 = pts[(idx + 1) % m]
        out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return out


def align_closed(a, b):
    """对齐两条等长闭合轮廓：统一绕向 + 选择使总位移最小的起点偏移"""
    if polygon_area(a) * polygon_area(b) < 0:
        b = list(reversed(b))
    n = len(a)
    best_shift, best_cost = 0, float("inf")
    for s in range(n):
        cost = 0.0
        for i in range(n):
            bx, by = b[(i + s) % n]
            dx = a[i][0] - bx
            dy = a[i][1] - by
            cost += dx * dx + dy * dy
        if cost < best_cost:
            best_cost, best_shift = cost, s
    return [b[(i + best_shift) % n] for i in range(n)]


def _to_points(shape, steps=12):
    """SubPath / PathData / 点列 -> 折线点列"""
    if isinstance(shape, SubPath):
        return shape.flatten(steps)
    if isinstance(shape, PathData):
        if not shape.subpaths:
            raise ValueError("empty PathData")
        # 取面积最大的子路径（外轮廓）
        polys = [sp.flatten(steps) for sp in shape.subpaths]
        return max(polys, key=lambda p: abs(polygon_area(p)))
    return [(float(x), float(y)) for x, y in shape]


def morph_points(a, b, t, n=64, steps=12):
    """两条轮廓在进度 t 处的插值点列（n 个点）"""
    pa = resample_closed(_to_points(a, steps), n)
    pb = resample_closed(_to_points(b, steps), n)
    pb = align_closed(pa, pb)
    return [(pa[i][0] + (pb[i][0] - pa[i][0]) * t,
             pa[i][1] + (pb[i][1] - pa[i][1]) * t) for i in range(n)]


def _points_to_subpath(pts, closed=True):
    sp = SubPath(pts[0], [], closed)
    for p in pts[1:]:
        sp.segs.append(("L", p[0], p[1]))
    return sp


class ContourMorph:
    """两条拓扑一致闭合轮廓之间的连续形变。a/b 可为 SubPath / PathData / 点列。"""

    def __init__(self, a, b, n=None, steps=12):
        pa = resample_closed(_to_points(a, steps), n or self._auto_n(_to_points(a, steps)))
        n = n or len(pa)
        pb = resample_closed(_to_points(b, steps), n)
        pa = resample_closed(pa, n)
        pb = align_closed(pa, pb)
        self.a = pa
        self.b = pb
        self.n = n

    @staticmethod
    def _auto_n(pts):
        # 按周长自适应：N = clamp(round(周长/6), 48, 128)
        per = 0.0
        m = len(pts)
        for i in range(m):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % m]
            per += math.hypot(x1 - x0, y1 - y0)
        return max(48, min(128, int(round(per / 6.0))))

    def points_at(self, t):
        return [(self.a[i][0] + (self.b[i][0] - self.a[i][0]) * t,
                 self.a[i][1] + (self.b[i][1] - self.a[i][1]) * t) for i in range(self.n)]

    def at(self, t):
        """进度 t∈[0,1] 处的闭合 SubPath"""
        return _points_to_subpath(self.points_at(t))


def bake_morph(doc, layer, a, b, start_frame, end_frame, color,
               easing="smooth", alpha=None, n=None, steps=12):
    """把轮廓过渡逐帧烘焙到 doc 的 layer 上（每帧一个多边形形状关键帧）。
    a/b 可为 SubPath / PathData / 点列；color 为填充色。返回帧数。"""
    m = ContourMorph(a, b, n=n, steps=steps)
    if layer not in doc.layer_frames:
        doc.layer(layer)
    frames = 0
    span = max(1, end_frame - start_frame)
    for f in range(start_frame, end_frame + 1):
        t = ease(easing, (f - start_frame) / float(span))
        pts = m.points_at(max(0.0, min(1.0, t)) if not callable(easing) else t)
        doc.shape_at(layer, lambda d, _p=pts: d.poly(_p, color, alpha), frame=f)
        frames += 1
    return frames
