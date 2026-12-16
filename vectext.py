# -*- coding: utf-8 -*-
"""vectext.py —— 把文本转成矢量字形轮廓（fontTools [+ skia-pathops]），供 anbuild.symbol_shape 使用。

为什么需要：工程里放 DOMDynamicText / DOMStaticText，SWF 会带 DefineTextEdit/DefineFont，
Animate 运行时用播放端字体栅格化，文本元件刚出场常闪一帧，且换机器会缺字体。
转成矢量字形后 SWF 里没有文本/字体标签，`lint.py` 的 [TEXT] 项归零。

依赖：
    pip install fonttools
    pip install skia-pathops      # 推荐：TrueType 字形笔画重叠，不做布尔并集会在 even-odd 下缺笔

用法：
    from vectext import emit_text, text_metrics, FONT_KAI
    def draw(sb):                      # doc.symbol_shape(name, draw) 的 draw 接收 ShapeBuilder
        emit_text(sb, "破阵子", 50, "#F5D9A0", FONT_KAI, x=0, baseline=0, align="left")

注意：不要用「同形偏移叠影」做文字阴影 —— 两层同形填充在 even-odd 规则下互相抵消，
整段文字会直接消失。需要描边感时请改用不同字形大小或外扩轮廓。
"""
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
from xflgen import poly_edges

try:
    import pathops
except Exception:                                    # 未装 skia-pathops 时退回原始轮廓
    pathops = None

FONT_KAI = r"C:\Windows\Fonts\STKAITI.TTF"
FONT_HEI = r"C:\Windows\Fonts\simhei.ttf"
FONT_YAHEI = r"C:\Windows\Fonts\msyh.ttc"

_CACHE = {}
_SEG = {}


def _glyph_segments(font_path, font_number, gs, gname):
    """取字形轮廓；有 skia-pathops 时做布尔并集简化（TrueType 非零环绕 → 互不重叠轮廓），
    这样按 even-odd 填色既保留字怀（洞）又不会因重叠笔画被抵消。"""
    key = (font_path, font_number, gname)
    if key in _SEG:
        return _SEG[key]
    rec = RecordingPen()
    gs[gname].draw(rec)
    if pathops is not None:
        p = pathops.Path()
        pen = p.getPen()
        for op, pts in rec.value:
            fn = getattr(pen, op, None)
            if fn is not None:
                fn(*pts)
        try:
            p.simplify(fix_winding=True, keep_starting_points=False)
            segs = list(p.segments)
        except Exception:
            segs = list(rec.value)
    else:
        segs = list(rec.value)
    _SEG[key] = segs
    return segs


def _load(font_path, font_number=0):
    key = (font_path, font_number)
    if key not in _CACHE:
        f = TTFont(font_path, fontNumber=font_number)
        _CACHE[key] = (f, f.getBestCmap(), f.getGlyphSet(),
                       f["head"].unitsPerEm, f["hhea"].ascent)
    return _CACHE[key]


def _mid(a, b):
    return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)


def _quad(p0, c, p1, steps, k, ox):
    pts = []
    for i in range(1, steps + 1):
        t = i / float(steps)
        u = 1.0 - t
        x = u * u * p0[0] + 2 * t * u * c[0] + t * t * p1[0]
        y = u * u * p0[1] + 2 * t * u * c[1] + t * t * p1[1]
        pts.append((ox + x * k, -y * k))
    return pts


def text_contours(text, size, font_path, font_number=0, steps=8, tracking=0.0):
    """返回 (contours, advance_px, ascent_px)。
    contours：轮廓列表，每轮廓 [(x, y)]，x 自 0 起、y 向下、基线 y=0（y 为负即基线上方）。"""
    font, cmap, gs, upm, asc = _load(font_path, font_number)
    k = size / float(upm)
    contours = []
    pen_x = 0.0
    for ch in text:
        gname = cmap.get(ord(ch))
        if gname is None:
            pen_x += size * 0.5
            continue
        g = gs[gname]
        segs = _glyph_segments(font_path, font_number, gs, gname)
        cur = []
        last = None

        def flush():
            if len(cur) >= 3:
                contours.append(list(cur))

        for op, pts in segs:
            if op == "moveTo":
                flush()
                cur = [(pen_x + pts[0][0] * k, -pts[0][1] * k)]
                last = pts[0]
            elif op == "lineTo":
                cur.append((pen_x + pts[0][0] * k, -pts[0][1] * k))
                last = pts[0]
            elif op == "qCurveTo":
                if pts[-1] is None:
                    offs = list(pts[:-1])
                    start = _mid(offs[-1], offs[0])
                    flush()
                    cur = [(pen_x + start[0] * k, -start[1] * k)]
                    for i in range(len(offs)):
                        c = offs[i]
                        e = _mid(c, offs[(i + 1) % len(offs)])
                        cur.extend(_quad(start, c, e, steps, k, pen_x))
                        start = e
                    last = start
                else:
                    offs = list(pts[:-1])
                    end = pts[-1]
                    if not offs:
                        cur.append((pen_x + end[0] * k, -end[1] * k))
                    else:
                        p0 = last
                        for i, c in enumerate(offs):
                            e = _mid(c, offs[i + 1]) if i < len(offs) - 1 else end
                            cur.extend(_quad(p0, c, e, steps, k, pen_x))
                            p0 = e
                    last = end
            elif op == "curveTo":
                p0 = last
                c1, c2, end = pts
                for i in range(1, steps * 2 + 1):
                    t = i / float(steps * 2)
                    u = 1.0 - t
                    x = u**3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t**3 * end[0]
                    y = u**3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t**3 * end[1]
                    cur.append((pen_x + x * k, -y * k))
                last = end
            elif op in ("closePath", "endPath"):
                flush()
                cur = []
                last = None
        flush()
        pen_x += g.width * k + tracking
    return contours, pen_x, asc * k


def text_metrics(text, size, font_path, font_number=0, tracking=0.0):
    _, adv, asc = text_contours(text, size, font_path, font_number, steps=2, tracking=tracking)
    return adv, asc


def emit_text(sb, text, size, color, font_path=FONT_KAI, x=0.0, baseline=0.0,
              align="left", font_number=0, steps=8, tracking=0.0, alpha=None):
    """把文本轮廓写入 ShapeBuilder（或 anbuild.Draw）。x/baseline 为文本起点
    （align="center" 时 x 为水平中心）。返回文本宽度。"""
    contours, adv, _ = text_contours(text, size, font_path, font_number, steps, tracking)
    ox = x - adv * 0.5 if align == "center" else x
    b = sb.s if hasattr(sb, "s") else sb          # 兼容 anbuild.Draw 与 ShapeBuilder
    idx = b.fill_index(color, alpha)
    for c in contours:
        pts = [(ox + px, baseline + py) for (px, py) in c]
        b.edges.append(
            f'<Edge fillStyle1="{idx}" fillStyle0="0" edges="{poly_edges(pts)}"/>')
    return adv
