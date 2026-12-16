"""
xflgen.py v2 —— XFL 几何图元库（工具链核心，样式表模型修正版）

关键认知（逆向确认）：
- 一个 DOMShape = 一个样式表(fills/strokes) + 多条 Edge，Edge 用 fillStyle1/strokeStyle 引用样式 index
- 同帧同图层的所有形状必须合并到一个 DOMShape，否则 Animate 合并时样式表 index 冲突导致颜色错乱
- Edge 语法：!x y=moveTo  |x y=lineTo  [cx cy ax ay=二次贝塞尔（twips, 1px=20）
- 椭圆 = 8 段二次贝塞尔，控制点 = 相邻锚点切线交点
"""
import math

TW = 20


def tw(px):
    return int(round(px * TW))


# ---------------------------------------------------------------- 曲线数学
def _anchor(cx, cy, rx, ry, deg):
    a = math.radians(deg)
    return (cx + rx * math.cos(a), cy + ry * math.sin(a))


def _ctrl(cx, cy, rx, ry, d1, d2):
    a1, a2 = math.radians(d1), math.radians(d2)
    ax, ay = cx + rx * math.cos(a1), cy + ry * math.sin(a1)
    bx, by = cx + rx * math.cos(a2), cy + ry * math.sin(a2)
    dax, day = -rx * math.sin(a1), ry * math.cos(a1)
    dbx, dby = -rx * math.sin(a2), ry * math.cos(a2)
    det = dax * (-dby) - (-dbx) * day
    if abs(det) < 1e-9:
        return ((ax + bx) / 2, (ay + by) / 2)
    t = ((bx - ax) * (-dby) - (by - ay) * (-dbx)) / det
    return (ax + t * dax, ay + t * day)


def ellipse_edges(cx, cy, rx, ry):
    start = _anchor(cx, cy, rx, ry, 0)
    out = [f"!{tw(start[0])} {tw(start[1])}"]
    for i in range(8):
        c = _ctrl(cx, cy, rx, ry, i * 45, i * 45 + 45)
        a = _anchor(cx, cy, rx, ry, i * 45 + 45)
        out.append(f"[{tw(c[0])} {tw(c[1])} {tw(a[0])} {tw(a[1])}")
        out.append(f"!{tw(a[0])} {tw(a[1])}")
    return "".join(out)


def rect_edges(x, y, w, h):
    a, b, c, d = tw(x), tw(y), tw(x + w), tw(y + h)
    return f"!{a} {b}|{c} {b}|{c} {d}|{a} {d}|{a} {b}"


def _signed_area(points):
    n = len(points)
    return sum(points[i][0] * points[(i + 1) % n][1]
               - points[(i + 1) % n][0] * points[i][1] for i in range(n))


def poly_edges(points, normalize=True):
    """闭合多边形边串。normalize=True 时把顶点规范为屏幕坐标下鞋带面积 > 0 的绕向：
    Animate 的 fillStyle1 是「左侧填充」，反向绕行的多边形内部落在右侧，整块填充会被丢弃。"""
    pts = list(points)
    if normalize and len(pts) >= 3 and _signed_area(pts) < 0:
        pts.reverse()
    pts = [(tw(x), tw(y)) for x, y in pts]
    out = [f"!{pts[0][0]} {pts[0][1]}"]
    for p in pts[1:]:
        out.append(f"|{p[0]} {p[1]}")
    out.append(f"|{pts[0][0]} {pts[0][1]}")
    return "".join(out)


def band_edges(y_top, y_bottom, x0=-1000, x1=2000):
    """水平色带（矩形，超出舞台没关系，发布时会裁剪舞台区域）"""
    return rect_edges(x0, y_top, x1 - x0, y_bottom - y_top)


# ---------------------------------------------------------------- Shape 构建
class ShapeBuilder:
    """同帧所有形状收集进一个 DOMShape（样式表模型）

    样式键：
      fill   : (color, alpha)                        alpha=None/1 表示不透明
      stroke : (color, weight, caps, joins, alpha)   caps/joins=None 用 Animate 默认
    同色但需要独立填充区域时（SVG nonzero 重叠图形）用 unique=True 强制新索引。
    """

    def __init__(self):
        self.fills = []          # [(index, color_or_xml, alpha)]
        self.strokes = []        # [(index, color, weight, caps, joins, alpha)]
        self.edges = []          # [Edge XML]
        self._fill_map = {}
        self._stroke_map = {}

    def fill_index(self, color, alpha=None, unique=False):
        key = (color, None if alpha is None else round(float(alpha), 6))
        if unique or key not in self._fill_map:
            idx = len(self.fills) + 1
            self._fill_map[key] = idx
            self.fills.append((idx, color, key[1]))
        return self._fill_map[key]

    def add_fill_style_xml(self, xmlfrag, unique=False):
        """登记一个任意 XML 片段（如渐变）作为新 FillStyle，返回 index"""
        if not unique and xmlfrag in self._fill_map:
            return self._fill_map[xmlfrag]
        idx = len(self.fills) + 1
        self.fills.append((idx, xmlfrag, None))   # xmlfrag 直接作为子节点
        self._fill_map[xmlfrag] = idx
        return idx

    def stroke_index(self, color, weight, caps=None, joins=None, alpha=None, unique=False):
        key = (color, round(float(weight), 4), caps, joins,
               None if alpha is None else round(float(alpha), 6))
        if unique or key not in self._stroke_map:
            idx = len(self.strokes) + 1
            self._stroke_map[key] = idx
            self.strokes.append((idx,) + key)
        return self._stroke_map[key]

    def add_fill(self, color, edges, alpha=None):
        self.edges.append(
            f'<Edge fillStyle1="{self.fill_index(color, alpha)}" fillStyle0="0" edges="{edges}"/>')

    def add_stroke(self, color, weight, edges, caps=None, joins=None, alpha=None):
        self.edges.append(
            f'<Edge strokeStyle="{self.stroke_index(color, weight, caps, joins, alpha)}" '
            f'fillStyle0="0" fillStyle1="0" edges="{edges}"/>')

    @staticmethod
    def _solid(color, alpha=None):
        a = "" if alpha is None or alpha >= 0.999 else f' alpha="{float(alpha):.4f}"'
        return f'<SolidColor color="{color}"{a}/>'

    def to_xml(self):
        fill_parts = []
        for i, c, alpha in self.fills:
            if isinstance(c, str) and c.startswith("<"):
                fill_parts.append(f'<FillStyle index="{i}">{c}</FillStyle>')
            else:
                fill_parts.append(
                    f'<FillStyle index="{i}">{self._solid(c, alpha)}</FillStyle>')
        fills = "".join(fill_parts) or '<FillStyle index="1"><SolidColor/></FillStyle>'
        strokes = "".join(
            f'<StrokeStyle index="{i}"><SolidStroke scaleMode="normal" weight="{w}"'
            + (f' caps="{caps}"' if caps else "")
            + (f' joins="{joins}"' if joins else "")
            + f'><fill>{self._solid(c, alpha)}</fill></SolidStroke></StrokeStyle>'
            for i, c, w, caps, joins, alpha in self.strokes)
        if not strokes:
            strokes = ('<StrokeStyle index="1"><SolidStroke scaleMode="normal">'
                       '<fill><SolidColor/></fill></SolidStroke></StrokeStyle>')
        return (f'<DOMShape>'
                f'<fills>{fills}</fills>'
                f'<strokes>{strokes}</strokes>'
                f'<edges>{"".join(self.edges)}</edges>'
                f'</DOMShape>')


# ---------------------------------------------------------------- 便捷绘制
class Draw:
    """绘图便捷层：面向 agent 的声明式 API"""

    def __init__(self, shape: ShapeBuilder):
        self.s = shape

    def rect(self, x, y, w, h, color, alpha=None):
        self.s.add_fill(color, rect_edges(x, y, w, h), alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=None):
        self.s.add_fill(color, ellipse_edges(cx, cy, rx, ry), alpha)

    def poly(self, points, color, alpha=None):
        self.s.add_fill(color, poly_edges(points), alpha)

    def band(self, y_top, y_bottom, color, x0=-1000, x1=2000, alpha=None):
        self.s.add_fill(color, band_edges(y_top, y_bottom, x0, x1), alpha)

    def line(self, x1, y1, x2, y2, color, weight=1, caps=None, joins=None, alpha=None):
        a, b, c, d = tw(x1), tw(y1), tw(x2), tw(y2)
        self.s.add_stroke(color, weight, f"!{a} {b}|{c} {d}", caps, joins, alpha)


# ---------------------------------------------------------------- XML 骨架
def frame_xml(elements, index=0, keymode=9728):
    return (f'<DOMFrame index="{index}" keyMode="{keymode}">'
            f'<elements>{elements}</elements></DOMFrame>')


def layer_xml(name, frames_xml, color="#5B00C7", layer_type=None,
              parent_index=None, extra=""):
    attrs = f'name="{name}" color="{color}" autoNamed="false"'
    if layer_type:
        attrs += f' layerType="{layer_type}"'
    if parent_index is not None:
        attrs += f' parentLayerIndex="{parent_index}"'
    if extra:
        attrs += " " + extra
    return (f'<DOMLayer {attrs}>'
            f'<frames>{frames_xml}</frames></DOMLayer>')


def symbol_instance_xml(lib_name, x, y, name=None, sx=1.0, sy=1.0,
                        alpha=None, symbol_type="movie clip", mat=None):
    """元件实例 XML。mat 给定时（Mat 或 6 元组）覆盖 x/y/sx/sy 的矩阵部分，
    tx/ty 仍写入 centerPoint3DX/Y 供 Animate 显示变换中心。"""
    if mat is not None:
        m = mat if hasattr(mat, "to_xfl") else _MatShim(*mat)
        a, b, c, d = m.a, m.b, m.c, m.d
        tx, ty = m.tx, m.ty
        cx, cy = m.tx, m.ty
    else:
        a, b, c, d = sx, 0.0, 0.0, sy
        tx, ty = x, y
        cx, cy = x, y
    nm = f' name="{name}"' if name else ""
    st = f' symbolType="{symbol_type}"'
    color = ""
    if alpha is not None:
        color = f'<color><Color alphaMultiplier="{alpha}"/></color>'
    matrix = (f'<matrix><Matrix a="{a:.6f}" b="{b:.6f}" c="{c:.6f}" d="{d:.6f}" '
              f'tx="{tx}" ty="{ty}"/></matrix>')
    return (f'<DOMSymbolInstance libraryItemName="{lib_name}"{nm}{st} '
            f'centerPoint3DX="{cx}" centerPoint3DY="{cy}">'
            f'{matrix}{color}</DOMSymbolInstance>')


class _MatShim:
    """避免 xflgen 硬依赖 geom（仅当传入 6 元组时使用）"""

    def __init__(self, a, b, c, d, tx, ty):
        self.a, self.b, self.c, self.d, self.tx, self.ty = a, b, c, d, tx, ty


def doc_xml(width, height, fps, bg, layers_xml):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<DOMDocument xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="http://ns.adobe.com/xfl/2008/" width="{width}" height="{height}" frameRate="{fps}" backgroundColor="{bg}" currentTimeline="1" xflVersion="2.971" creatorInfo="an-agent-toolkit" platform="Windows" versionInfo="Generated by an-agent-toolkit" majorVersion="20" buildNumber="17400" nextSceneIdentifier="2" playOptionsPlayLoop="false" playOptionsPlayPages="false" playOptionsPlayFrameActions="false" filetypeGUID="DD0DDBBF-5BEF-45B2-9F24-A3048D2A676F">
     <media/>
     <symbols/>
     <timelines>
          <DOMTimeline name="场景 1">
               <layers>
{layers_xml}
               </layers>
          </DOMTimeline>
     </timelines>
</DOMDocument>
'''


def pack_fla(stage_dir, fla_path, name):
    """把 stage_dir 打包成 .fla（mimetype 必须第一个且 STORED）"""
    import zipfile, shutil
    ps = os.path.join(stage_dir, "PublishSettings.xml")
    if not os.path.exists(ps):
        # 模板优先取仓库内置 assets/PublishSettings.xml（标准 Animate 生成的发布配置），
        # 可用环境变量 AN_TOOLKIT_PS_TEMPLATE 覆盖为自定义模板
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "assets", "PublishSettings.xml")
        if os.environ.get("AN_TOOLKIT_PS_TEMPLATE"):
            src = os.environ["AN_TOOLKIT_PS_TEMPLATE"]
        txt = open(src, "r", encoding="utf-8").read()
        txt = txt.replace("TEMPLATE.swf", name + ".swf").replace("TEMPLATE.html", name + ".html")
        open(ps, "w", encoding="utf-8").write(txt)
    if os.path.exists(fla_path):
        os.remove(fla_path)
    z = zipfile.ZipFile(fla_path, "w", zipfile.ZIP_DEFLATED)
    zi = zipfile.ZipInfo("mimetype"); zi.compress_type = zipfile.ZIP_STORED
    z.writestr(zi, "application/vnd.adobe.xfl")
    for root, dirs, files in os.walk(stage_dir):
        for f in files:
            full = os.path.join(root, f)
            rel = os.path.relpath(full, stage_dir).replace("\\", "/")
            if rel == "mimetype":
                continue
            z.write(full, rel)
    z.close()
    return fla_path


import os
