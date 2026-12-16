# -*- coding: utf-8 -*-
"""charart.py —— 二次元卡通角色矢量绘制库（纯手写 SVG，零依赖）

针对「模型直接拼几何图元画角色容易呆板、比例失衡、四肢被头发吞没」的问题，
在 svg_doc 之上提供一层面向卡通/二次元角色的绘制原语与自检工具：

  · 曲线：catmull() 平滑样条、blob() 闭合有机形、ribbon() 变宽丝带（发束/睫毛/尾巴）
  · 五官：eye() 多层虹膜大眼（开/笑/挤眼、眼神光、外挑睫毛）、mouth()、blush()
  · 装饰：scallop() 荷叶边/蕾丝扇贝、bow() 蝴蝶结、frill_band()
  · 色彩：mix()/shade()/tint()，配合「纯色打底 + 分层高光/阴影」的赛璐璐上色
  · 结构：Art 画板按 part（元件）/ group（语义分组）记录每个图元的包围盒
  · 自检：Art.metrics()/Art.check() 输出比例、遮挡、平衡、用色数量等指标与告警

坐标：局部画布像素，y 向下；所有输出可直接由 svg_doc.load_svg 导入为 XFL 原生矢量。
"""
import math
import re

# ---------------------------------------------------------------- 颜色
def _clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def hex_to_rgb(c):
    c = c.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02X%02X%02X" % tuple(int(round(_clamp(v, 0, 255))) for v in rgb)


def mix(c1, c2, t):
    """按比例 t 混合两色（t=0 -> c1，t=1 -> c2）"""
    a, b = hex_to_rgb(c1), hex_to_rgb(c2)
    return rgb_to_hex([a[i] + (b[i] - a[i]) * t for i in range(3)])


def shade(c, k=0.22):
    """压暗：向深蓝黑混合，避免发灰"""
    return mix(c, "#141A3C", k)


def tint(c, k=0.25):
    """提亮：向白色混合"""
    return mix(c, "#FFFFFF", k)


# ---------------------------------------------------------------- 数值格式
def _f(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def _pt(p):
    return "%s %s" % (_f(p[0]), _f(p[1]))


# ---------------------------------------------------------------- 曲线
def catmull(points, closed=True, tension=1.0, step=1):
    """Catmull-Rom 样条 -> 三次贝塞尔路径 d。

    points: [(x, y), ...]；tension=1 为标准 Catmull-Rom，0.5 更平缓，0 为折线。
    step: 每隔 step 个点取一个控制点（可用于粗调）。
    """
    pts = [(float(x), float(y)) for x, y in points]
    if step > 1:
        pts = pts[::step]
    n = len(pts)
    if n < 2:
        return ""
    if n == 2:
        return "M %s L %s" % (_pt(pts[0]), _pt(pts[1]))
    k = tension / 6.0
    out = ["M %s" % _pt(pts[0])]
    if closed:
        for i in range(n):
            p0 = pts[(i - 1) % n]
            p1 = pts[i]
            p2 = pts[(i + 1) % n]
            p3 = pts[(i + 2) % n]
            c1 = (p1[0] + (p2[0] - p0[0]) * k, p1[1] + (p2[1] - p0[1]) * k)
            c2 = (p2[0] - (p3[0] - p1[0]) * k, p2[1] - (p3[1] - p1[1]) * k)
            out.append("C %s %s %s" % (_pt(c1), _pt(c2), _pt(p2)))
        out.append("Z")
    else:
        for i in range(n - 1):
            p0 = pts[i - 1] if i > 0 else pts[i]
            p1 = pts[i]
            p2 = pts[i + 1]
            p3 = pts[i + 2] if i + 2 < n else pts[i + 1]
            c1 = (p1[0] + (p2[0] - p0[0]) * k, p1[1] + (p2[1] - p0[1]) * k)
            c2 = (p2[0] - (p3[0] - p1[0]) * k, p2[1] - (p3[1] - p1[1]) * k)
            out.append("C %s %s %s" % (_pt(c1), _pt(c2), _pt(p2)))
    return " ".join(out)


def blob(points, tension=1.0, step=1):
    """闭合有机形（头发团块、裙摆、鲸尾等）"""
    return catmull(points, closed=True, tension=tension, step=step)


def curve(points, tension=1.0, step=1):
    """开放平滑曲线（发丝线、高光带、眉毛等描边路径）"""
    return catmull(points, closed=False, tension=tension, step=step)


def _resample_widths(widths, n):
    if isinstance(widths, (int, float)):
        return [float(widths)] * n
    w = list(widths)
    if len(w) == n:
        return [float(x) for x in w]
    if len(w) == 2:
        return [w[0] + (w[1] - w[0]) * i / (n - 1) for i in range(n)]
    # 线性重采样
    out = []
    for i in range(n):
        t = i * (len(w) - 1) / (n - 1)
        a = int(math.floor(t))
        b = min(a + 1, len(w) - 1)
        out.append(w[a] + (w[b] - w[a]) * (t - a))
    return out


def ribbon_path(points, widths, tension=1.0, cap="point"):
    """变宽丝带：沿中心线按宽度序列生成闭合路径（发束、睫毛、尾巴、飘带）。

    points: 中心线点列；widths: 单值 / (起, 止) / 与点等长的宽度列表（全宽）。
    cap: 'point'（两端收尖，适合发梢）| 'flat' | 'round'。
    """
    pts = [(float(x), float(y)) for x, y in points]
    n = len(pts)
    ws = _resample_widths(widths, n)
    if cap == "point":
        ws[0] = 0.0
        ws[-1] = 0.0
    left, right = [], []
    for i in range(n):
        if i == 0:
            tx, ty = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            tx, ty = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            tx, ty = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        hw = ws[i] / 2.0
        left.append((pts[i][0] + nx * hw, pts[i][1] + ny * hw))
        right.append((pts[i][0] - nx * hw, pts[i][1] - ny * hw))
    if cap == "round" and ws[0] > 0:
        left.insert(0, (pts[0][0] - (left[1][0] - pts[0][0]), pts[0][1] - (left[1][1] - pts[0][1])))
        right.insert(0, (pts[0][0] - (right[1][0] - pts[0][0]), pts[0][1] - (right[1][1] - pts[0][1])))
    if cap == "round" and ws[-1] > 0:
        left.append((pts[-1][0] - (left[-2][0] - pts[-1][0]), pts[-1][1] - (left[-2][1] - pts[-1][1])))
        right.append((pts[-1][0] - (right[-2][0] - pts[-1][0]), pts[-1][1] - (right[-2][1] - pts[-1][1])))
    d = catmull(left, closed=False, tension=tension)
    d += " L %s " % _pt(right[-1])
    # 反向右侧曲线
    rev = catmull(list(reversed(right)), closed=False, tension=tension)
    rev = rev.replace("M", "L", 1)
    d += rev + " Z"
    return d


def ell_path(cx, cy, rx, ry, rot=0.0):
    """旋转椭圆路径（四次三次贝塞尔近似）"""
    k = 0.5522847498
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)

    def tr(x, y):
        return (cx + x * ca - y * sa, cy + x * sa + y * ca)

    seq = [tr(rx, 0), tr(rx, k * ry), tr(k * rx, ry), tr(0, ry), tr(-k * rx, ry), tr(-rx, k * ry),
           tr(-rx, 0), tr(-rx, -k * ry), tr(-k * rx, -ry), tr(0, -ry), tr(k * rx, -ry), tr(rx, -k * ry),
           tr(rx, 0)]
    return ("M %s C %s %s %s C %s %s %s C %s %s %s C %s %s %s Z" % tuple(_pt(p) for p in seq))


def star_path(cx, cy, r, inner=0.38, points=4, rot=-90):
    pts = []
    for i in range(points * 2):
        a = math.radians(rot + i * 180.0 / points)
        rr = r if i % 2 == 0 else r * inner
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return "M " + " L ".join(_pt(p) for p in pts) + " Z"


def rot_pts(points, cx, cy, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for x, y in points:
        dx, dy = x - cx, y - cy
        out.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
    return out


def _bbox_of_d(d):
    nums = re.findall(r"-?\d*\.?\d+", d)
    xs = [float(nums[i]) for i in range(0, len(nums) - 1, 2)]
    ys = [float(nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _union(b1, b2):
    if b1 is None:
        return b2
    if b2 is None:
        return b1
    x0 = min(b1[0], b2[0])
    y0 = min(b1[1], b2[1])
    x1 = max(b1[0] + b1[2], b2[0] + b2[2])
    y1 = max(b1[1] + b1[3], b2[1] + b2[3])
    return (x0, y0, x1 - x0, y1 - y0)


# ---------------------------------------------------------------- 画板
class Art:
    """角色画板：管理 part / group、生成 SVG、统计包围盒并做审美自检。"""

    def __init__(self, w=360, h=470, mirror_axis=None):
        self.w, self.h = w, h
        self.axis = mirror_axis if mirror_axis is not None else w / 2.0
        self.parts = []          # [(name, [elem_index...])]
        self.cur_part = None
        self.cur_group = "misc"
        self.elems = []          # [dict(xml, group, part, bbox, fill, kind)]
        self.eye_widths = {}     # group -> 眼白宽度（用于比例自检，不含外挑睫毛）
        self._gstack = []

    # ---------------- 结构
    def part(self, name):
        self.parts.append((name, []))
        self.cur_part = name
        return self

    def group(self, name):
        """with art.group('hair_back'): ..."""
        art = self

        class _Ctx:
            def __enter__(self):
                art._gstack.append(art.cur_group)
                art.cur_group = name
                return art

            def __exit__(self, *a):
                art.cur_group = art._gstack.pop()
                return False

        return _Ctx()

    def X(self, x, flip=False):
        return (2 * self.axis - x) if flip else x

    def pts(self, points, flip=False):
        return [(self.X(x, flip), y) for x, y in points]

    def _add(self, xml, bbox, fill=None, kind="path"):
        idx = len(self.elems)
        self.elems.append(dict(xml=xml, group=self.cur_group, part=self.cur_part,
                               bbox=bbox, fill=fill, kind=kind))
        if self.parts:
            self.parts[-1][1].append(idx)
        return xml

    # ---------------- 基础图元
    def path(self, d, fill="none", stroke=None, sw=2.5, op=None, cap="round", join="round", kind="path"):
        a = ['d="%s"' % d, 'fill="%s"' % fill]
        if stroke:
            a.append('stroke="%s" stroke-width="%s" stroke-linecap="%s" stroke-linejoin="%s"'
                     % (stroke, _f(sw), cap, join))
        if op is not None:
            a.append('opacity="%s"' % _f(op))
        return self._add("<path %s/>" % " ".join(a), _bbox_of_d(d), fill if fill != "none" else None, kind)

    def circle(self, cx, cy, r, fill, stroke=None, sw=2.0, op=None):
        a = ['cx="%s" cy="%s" r="%s"' % (_f(cx), _f(cy), _f(r)), 'fill="%s"' % fill]
        if stroke:
            a.append('stroke="%s" stroke-width="%s"' % (stroke, _f(sw)))
        if op is not None:
            a.append('opacity="%s"' % _f(op))
        return self._add("<circle %s/>" % " ".join(a), (cx - r, cy - r, 2 * r, 2 * r),
                         fill if fill != "none" else None, "circle")

    def ellipse(self, cx, cy, rx, ry, fill, stroke=None, sw=2.5, rot=0.0, op=None):
        d = ell_path(cx, cy, rx, ry, rot)
        return self.path(d, fill, stroke, sw, op, kind="ellipse")

    def line(self, x1, y1, x2, y2, color, w, cap="round", op=None):
        d = "M %s %s L %s %s" % (_f(x1), _f(y1), _f(x2), _f(y2))
        return self.path(d, "none", color, w, op, cap=cap)

    def rect(self, x, y, w, h, fill, rx=0, stroke=None, sw=2.0, op=None):
        if rx > 0:
            d = ("M %s %s H %s A %s %s 0 0 1 %s %s V %s A %s %s 0 0 1 %s %s H %s "
                 "A %s %s 0 0 1 %s %s V %s A %s %s 0 0 1 %s %s Z") % (
                _f(x + rx), _f(y), _f(x + w - rx), _f(rx), _f(rx), _f(x + w), _f(y + rx),
                _f(y + h - rx), _f(rx), _f(rx), _f(x + w - rx), _f(y + h), _f(x + rx),
                _f(rx), _f(rx), _f(x), _f(y + h - rx), _f(y + rx), _f(rx), _f(rx), _f(x + rx), _f(y))
        else:
            d = "M %s %s H %s V %s H %s Z" % (_f(x), _f(y), _f(x + w), _f(y + h), _f(x))
        return self.path(d, fill, stroke, sw, op, kind="rect")

    def poly(self, points, fill, stroke=None, sw=2.0, op=None):
        d = "M " + " L ".join(_pt(p) for p in points) + " Z"
        return self.path(d, fill, stroke, sw, op, kind="poly")

    # ---------------- 角色原语
    def blob(self, points, fill, stroke=None, sw=2.8, tension=1.0, op=None):
        return self.path(blob(points, tension), fill, stroke, sw, op, kind="blob")

    def curve(self, points, color, w=2.4, op=None, tension=1.0):
        return self.path(curve(points, tension), "none", color, w, op, kind="curve")

    def ribbon(self, points, widths, fill, stroke=None, sw=2.4, tension=1.0, cap="point", op=None):
        d = ribbon_path(points, widths, tension=tension, cap=cap)
        return self.path(d, fill, stroke, sw, op, kind="ribbon")

    def star(self, cx, cy, r, fill, inner=0.38, points=4, rot=-90, stroke=None, sw=2.0):
        return self.path(star_path(cx, cy, r, inner, points, rot), fill, stroke, sw, kind="star")

    def scallop(self, cx, cy, rx, ry, a0, a1, n, r, fill, stroke=None, sw=1.8,
                band=None, fill2=None, stroke2=None, sw2=2.0, flip=False):
        """扇贝荷叶边：沿椭圆弧排布 n 个圆，可选在其内侧生成一条弧带（band=(rx_in, ry_in)）。"""
        for i in range(n):
            th = math.radians(a0 + (a1 - a0) * i / (n - 1))
            x, y = cx + rx * math.cos(th), cy + ry * math.sin(th)
            if flip:
                x = 2 * self.axis - x
            self.circle(x, y, r, fill, stroke, sw)
        if band:
            rx_i, ry_i = band
            steps = max(12, n * 2)
            outer, inner = [], []
            for i in range(steps + 1):
                th = math.radians(a0 + (a1 - a0) * i / steps)
                ox, oy = cx + (rx - 2) * math.cos(th), cy + (ry - 2) * math.sin(th)
                ix, iy = cx + rx_i * math.cos(th), cy + ry_i * math.sin(th)
                if flip:
                    ox, ix = 2 * self.axis - ox, 2 * self.axis - ix
                outer.append((ox, oy))
                inner.append((ix, iy))
            pts = outer + list(reversed(inner))
            d = "M " + " L ".join(_pt(p) for p in pts) + " Z"
            self.path(d, fill2 or fill, stroke2 if stroke2 is not None else stroke, sw2, kind="band")

    def bow(self, cx, cy, s, rot, fill, dark=None, stroke=None, sw=2.4, tails=True, tail_len=1.6):
        """蝴蝶结：两片环 + 结 + 两条飘带。s 为整体尺寸（约等于结宽的一半）。"""
        dark = dark or shade(fill, 0.25)
        loop_l = [(-0.25, 0.0), (-0.9, -0.75), (-1.7, -0.55), (-1.75, 0.15), (-1.05, 0.6), (-0.35, 0.25)]
        loop_r = [(-x, y) for x, y in loop_l]

        def place(pl):
            pts = rot_pts([(cx + x * s, cy + y * s) for x, y in pl], cx, cy, rot)
            return pts

        if tails:
            for sign, tip in ((-1, (-0.9, tail_len)), (1, (0.9, tail_len))):
                pts = place([(-0.15 * (-sign), 0.25), (tip[0] * 0.55, tail_len * 0.55),
                             (tip[0], tip[1]), (tip[0] * 0.55 + 0.3 * sign, tail_len * 0.8),
                             (0.1 * (-sign), 0.3)])
                self.blob(pts, fill, stroke, sw)
        self.blob(place(loop_l), fill, stroke, sw)
        self.blob(place(loop_r), fill, stroke, sw)
        # 环内高光
        hl = place([(-0.55, -0.35), (-1.1, -0.42), (-1.45, -0.15)])
        self.curve(hl, tint(fill, 0.45), max(1.6, s * 0.12), 0.9)
        hl2 = place([(0.55, -0.35), (1.1, -0.42), (1.45, -0.15)])
        self.curve(hl2, tint(fill, 0.45), max(1.6, s * 0.12), 0.9)
        self.ellipse(cx, cy, s * 0.3, s * 0.32, dark, stroke, sw, rot)

    def eye(self, cx, cy, w, h, side=-1, look=(0.0, 0.0), mode="open", star=False,
            iris_dark="#1B3BB8", iris_mid="#2F63E8", iris_light="#58C8FF", pupil="#0E1C52",
            lash="#16205C", white="#FFFFFF", wing=True):
        """二次元大眼。w,h 为眼白宽高；side=-1 左眼（外眼角在左），+1 右眼。"""
        self.eye_widths[self.cur_group] = w
        lx, ly = look[0] * w, look[1] * h
        if mode == "open":
            self.ellipse(cx, cy, w * 0.5, h * 0.5, white)
            self.ellipse(cx + lx, cy + ly + h * 0.02, w * 0.42, h * 0.44, iris_dark)
            self.ellipse(cx + lx, cy + ly + h * 0.18, w * 0.32, h * 0.25, iris_mid)
            self.ellipse(cx + lx, cy + ly + h * 0.28, w * 0.26, h * 0.17, iris_light)
            self.ellipse(cx + lx, cy + ly + h * 0.02, w * 0.165, h * 0.2, pupil)
            if star:
                self.star(cx + lx - w * 0.15, cy + ly - h * 0.18, w * 0.19, white, inner=0.42)
                self.circle(cx + lx + w * 0.17, cy + ly + h * 0.2, w * 0.075, white)
            else:
                self.circle(cx + lx - w * 0.15, cy + ly - h * 0.18, w * 0.155, white)
                self.circle(cx + lx + w * 0.17, cy + ly + h * 0.2, w * 0.075, white)
                self.circle(cx + lx + w * 0.2, cy + ly - h * 0.14, w * 0.048, white, op=0.9)
            # 上睫毛：粗弧 + 外挑
            pts = [(cx - w * 0.58, cy - h * 0.03), (cx - w * 0.5, cy - h * 0.42),
                   (cx, cy - h * 0.58), (cx + w * 0.5, cy - h * 0.42), (cx + w * 0.58, cy - h * 0.03)]
            self.ribbon(pts, [h * 0.05, h * 0.14, h * 0.17, h * 0.14, h * 0.05], lash, cap="point")
            if wing:
                wx = side
                self.ribbon([(cx + wx * w * 0.5, cy - h * 0.16), (cx + wx * w * 0.72, cy - h * 0.3),
                             (cx + wx * w * 0.86, cy - h * 0.36)], [h * 0.13, h * 0.07, 0.0], lash)
                self.ribbon([(cx + wx * w * 0.52, cy - h * 0.04), (cx + wx * w * 0.72, cy - h * 0.08)],
                            [h * 0.09, 0.0], lash)
            # 下眼线
            self.curve([(cx - w * 0.34, cy + h * 0.4), (cx, cy + h * 0.5), (cx + w * 0.34, cy + h * 0.4)],
                       lash, max(1.6, h * 0.055), 0.9)
        elif mode == "happy":
            pts = [(cx - w * 0.52, cy + h * 0.16), (cx - w * 0.3, cy - h * 0.3),
                   (cx + w * 0.3, cy - h * 0.3), (cx + w * 0.52, cy + h * 0.16)]
            self.ribbon(pts, [h * 0.06, h * 0.16, h * 0.16, h * 0.06], lash)
            wx = side
            self.ribbon([(cx + wx * w * 0.5, cy + h * 0.12), (cx + wx * w * 0.76, cy + h * 0.02)],
                        [h * 0.12, 0.0], lash)
        elif mode == "angle":
            wx = side
            pts = [(cx + wx * w * 0.42, cy - h * 0.32), (cx - wx * w * 0.34, cy),
                   (cx + wx * w * 0.42, cy + h * 0.32)]
            self.path("M %s L %s L %s" % (_pt(pts[0]), _pt(pts[1]), _pt(pts[2])), "none", lash,
                      max(3.0, h * 0.13), kind="eye")

    def brow(self, cx, cy, w, color="#22307A", tilt=0.0, lift=0.0, sw=3.0):
        """tilt>0 内侧下压（生气）；lift 整体上抬。"""
        y = cy - lift
        pts = [(cx - w * 0.5, y + tilt * 0.6), (cx - w * 0.2, y - 4 - tilt * 0.2),
               (cx + w * 0.2, y - 4 - tilt * 0.2), (cx + w * 0.5, y + tilt * 0.6)]
        self.ribbon(pts, [sw * 0.5, sw, sw, sw * 0.5], color, cap="point")

    def blush(self, cx, cy, rx, ry, color="#FFA6B8", alpha=0.65):
        self.ellipse(cx, cy, rx, ry, color, op=alpha)

    def mouth(self, kind, cx, cy, w, h, color="#D4506E", tongue="#FF93AC", stroke="#1A2360", sw=2.2):
        if kind == "smile":
            pts = [(cx - w * 0.5, cy - h * 0.25), (cx - w * 0.2, cy + h * 0.32), (cx + w * 0.2, cy + h * 0.32),
                   (cx + w * 0.5, cy - h * 0.25)]
            self.blob(pts, color, stroke, sw)
            self.ellipse(cx, cy + h * 0.12, w * 0.24, h * 0.16, tongue)
        elif kind == "laugh":
            pts = [(cx - w * 0.5, cy - h * 0.3), (cx - w * 0.42, cy + h * 0.28), (cx, cy + h * 0.48),
                   (cx + w * 0.42, cy + h * 0.28), (cx + w * 0.5, cy - h * 0.3), (cx, cy - h * 0.18)]
            self.blob(pts, color, stroke, sw)
            self.ellipse(cx, cy + h * 0.28, w * 0.3, h * 0.15, tongue)
            self.curve([(cx - w * 0.34, cy - h * 0.12), (cx - w * 0.16, cy - h * 0.2), (cx, cy - h * 0.14)],
                       "#FFFFFF", 2.2, 0.8)
        elif kind == "open":
            pts = [(cx - w * 0.5, cy - h * 0.4), (cx, cy - h * 0.5), (cx + w * 0.5, cy - h * 0.4),
                   (cx + w * 0.44, cy + h * 0.22), (cx, cy + h * 0.5), (cx - w * 0.44, cy + h * 0.22)]
            self.blob(pts, color, stroke, sw)
            self.ellipse(cx, cy + h * 0.26, w * 0.3, h * 0.16, tongue)
            self.curve([(cx - w * 0.36, cy - h * 0.28), (cx - w * 0.18, cy - h * 0.38), (cx, cy - h * 0.34)],
                       "#FFFFFF", 2.4, 0.85)
        elif kind == "o":
            self.ellipse(cx, cy, w * 0.3, h * 0.42, color, stroke, sw)
            self.ellipse(cx, cy + h * 0.14, w * 0.18, h * 0.14, tongue)
        elif kind == "wavy":
            pts = [(cx - w * 0.45, cy + h * 0.05), (cx - w * 0.22, cy - h * 0.18), (cx, cy + h * 0.12),
                   (cx + w * 0.22, cy - h * 0.16), (cx + w * 0.45, cy + h * 0.08)]
            self.curve(pts, stroke, max(2.4, sw))

    # ---------------- 输出
    def part_svg(self, name, bg=None):
        inner = []
        for pname, idxs in self.parts:
            if pname != name:
                continue
            if bg:
                inner.append('<rect x="0" y="0" width="%s" height="%s" fill="%s"/>' % (_f(self.w), _f(self.h), bg))
            inner.append('<g id="%s">\n%s\n</g>' % (name, "\n".join(self.elems[i]["xml"] for i in idxs)))
        return "\n".join(inner)

    def svg(self, bg=None, parts=None):
        names = parts or [p for p, _ in self.parts]
        body = "\n".join(self.part_svg(n, bg) for n in names)
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %s %s" width="%s" height="%s">\n%s\n</svg>\n'
                % (_f(self.w), _f(self.h), _f(self.w), _f(self.h), body))

    def write(self, path, bg=None):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.svg(bg))
        return path

    # ---------------- 自检
    def bbox(self, group=None, part=None):
        b = None
        for e in self.elems:
            if group is not None and e["group"] != group:
                continue
            if part is not None and e["part"] != part:
                continue
            b = _union(b, e["bbox"])
        return b

    def metrics(self, part=None):
        total = self.bbox(part=part)
        groups = {}
        for e in self.elems:
            if part is not None and e["part"] != part:
                continue
            g = e["group"]
            groups[g] = _union(groups.get(g), e["bbox"])
        fills = sorted({e["fill"] for e in self.elems if e["fill"]})
        m = {"total": total, "groups": groups, "n_elems": sum(
            1 for e in self.elems if part is None or e["part"] == part), "n_colors": len(fills),
            "colors": fills}
        if total and total[3] > 0:
            m["total_h"] = total[3]
            m["total_w"] = total[2]
        # 头部与眼睛比例（约定语义分组：head / face、eye_l / eye_r、hand_l / hand_r、feet / shoe）
        head = groups.get("head") or groups.get("face")
        if head and total and total[3] > 0:
            m["head_h"] = head[3]
            m["head_ratio"] = head[3] / total[3]
            ew = [v for k, v in self.eye_widths.items() if k.startswith("eye")]
            if ew:
                m["eye_w"] = sum(ew) / len(ew)
                m["eye_to_head"] = m["eye_w"] / head[2]
            m["face_w"] = head[2]
        # 遮挡检查：语义关键部位（手/脚）是否被后绘制的大面积分组覆盖
        key_groups = [g for g in ("hand_l", "hand_r", "feet", "shoe_l", "shoe_r") if g in groups]
        occl = []
        for g in key_groups:
            gb = groups[g]
            cx, cy = gb[0] + gb[2] / 2.0, gb[1] + gb[3] / 2.0
            g_area = max(gb[2] * gb[3], 1.0)
            last_idx = max(i for i, e in enumerate(self.elems)
                           if e["group"] == g and (part is None or e["part"] == part))
            cover = None
            for i, e in enumerate(self.elems):
                if i <= last_idx or e["group"] == g:
                    continue
                if part is not None and e["part"] != part:
                    continue
                x, y, w, h = e["bbox"]
                if w * h > g_area * 8 and x <= cx <= x + w and y <= cy <= y + h:
                    cover = e["group"]
            if cover:
                occl.append((g, cover))
        m["occluded"] = occl
        if total:
            left = total[0] + total[2] / 2.0 - self.axis
            m["balance"] = abs(left) / max(total[2], 1.0)
        return m

    def check(self, part=None, head_ratio=(0.36, 0.58), eye_to_head=(0.16, 0.32)):
        """按二次元 Q 版审美经验给出告警列表（无告警返回空列表）。"""
        m = self.metrics(part)
        warns = []
        hr = m.get("head_ratio")
        if hr is not None and not (head_ratio[0] <= hr <= head_ratio[1]):
            warns.append("头部高度占比 %.2f 超出 Q 版建议区间 %s（头太小显呆板 / 太大显畸形）"
                         % (hr, head_ratio))
        eh = m.get("eye_to_head")
        if eh is not None and not (eye_to_head[0] <= eh <= eye_to_head[1]):
            warns.append("单眼宽度/头宽 = %.2f 超出建议区间 %s（过小无神、过大像外星人）" % (eh, eye_to_head))
        for g, cover in m.get("occluded", []):
            warns.append("关键部位 %s 的包围盒中心被后绘制的 %s 覆盖，可能被遮挡，请调整层级或位置" % (g, cover))
        if m.get("balance", 0) > 0.12:
            warns.append("整体左右重心偏移 %.2f，构图可能失衡" % m["balance"])
        if m.get("n_colors", 0) > 26:
            warns.append("用色数量 %d 偏多，注意控制主色/辅助色/点缀色比例" % m["n_colors"])
        return warns
