"""
svg_doc.py —— SVG 文档级转录器（P0 升级版）

能力：
- 图元：path / rect（含 rx/ry 圆角）/ circle / ellipse / line / polygon / polyline
- 样式：fill / stroke / fill-opacity / stroke-opacity / opacity / fill-rule /
        stroke-width / stroke-linecap / stroke-linejoin（属性与 style="" 均可）
- 变换：translate / scale / rotate(a [cx cy]) / skewX / skewY / matrix，支持嵌套累积 CTM
- 分组：顶层 <g id="..."> 或 <g data-layer="..."> 拆为独立 Part（供 symbol_svg 分件）
- 渐变：linearGradient / radialGradient（objectBoundingBox 与 userSpaceOnUse）
- 孔洞：fill-rule=evenodd 共享同一 fillStyle（Animate even-odd 原生成孔）；
        fill-rule=nonzero 时每个子路径独立 fillStyle（避免同色重叠被打洞，见 docs/xfl_notes.md S5）
- 曲线：PathData 保留原始三次贝塞尔；导出时按 tol(px) 自适应细分为二次贝塞尔
- 兼容：transcribe(svg_path, stage_w, stage_h, shape) 旧签名/旧行为保留

坐标映射：SVG viewBox -> 舞台（等比缩放 + 居中偏移）；stage_w/h 为 None 时 1:1。
"""
import math
import re
import xml.etree.ElementTree as ET

from svg2xfl import (parse_path, split_subpaths, subpath_to_edge, ops_to_pathdata,
                     parse_transform, PathData, SubPath)
from xflgen import ShapeBuilder
from geom import Mat

NS_SVG = "{http://www.w3.org/2000/svg}"

_NAMED = {
    "black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000",
    "blue": "#0000FF", "yellow": "#FFFF00", "cyan": "#00FFFF", "magenta": "#FF00FF",
    "gray": "#808080", "grey": "#808080", "silver": "#C0C0C0", "maroon": "#800000",
    "olive": "#808000", "lime": "#00FF00", "aqua": "#00FFFF", "teal": "#008080",
    "navy": "#000080", "fuchsia": "#FF00FF", "purple": "#800080", "orange": "#FFA500",
    "pink": "#FFC0CB", "brown": "#A52A2A", "gold": "#FFD700", "transparent": None,
}


def _float(v, default=0.0):
    if v is None:
        return default
    try:
        return float(re.sub(r"[a-z%]+$", "", str(v).strip()))
    except Exception:
        return default


def _clamp01(v):
    return max(0.0, min(1.0, float(v)))


def parse_color(v):
    """SVG 颜色 -> (hex '#RRGGBB', alpha 0~1) 或 (None, 0)。
    支持 #rgb / #rrggbb / #rrggbbaa / rgb() / rgba() / 常用命名色。"""
    if v is None:
        return None, 0.0
    s = str(v).strip()
    if not s or s == "none":
        return None, 0.0
    low = s.lower()
    if low in _NAMED:
        c = _NAMED[low]
        return (c, 1.0) if c else (None, 0.0)
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            return ("#" + "".join(ch * 2 for ch in h)).upper(), 1.0
        if len(h) == 4:
            return "#" + "".join(ch * 2 for ch in h[:3]), int(h[3] * 2, 16) / 255.0
        if len(h) == 6:
            return "#" + h.upper(), 1.0
        if len(h) == 8:
            return "#" + h[:6].upper(), int(h[6:8], 16) / 255.0
    m = re.match(r"rgba?\(([^)]+)\)", low)
    if m:
        parts = [p.strip() for p in m.group(1).split(",")]
        vals = []
        for p in parts[:3]:
            if p.endswith("%"):
                vals.append(int(round(float(p[:-1]) * 2.55)))
            else:
                vals.append(int(round(float(p))))
        a = float(parts[3]) if len(parts) > 3 else 1.0
        return "#%02X%02X%02X" % tuple(max(0, min(255, x)) for x in vals), _clamp01(a)
    # 未知颜色：原样返回，交给 Animate 解释
    return s, 1.0


def _color(v, default="#000000"):
    """旧接口兼容：颜色 -> hex 或 None"""
    c, _ = parse_color(v)
    if c is None:
        return None
    return c


# ================================================================ 渐变
class Grad:
    def __init__(self, gid, kind, stops, coords, units="objectBoundingBox"):
        self.id = gid
        self.kind = kind               # linear / radial
        self.stops = stops             # [(ratio, color, opacity)]
        self.coords = coords           # linear: (x1,y1,x2,y2)  radial: (cx,cy,r)
        self.units = units


def parse_gradients(root, NSSVG=NS_SVG):
    """解析 <defs> 中的 linearGradient / radialGradient（支持 href 继承）"""
    grads = {}
    raw = {}
    for defs in root.iter():
        if defs.tag.split("}")[-1] != "defs":
            continue
        for g in defs:
            tag = g.tag.split("}")[-1]
            if tag not in ("linearGradient", "radialGradient"):
                continue
            gid = g.get("id")
            if not gid:
                continue
            stops = []
            for st in list(g):
                if st.tag.split("}")[-1] != "stop":
                    continue
                off_s = str(st.get("offset", "0")).strip()
                off = _float(off_s, 0.0)
                if off_s.endswith("%"):
                    off = off / 100.0
                style = st.get("style", "")
                m = re.search(r"stop-color:\s*([^;]+)", style)
                color = _color(m.group(1)) if m else _color(st.get("stop-color"), "#000000")
                mo = re.search(r"stop-opacity:\s*([\d.]+)", style)
                op = float(mo.group(1)) if mo else _float(st.get("stop-opacity"), 1.0)
                stops.append((off, color or "#000000", op))
            raw[gid] = (tag, g, stops)
    for gid, (tag, g, stops) in raw.items():
        kind = "linear" if tag == "linearGradient" else "radial"
        # href / xlink:href 继承
        href = g.get("href") or g.get("{http://www.w3.org/1999/xlink}href")
        base_g = None
        if href and href.startswith("#") and href[1:] in raw:
            base_g = raw[href[1:]][1]
        def attr(name, default):
            v = g.get(name)
            if v is None and base_g is not None:
                v = base_g.get(name)
            return _float(v, default) if v is not None else default
        units = g.get("gradientUnits") or (base_g.get("gradientUnits") if base_g is not None else None) \
            or "objectBoundingBox"
        if kind == "linear":
            coords = (attr("x1", 0), attr("y1", 0), attr("x2", 1), attr("y2", 0))
        else:
            coords = (attr("cx", 0.5), attr("cy", 0.5), attr("r", 0.5))
        grads[gid] = Grad(gid, kind, stops, coords, units)
    return grads


def grad_xml(grad, bbox, ctm=None):
    """渐变 -> FillStyle 内部 XML 片段（坐标已换算到舞台 px，tx/ty 写 twips）"""
    bx, by, bw, bh = bbox
    entries = "".join(
        f'<GradientEntry color="{col}" alpha="{op}" ratio="{r:.6f}"/>'
        for r, col, op in grad.stops)
    if grad.kind == "linear":
        x1, y1, x2, y2 = grad.coords
        if grad.units == "objectBoundingBox":
            p1 = (bx + x1 * bw, by + y1 * bh)
            p2 = (bx + x2 * bw, by + y2 * bh)
        else:
            if ctm is not None:
                p1 = ctm.apply((x1, y1))
                p2 = ctm.apply((x2, y2))
            else:
                p1, p2 = (x1, y1), (x2, y2)
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = math.hypot(dx, dy)
        if length < 1e-9:
            length = 1.0
            dx, dy = 1.0, 0.0
        k = length * 20 / 32768.0
        ux, uy = dx / length, dy / length
        a, b, c, d = ux * k, uy * k, -uy * k, ux * k
        tx = p1[0] * 20 + 16384 * a
        ty = p1[1] * 20 + 16384 * b
        return (f'<LinearGradient><matrix><Matrix a="{a:.8f}" b="{b:.8f}" c="{c:.8f}" '
                f'd="{d:.8f}" tx="{tx:.2f}" ty="{ty:.2f}"/></matrix>{entries}</LinearGradient>')
    cx, cy, r = grad.coords
    if grad.units == "objectBoundingBox":
        pcx, pcy, pr = bx + cx * bw, by + cy * bh, r * min(bw, bh)
    else:
        if ctm is not None:
            pcx, pcy = ctm.apply((cx, cy))
            pr = r * ctm.scale_factor()
        else:
            pcx, pcy, pr = cx, cy, r
    a = pr * 20 / 16384.0
    return (f'<RadialGradient><matrix><Matrix a="{a:.8f}" d="{a:.8f}" '
            f'tx="{pcx * 20:.2f}" ty="{pcy * 20:.2f}"/></matrix>{entries}</RadialGradient>')


# ================================================================ 文档模型
class Item:
    """一个可绘制元素：路径（已应用 CTM，舞台 px 坐标）+ 解析后的样式"""

    __slots__ = ("pathdata", "style", "ctm")

    def __init__(self, pathdata, style, ctm=None):
        self.pathdata = pathdata
        self.style = style
        self.ctm = ctm or Mat.identity()

    def transformed(self, mat, scale_factor=1.0):
        """返回再应用一个矩阵后的新 Item（描边宽度按缩放因子同步）"""
        st = dict(self.style)
        if "stroke-width" in st:
            st["stroke-width"] = str(_float(st["stroke-width"], 1.0) * scale_factor)
        return Item(self.pathdata.transform(mat), st, self.ctm @ mat)

    def bbox(self):
        return self.pathdata.bbox()


class Part:
    """一个分件（顶层 <g id> 或 data-layer），可含多个 Item"""

    def __init__(self, name):
        self.name = name
        self.items = []

    def bbox(self):
        if not self.items:
            return (0.0, 0.0, 1.0, 1.0)
        boxes = [it.bbox() for it in self.items]
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[0] + b[2] for b in boxes)
        y1 = max(b[1] + b[3] for b in boxes)
        return (x0, y0, max(x1 - x0, 1e-6), max(y1 - y0, 1e-6))

    def pathdata(self):
        out = []
        for it in self.items:
            out += it.pathdata.subpaths
        return PathData(out)


class SVGDocument:
    def __init__(self, parts, width, height, grads, warnings, viewbox=None):
        self.parts = parts
        self.width = width
        self.height = height
        self.grads = grads
        self.warnings = warnings
        self.viewbox = viewbox

    def part(self, name):
        for p in self.parts:
            if p.name == name:
                return p
        raise KeyError(f"svg part not found: {name!r} (have: {[p.name for p in self.parts]})")


# ================================================================ 样式解析
_STYLE_KEYS = ("fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity",
               "opacity", "fill-rule", "stroke-linecap", "stroke-linejoin")


def _style_of(el, inherited):
    """合并：继承样式 <- 元素属性 <- style="" 内联声明"""
    st = dict(inherited)
    for k in _STYLE_KEYS:
        v = el.get(k)
        if v is not None:
            st[k] = v
    inline = el.get("style")
    if inline:
        for decl in inline.split(";"):
            if ":" not in decl:
                continue
            k, v = decl.split(":", 1)
            k = k.strip().lower()
            if k in _STYLE_KEYS:
                st[k] = v.strip()
    return st


def _num_style(st, key, default):
    v = st.get(key)
    if v is None:
        return default
    return _float(v, default)


def _shape_to_d(tag, attrs):
    """把基本图元转成 path d 字符串（与旧版一致，rect 额外支持 rx/ry 圆角）"""
    if tag == "path":
        return attrs.get("d", "")
    if tag == "rect":
        x, y = _float(attrs.get("x")), _float(attrs.get("y"))
        w, h = _float(attrs.get("width")), _float(attrs.get("height"))
        rx = _float(attrs.get("rx"), 0.0)
        ry = _float(attrs.get("ry"), rx)
        if rx > 0 and ry > 0:
            rx, ry = min(rx, w / 2), min(ry, h / 2)
            return (f"M {x+rx} {y} H {x+w-rx} A {rx} {ry} 0 0 1 {x+w} {y+ry} "
                    f"V {y+h-ry} A {rx} {ry} 0 0 1 {x+w-rx} {y+h} "
                    f"H {x+rx} A {rx} {ry} 0 0 1 {x} {y+h-ry} "
                    f"V {y+ry} A {rx} {ry} 0 0 1 {x+rx} {y} Z")
        return f"M {x} {y} H {x+w} V {y+h} H {x} Z"
    if tag == "circle":
        cx, cy, r = _float(attrs.get("cx")), _float(attrs.get("cy")), _float(attrs.get("r"))
        return (f"M {cx+r} {cy} A {r} {r} 0 1 1 {cx-r} {cy} "
                f"A {r} {r} 0 1 1 {cx+r} {cy} Z")
    if tag == "ellipse":
        cx, cy = _float(attrs.get("cx")), _float(attrs.get("cy"))
        rx, ry = _float(attrs.get("rx")), _float(attrs.get("ry"))
        return (f"M {cx+rx} {cy} A {rx} {ry} 0 1 1 {cx-rx} {cy} "
                f"A {rx} {ry} 0 1 1 {cx+rx} {cy} Z")
    if tag == "line":
        return (f"M {_float(attrs.get('x1'))} {_float(attrs.get('y1'))} "
                f"L {_float(attrs.get('x2'))} {_float(attrs.get('y2'))}")
    if tag in ("polygon", "polyline"):
        pts = re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", attrs.get("points", ""))
        xy = [(float(pts[i]), float(pts[i + 1])) for i in range(0, len(pts) - 1, 2)]
        if not xy:
            return ""
        d = "M " + " L ".join(f"{x} {y}" for x, y in xy)
        if tag == "polygon":
            d += " Z"
        return d
    return ""


_SHAPE_TAGS = ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline")
_SKIP_TAGS = ("defs", "title", "desc", "metadata", "style", "clipPath", "mask",
              "pattern", "symbol", "marker", "linearGradient", "radialGradient",
              "filter", "script", "text", "tspan")


# ================================================================ 解析入口
def load_svg(svg_path, stage_w=None, stage_h=None, tol=0.1, keep_1to1=False):
    """解析 SVG 为 SVGDocument。

    stage_w/stage_h 给定时按旧规则等比缩放到舞台并居中；为 None 或 keep_1to1=True
    时保持 SVG 用户坐标 1:1（symbol_svg 分件用，坐标原点即 SVG 原点）。
    """
    tree = ET.parse(svg_path)
    root = tree.getroot()
    ns = NS_SVG if root.tag.startswith(NS_SVG) else ""
    warnings = []
    grads = parse_gradients(root, ns)

    vb = root.get("viewBox")
    if vb:
        v = [float(x) for x in re.split(r"[ ,]+", vb.strip()) if x]
        vx, vy, vw, vh = v[0], v[1], v[2], v[3]
    else:
        vx, vy = 0.0, 0.0
        vw = _float(root.get("width"), stage_w or 1.0)
        vh = _float(root.get("height"), stage_h or 1.0)

    if stage_w is None or stage_h is None or keep_1to1:
        view = Mat.identity()
        out_w, out_h = vw, vh
    else:
        s = min(stage_w / vw, stage_h / vh) if vw > 0 and vh > 0 else 1.0
        ox = (stage_w - vw * s) / 2 - vx * s
        oy = (stage_h - vh * s) / 2 - vy * s
        view = Mat.translate(ox, oy) @ Mat.scale(s)
        out_w, out_h = stage_w, stage_h

    base_style = {"fill": "#000000", "stroke": "none", "stroke-width": "1",
                  "fill-opacity": "1", "stroke-opacity": "1", "opacity": "1",
                  "fill-rule": "nonzero", "stroke-linecap": "butt",
                  "stroke-linejoin": "miter"}

    parts = []
    auto = [0]

    def walk(el, part, ctm, style, opacity):
        tag = el.tag.split("}")[-1]
        if tag in _SKIP_TAGS:
            return
        st = _style_of(el, style)
        local = parse_transform(el.get("transform", ""))
        ctm2 = ctm @ local
        # 元素自身 opacity 只乘一次：子元素继承的样式里不再重复携带
        own_op = _clamp01(_num_style(st, "opacity", 1.0))
        op = opacity * own_op
        if tag == "g" or tag == "svg":
            child_st = dict(st)
            child_st["opacity"] = "1"
            for child in list(el):
                walk(child, part, ctm2, child_st, op)
            return
        if tag == "use":
            warnings.append("unsupported element <use> skipped")
            return
        if tag in _SHAPE_TAGS:
            d = _shape_to_d(tag, el.attrib)
            if not d:
                return
            ops = parse_path(d)
            if not ops:
                return
            pd = ops_to_pathdata(ops).transform(ctm2)
            if not pd.subpaths:
                return
            s2 = dict(st)
            s2["opacity"] = str(op)
            # 描边宽度按 CTM 几何平均缩放
            sw = _num_style(st, "stroke-width", 1.0)
            s2["stroke-width"] = str(sw * ctm2.scale_factor())
            part.items.append(Item(pd, s2, ctm2))
            return
        warnings.append(f"unsupported element <{tag}> skipped")

    for child in list(root):
        tag = child.tag.split("}")[-1]
        if tag in _SKIP_TAGS:
            continue
        if tag == "g":
            gname = child.get("id") or child.get("data-layer")
            if gname:
                part = Part(gname)
                parts.append(part)
                walk(child, part, view, base_style, 1.0)
            else:
                auto[0] += 1
                part = Part(f"group_{auto[0]}")
                parts.append(part)
                walk(child, part, view, base_style, 1.0)
        else:
            if not parts or parts[-1].name != "root":
                part = Part("root")
                parts.append(part)
            else:
                part = parts[-1]
            walk(child, part, view, base_style, 1.0)

    if not parts:
        parts.append(Part("root"))
    # 移除空 Part
    parts = [p for p in parts if p.items] or [Part("root")]
    # 重名去重
    seen = {}
    for p in parts:
        if p.name in seen:
            seen[p.name] += 1
            p.name = f"{p.name}_{seen[p.name]}"
        else:
            seen[p.name] = 0
    return SVGDocument(parts, out_w, out_h, grads, warnings, (vx, vy, vw, vh))


# ================================================================ 发射到 ShapeBuilder
def fill_subpaths(subpaths, evenodd=False):
    """按 XFL 填充约定规范子路径绕向（fillStyle1 填充有向边左侧，反向绕行的填充会被 Animate 丢弃）。

    - 单子路径 / nonzero 独立填充：每个子路径统一为正向（鞋带面积 > 0）；
    - evenodd 多子路径：按包含关系确定嵌套深度，偶数层正向（外轮廓）、奇数层反向（孔洞）。
    返回的新子路径一律 closed=True（SVG 填充隐式闭合，XFL 需显式闭合才成面）。
    """
    if not evenodd or len(subpaths) <= 1:
        out = []
        for sp in subpaths:
            c = sp.copy()
            c.closed = True
            out.append(c.oriented(True))
        return out
    items = []
    for sp in subpaths:
        c = sp.copy()
        c.closed = True
        items.append((abs(c.signed_area()), c))
    items.sort(key=lambda t: -t[0])
    out = []
    for i, (_, sp) in enumerate(items):
        pt = sp.start
        depth = 0
        for j in range(i):
            if items[j][1].contains(pt):
                depth += 1
        out.append(sp.oriented(depth % 2 == 0))
    return out


def emit_item(shape, item, grads, tol=0.1, warnings=None):
    """把一个 Item 写进 ShapeBuilder（填充/描边样式 + Edge）"""
    st = item.style
    pd = item.pathdata
    if not pd.subpaths:
        return
    bbox = pd.bbox()
    op = _clamp01(_num_style(st, "opacity", 1.0))
    fill = st.get("fill", "#000000")
    stroke = st.get("stroke", "none")
    fill_op = _clamp01(_num_style(st, "fill-opacity", 1.0)) * op
    stroke_op = _clamp01(_num_style(st, "stroke-opacity", 1.0)) * op
    rule = (st.get("fill-rule") or "nonzero").strip().lower()
    evenodd = (rule == "evenodd")

    # ---------------- 填充
    if fill and fill != "none":
        mg = re.match(r"url\(#([^)]+)\)", str(fill))
        if mg and mg.group(1) in grads:
            g = grads[mg.group(1)]
            frag = grad_xml(g, bbox, item.ctm)
            if evenodd or len(pd.subpaths) == 1:
                idx = shape.add_fill_style_xml(frag)
                for sp in fill_subpaths(pd.subpaths, evenodd):
                    shape.edges.append(
                        f'<Edge fillStyle1="{idx}" fillStyle0="0" edges="{sp.to_edge(tol=tol)}"/>')
            else:
                # nonzero：每个子路径独立 fillStyle，避免同色重叠被 even-odd 打洞
                for sp in fill_subpaths(pd.subpaths, False):
                    idx = shape.add_fill_style_xml(frag, unique=True)
                    shape.edges.append(
                        f'<Edge fillStyle1="{idx}" fillStyle0="0" edges="{sp.to_edge(tol=tol)}"/>')
        else:
            color, ca = parse_color(fill)
            if color:
                alpha = fill_op * ca
                if evenodd or len(pd.subpaths) == 1:
                    idx = shape.fill_index(color, alpha if alpha < 0.999 else None)
                    for sp in fill_subpaths(pd.subpaths, evenodd):
                        shape.edges.append(
                            f'<Edge fillStyle1="{idx}" fillStyle0="0" edges="{sp.to_edge(tol=tol)}"/>')
                else:
                    for sp in fill_subpaths(pd.subpaths, False):
                        idx = shape.fill_index(color, alpha if alpha < 0.999 else None, unique=True)
                        shape.edges.append(
                            f'<Edge fillStyle1="{idx}" fillStyle0="0" edges="{sp.to_edge(tol=tol)}"/>')
            elif warnings is not None:
                warnings.append(f"unresolved fill paint: {fill!r}")

    # ---------------- 描边
    if stroke and stroke != "none":
        scol, ca = parse_color(stroke)
        if scol:
            alpha = stroke_op * ca
            sw = _num_style(st, "stroke-width", 1.0)
            if sw <= 0:
                return
            caps = {"butt": "none", "round": "round", "square": "square"}.get(
                (st.get("stroke-linecap") or "butt").strip().lower(), "none")
            joins = {"miter": "miter", "round": "round", "bevel": "bevel"}.get(
                (st.get("stroke-linejoin") or "miter").strip().lower(), "miter")
            idx = shape.stroke_index(scol, sw, caps, joins, alpha if alpha < 0.999 else None)
            for sp in pd.subpaths:
                shape.edges.append(
                    f'<Edge strokeStyle="{idx}" fillStyle0="0" fillStyle1="0" '
                    f'edges="{sp.to_edge(tol=tol)}"/>')


def emit_part(shape, part, grads, tol=0.1, warnings=None):
    for item in part.items:
        emit_item(shape, item, grads, tol, warnings)


# ================================================================ 旧接口兼容
class SVGTranscriber:
    """SVG -> XFL 形状/样式（兼容旧字段；新代码请用 load_svg + emit_item）"""

    def __init__(self, stage_w, stage_h):
        self.stage_w = stage_w
        self.stage_h = stage_h
        self.scale = 1.0
        self.ox = 0.0
        self.oy = 0.0
        self.shape = ShapeBuilder()
        self.grad_defs = {}
        self.doc = None
        self.warnings = []

    def set_viewbox(self, vx, vy, vw, vh):
        if vw <= 0 or vh <= 0:
            return
        s = min(self.stage_w / vw, self.stage_h / vh)
        self.scale = s
        self.ox = (self.stage_w - vw * s) / 2 - vx * s
        self.oy = (self.stage_h - vh * s) / 2 - vy * s


def transcribe(svg_path, stage_w, stage_h, shape: ShapeBuilder, tol=0.1):
    """转录 SVG 文件 -> ShapeBuilder（旧签名兼容；新增 tol 与完整样式/变换/分组能力）"""
    doc = load_svg(svg_path, stage_w, stage_h, tol=tol)
    tr = SVGTranscriber(stage_w, stage_h)
    tr.doc = doc
    tr.grad_defs = doc.grads
    tr.warnings = list(doc.warnings)
    for part in doc.parts:
        emit_part(shape, part, doc.grads, tol=tol, warnings=tr.warnings)
    return tr
