"""
svg_doc.py —— SVG 文档级转录器
解析 SVG（path/rect/circle/ellipse/line/polygon/polyline + 渐变 defs）
-> xflgen.ShapeBuilder / 元件 / 主时间线

坐标映射：SVG viewBox -> 舞台（等比缩放 + 居中偏移）
"""
import re, math
import xml.etree.ElementTree as ET
from svg2xfl import parse_path, subpath_to_edge, split_subpaths
from xflgen import ShapeBuilder


def _float(v, default=0.0):
    if v is None:
        return default
    try:
        return float(re.sub(r"[a-z%]+$", "", str(v).strip()))
    except Exception:
        return default


def _color(v, default="#000000"):
    if not v or v == "none":
        return None
    v = str(v).strip()
    if v.startswith("#") and len(v) == 4:
        v = "#" + "".join(c * 2 for c in v[1:])
    return v


class Grad:
    def __init__(self, gid, kind, stops, coords, units="objectBoundingBox"):
        self.id = gid
        self.kind = kind               # linear / radial
        self.stops = stops             # [(ratio, color, opacity)]
        self.coords = coords           # linear: (x1,y1,x2,y2)  radial: (cx,cy,r)
        self.units = units


def parse_gradients(root, NSSVG):
    defs = root.find(f"{NSSVG}defs")
    grads = {}
    if defs is None:
        return grads
    for g in defs:
        tag = g.tag.split("}")[-1]
        if tag not in ("linearGradient", "radialGradient"):
            continue
        stops = []
        for st in g.findall(f"{NSSVG}stop"):
            off = _float(st.get("offset"), 0.0)
            if str(st.get("offset", "")).strip().endswith("%"):
                off = _float(st.get("offset"), 0.0) / 100.0
            style = st.get("style", "")
            m = re.search(r"stop-color:\s*([^;]+)", style)
            color = _color(m.group(1)) if m else _color(st.get("stop-color"), "#000000")
            mo = re.search(r"stop-opacity:\s*([\d.]+)", style)
            op = float(mo.group(1)) if mo else _float(st.get("stop-opacity"), 1.0)
            stops.append((off, color, op))
        kind = "linear" if tag == "linearGradient" else "radial"
        if kind == "linear":
            coords = (_float(g.get("x1"), 0), _float(g.get("y1"), 0),
                      _float(g.get("x2"), 1), _float(g.get("y2"), 0))
        else:
            coords = (_float(g.get("cx"), 0.5), _float(g.get("cy"), 0.5),
                      _float(g.get("r"), 0.5))
        gid = g.get("id")
        if gid:
            grads[gid] = Grad(gid, kind, stops, coords,
                              g.get("gradientUnits", "objectBoundingBox"))
    return grads


class SVGTranscriber:
    """SVG -> XFL 形状/样式"""

    def __init__(self, stage_w, stage_h):
        self.stage_w = stage_w
        self.stage_h = stage_h
        self.scale = 1.0
        self.ox = 0.0
        self.oy = 0.0
        self.shape = ShapeBuilder()
        self.grad_defs = {}

    def set_viewbox(self, vx, vy, vw, vh):
        if vw <= 0 or vh <= 0:
            return
        sx = self.stage_w / vw
        sy = self.stage_h / vh
        s = min(sx, sy)
        self.scale = s
        self.ox = (self.stage_w - vw * s) / 2 - vx * s
        self.oy = (self.stage_h - vh * s) / 2 - vy * s

    # ---------------- 渐变 -> FillStyle XML 片段
    def grad_xml(self, grad, bbox):
        bx, by, bw, bh = bbox
        if grad.kind == "linear":
            x1, y1, x2, y2 = grad.coords
            if grad.units == "objectBoundingBox":
                p1 = (bx + x1 * bw, by + y1 * bh)
                p2 = (bx + x2 * bw, by + y2 * bh)
            else:
                p1, p2 = ((x1, y1), (x2, y2))
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            k = math.hypot(dx, dy) * 20 / 32768.0
            if k == 0:
                k = 1
            ux, uy = dx / (math.hypot(dx, dy) or 1), dy / (math.hypot(dx, dy) or 1)
            a = ux * k
            b = uy * k
            c = -uy * k
            d = ux * k
            tx = (p1[0] * 20) + 16384 * a
            ty = (p1[1] * 20) + 16384 * b
            entries = "".join(
                f'<GradientEntry color="{col}" alpha="{op}" ratio="{r:.6f}"/>'
                for r, col, op in grad.stops)
            return (f'<LinearGradient><matrix>'
                    f'<Matrix a="{a:.8f}" b="{b:.8f}" c="{c:.8f}" d="{d:.8f}" '
                    f'tx="{tx:.2f}" ty="{ty:.2f}"/></matrix>'
                    f'{entries}</LinearGradient>')
        else:
            cx, cy, r = grad.coords
            if grad.units == "objectBoundingBox":
                pcx, pcy, pr = bx + cx * bw, by + cy * bh, r * min(bw, bh)
            else:
                pcx, pcy, pr = cx, cy, r
            a = pr * 20 / 16384.0
            d = a
            entries = "".join(
                f'<GradientEntry color="{col}" alpha="{op}" ratio="{r:.6f}"/>'
                for r, col, op in grad.stops)
            return (f'<RadialGradient><matrix>'
                    f'<Matrix a="{a:.8f}" d="{d:.8f}" tx="{pcx*20:.2f}" ty="{pcy*20:.2f}"/>'
                    f'</matrix>{entries}</RadialGradient>')

    # ---------------- 样式登记
    def fill_style(self, fill, bbox):
        """返回 fillStyle index；fill 可为颜色或 url(#grad)"""
        if fill is None:
            return None, None
        m = re.match(r"url\(#([^)]+)\)", str(fill))
        if m and m.group(1) in self.grad_defs:
            g = self.grad_defs[m.group(1)]
            xmlfrag = self.grad_xml(g, bbox)
            return self.shape.add_fill_style_xml(xmlfrag), "grad"
        col = _color(fill)
        if col:
            return self.shape.fill_index(col), "solid"
        return None, None

    # ---------------- 形状转录
    def add_svg_element(self, tag, attrs, inherited=None):
        op = inherited or {}
        fill = attrs.get("fill", op.get("fill", "#000000"))
        stroke = attrs.get("stroke", op.get("stroke"))
        sw = _float(attrs.get("stroke-width", op.get("stroke-width", 1)), 1)
        fo = _float(attrs.get("fill-opacity", op.get("fill-opacity", 1)), 1)
        so = _float(attrs.get("stroke-opacity", 1), 1)
        d = attrs.get("d")

        if tag == "rect":
            x, y = _float(attrs.get("x")), _float(attrs.get("y"))
            w, h = _float(attrs.get("width")), _float(attrs.get("height"))
            rx = _float(attrs.get("rx"), 0)
            d = f"M {x} {y} H {x+w} V {y+h} H {x} Z"
        elif tag == "circle":
            cx, cy, r = _float(attrs.get("cx")), _float(attrs.get("cy")), _float(attrs.get("r"))
            d = (f"M {cx+r} {cy} A {r} {r} 0 1 1 {cx-r} {cy} "
                 f"A {r} {r} 0 1 1 {cx+r} {cy} Z")
        elif tag == "ellipse":
            cx, cy = _float(attrs.get("cx")), _float(attrs.get("cy"))
            rx, ry = _float(attrs.get("rx")), _float(attrs.get("ry"))
            d = (f"M {cx+rx} {cy} A {rx} {ry} 0 1 1 {cx-rx} {cy} "
                 f"A {rx} {ry} 0 1 1 {cx+rx} {cy} Z")
        elif tag == "line":
            d = f"M {_float(attrs.get('x1'))} {_float(attrs.get('y1'))} L {_float(attrs.get('x2'))} {_float(attrs.get('y2'))}"
        elif tag in ("polygon", "polyline"):
            pts = re.findall(r"[-+]?\d*\.?\d+", attrs.get("points", ""))
            xy = [(float(pts[i]), float(pts[i + 1])) for i in range(0, len(pts) - 1, 2)]
            d = "M " + " L ".join(f"{x} {y}" for x, y in xy)
            if tag == "polygon":
                d += " Z"
        elif tag == "path":
            d = attrs.get("d", "")

        if not d:
            return

        ops = parse_path(d)
        subs = split_subpaths(ops)
        if not subs:
            return

        bbox = self.path_bbox(ops)

        # 填充（各子路径同色；evenodd 孔洞后续增强）
        fill_idx = None
        if fill and fill != "none":
            fill_idx, _ = self.fill_style(fill, bbox)

        stroke_idx = None
        scol = _color(stroke) if stroke and stroke != "none" else None
        if scol:
            stroke_idx = self.shape.stroke_index(scol, sw)

        alpha_note = "" if fo >= 0.999 else f"<!-- fill-opacity={fo} -->"

        for sub in subs:
            if len(sub) < 2:
                continue
            edges = subpath_to_edge(sub, self.scale, self.ox, self.oy)
            if not edges:
                continue
            if fill_idx:
                # 显式清零另一侧样式引用，杜绝 SWF 状态机继承污染
                self.shape.edges.append(
                    f'<Edge fillStyle1="{fill_idx}" fillStyle0="0" edges="{edges}"/>')
            if stroke_idx:
                self.shape.edges.append(
                    f'<Edge strokeStyle="{stroke_idx}" fillStyle0="0" fillStyle1="0" edges="{edges}"/>')

    def path_bbox(self, ops):
        xs, ys = [], []
        for op, n in ops:
            if op in ("M", "L"):
                xs.append(n[0]); ys.append(n[1])
            elif op == "C":
                xs += [n[0], n[2], n[4], n[6]]
                ys += [n[1], n[3], n[5], n[7]]
            elif op == "Q":
                xs += [n[0], n[2], n[4]]
                ys += [n[1], n[3], n[5]]
            elif op == "A":
                xs += [n[5], n[7]]
                ys += [n[6], n[8]]
        if not xs:
            return (0, 0, 1, 1)
        return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def transcribe(svg_path, stage_w, stage_h, shape: ShapeBuilder):
    """转录 SVG 文件 -> ShapeBuilder"""
    tree = ET.parse(svg_path)
    root = tree.getroot()
    NSSVG = "{http://www.w3.org/2000/svg}"
    if not root.tag.startswith(NSSVG):
        NSSVG = ""

    tr = SVGTranscriber(stage_w, stage_h)
    tr.grad_defs = parse_gradients(root, NSSVG)

    vb = root.get("viewBox")
    if vb:
        v = [float(x) for x in re.split(r"[ ,]+", vb.strip())]
        tr.set_viewbox(v[0], v[1], v[2], v[3])
    else:
        tr.set_viewbox(0, 0, _float(root.get("width"), stage_w), _float(root.get("height"), stage_h))

    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag in ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline"):
            tr.add_svg_element(tag, el.attrib)

    return tr
