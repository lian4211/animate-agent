# -*- coding: utf-8 -*-
"""svgcomp.py —— SVG 场景布尔合成（画家算法压平），产出互不重叠的填充区域

背景：Adobe Animate 导入 XFL 时会把同一 <DOMShape> 里的所有轮廓重新合并求面。
当两个图元的轮廓存在「重叠 / 共线 / 包含」关系（例如整幅底色矩形 + 天空色带 + 海面矩形），
Animate 的面重建会丢失整块填充（实测：整片天空/海面/角色大面积变透明，只剩描边）。
把每个 SVG 图元按 z 序做布尔差集——「本图元 − 之后所有不透明图元的并集」——
得到的区域彼此不相交，Animate 即可稳定还原全部填充，且不会出现同色重叠被打洞的问题。

用法：
    from svgcomp import composite_svg
    svg_text = composite_svg("assets/whale_girl.svg")            # 返回合成后的 SVG 文本
    composite_svg("assets/whale_girl.svg", out_path="comp.svg")  # 另存

依赖：skia-pathops（`pip install skia-pathops`）；缺失时 composite_svg 原样返回源 SVG。
"""
import os
import re

import svg_doc
from svg_doc import load_svg, parse_color, _float, _clamp01


def _has_pathops():
    try:
        import pathops  # noqa: F401
        return True
    except Exception:
        return False


def _item_to_path(item):
    """svg_doc.Item -> pathops.Path（三次贝塞尔精确保留，不预先离散化）"""
    import pathops
    p = pathops.Path()
    for sp in item.pathdata.subpaths:
        p.moveTo(sp.start[0], sp.start[1])
        for s in sp.segs:
            if s[0] == "L":
                p.lineTo(s[1], s[2])
            else:
                p.cubicTo(s[1], s[2], s[3], s[4], s[5], s[6])
        if sp.closed:
            p.close()
    return p


def _path_to_d(path, prec=3):
    """pathops.Path -> SVG path d 字符串。

    直接按 verbs/points 序列化（MOVE/LINE/QUAD/CUBIC/CLOSE）。不要用 path.draw(pen)：
    pathops 的 draw 对以 CUBIC 开头的轮廓不会先回调 moveTo，导致该轮廓被拼进上一个
    轮廓（实测 68 个轮廓只写出 37 个 M，孔洞丢失、区域重叠，Animate 面重建崩掉）。
    """
    import pathops
    fmt = "%%.%df" % prec

    def f(v):
        s = (fmt % v).rstrip("0").rstrip(".")
        return s if s not in ("-0", "") else "0"

    def pt(p):
        return "%s %s" % (f(p[0]), f(p[1]))

    V = pathops.PathVerb
    verbs = list(path.verbs)
    pts = list(path.points)
    out = []
    i = 0
    for v in verbs:
        if v == V.MOVE:
            out.append("M" + pt(pts[i]))
            i += 1
        elif v == V.LINE:
            out.append("L" + pt(pts[i]))
            i += 1
        elif v == V.QUAD:
            out.append("Q%s %s" % (pt(pts[i]), pt(pts[i + 1])))
            i += 2
        elif v == V.CUBIC:
            out.append("C%s %s %s" % (pt(pts[i]), pt(pts[i + 1]), pt(pts[i + 2])))
            i += 3
        elif v == V.CONIC:
            # 兜底：调用方应已 convertConicsToQuads；这里按二次近似
            out.append("Q%s %s" % (pt(pts[i]), pt(pts[i + 1])))
            i += 2
        elif v == V.CLOSE:
            out.append("Z")
        else:
            break
    return "".join(out)


def _fill_info(item):
    """返回 (kind, color, alpha, is_opaque_cover)：
    kind: 'none' | 'solid' | 'url' ；alpha 为 fill-opacity × opacity × 颜色 alpha"""
    st = item.style
    fill = (st.get("fill") or "none").strip()
    if not fill or fill == "none":
        return "none", None, 0.0, False
    op = _clamp01(_float(st.get("opacity"), 1.0))
    fop = _clamp01(_float(st.get("fill-opacity"), 1.0)) * op
    if fill.startswith("url("):
        return "url", fill, fop, False
    color, ca = parse_color(fill)
    if not color:
        return "none", None, 0.0, False
    alpha = fop * ca
    return "solid", color, alpha, alpha >= 0.999


def _stroke_attrs(st):
    stroke = (st.get("stroke") or "none").strip()
    if not stroke or stroke == "none":
        return None
    color, ca = parse_color(stroke)
    if not color:
        return None
    op = _clamp01(_float(st.get("opacity"), 1.0))
    sop = _clamp01(_float(st.get("stroke-opacity"), 1.0)) * op
    alpha = sop * ca
    sw = _float(st.get("stroke-width"), 1.0)
    if sw <= 0:
        return None
    cap = (st.get("stroke-linecap") or "butt").strip().lower()
    join = (st.get("stroke-linejoin") or "miter").strip().lower()
    attrs = ['stroke="%s"' % color, 'stroke-width="%s"' % ("%.3f" % sw).rstrip("0").rstrip(".")]
    if alpha < 0.999:
        attrs.append('stroke-opacity="%.3f"' % alpha)
    if cap in ("round", "square"):
        attrs.append('stroke-linecap="%s"' % cap)
    if join in ("round", "bevel"):
        attrs.append('stroke-linejoin="%s"' % join)
    return " ".join(attrs)


def _stroke_spec(st):
    """解析描边参数 -> dict(color, alpha, width, cap, join, miter) 或 None"""
    stroke = (st.get("stroke") or "none").strip()
    if not stroke or stroke == "none":
        return None
    color, ca = parse_color(stroke)
    if not color:
        return None
    op = _clamp01(_float(st.get("opacity"), 1.0))
    sop = _clamp01(_float(st.get("stroke-opacity"), 1.0)) * op
    alpha = sop * ca
    sw = _float(st.get("stroke-width"), 1.0)
    if sw <= 0:
        return None
    cap = (st.get("stroke-linecap") or "butt").strip().lower()
    join = (st.get("stroke-linejoin") or "miter").strip().lower()
    miter = _float(st.get("stroke-miterlimit"), 4.0)
    return {"color": color, "alpha": alpha, "width": sw,
            "cap": cap, "join": join, "miter": miter}


def _stroke_outline(path, spec):
    """用 pathops 把描边展开成填充轮廓（闭合区域），返回 pathops.Path。
    Animate 的 XFL 导入器会把同 DOMShape 内的描边轮廓当作面切分边界，导致被切开的填充
    全部丢失颜色；把描边转为填充后整张图只剩互不相交的填充区域，可稳定还原。"""
    import pathops
    caps = {"butt": pathops.LineCap.BUTT_CAP, "round": pathops.LineCap.ROUND_CAP,
            "square": pathops.LineCap.SQUARE_CAP}
    joins = {"miter": pathops.LineJoin.MITER_JOIN, "round": pathops.LineJoin.ROUND_JOIN,
             "bevel": pathops.LineJoin.BEVEL_JOIN}
    p = pathops.Path(path)
    p.stroke(spec["width"], caps.get(spec["cap"], pathops.LineCap.BUTT_CAP),
             joins.get(spec["join"], pathops.LineJoin.MITER_JOIN), spec["miter"])
    # 圆角/圆帽会产生 CONIC 段，布尔运算不支持，先转二次贝塞尔（误差 0.1px）
    p.convertConicsToQuads(0.1)
    return p


def _shrink(path, d):
    """把路径向内缩 d 像素（减去边界两侧各 d 的描边带）。用于给相邻区域留出极小间隙：
    实测 Animate 的 XFL 导入器在相邻轮廓共边（零间隙贴合）时面重建会失败并丢填充，
    留 0.15px 左右的间隙即可稳定还原（间隙远小于 1px，抗锯齿下几乎不可见）。"""
    import pathops
    if d <= 0:
        return path
    try:
        band = pathops.Path(path)
        band.stroke(2.0 * d, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4.0)
        band.convertConicsToQuads(0.1)
        out = pathops.op(path, band, pathops.PathOp.DIFFERENCE)
        return out if out is not None else path
    except Exception:
        return path


def _dilate(path, d):
    """把路径向外扩 d 像素（描边带 ∪ 原路径）。用于让相邻区域略微重叠、避免共边。"""
    import pathops
    if d <= 0:
        return path
    try:
        band = pathops.Path(path)
        band.stroke(2.0 * d, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4.0)
        band.convertConicsToQuads(0.1)   # 圆角产生 CONIC，布尔运算前先转二次贝塞尔
        out = pathops.op(path, band, pathops.PathOp.UNION)
        return out if out is not None else path
    except Exception:
        return path


def _paint_layers(part, stroke_to_fill=True):
    """把分件图元按绘制顺序展开为「绘制层」列表。

    每个 SVG 图元按 SVG 语义先画填充、再画描边：
      - 填充层：path = 图元路径，颜色/透明度来自 fill；
      - 描边层：stroke_to_fill=True 时 path = 描边展开轮廓（填充层，颜色为描边色），
                False 时保留为描边元素（不参与覆盖计算）。
    返回 [{path, color, alpha, opaque, as_stroke, stroke_attrs}, ...]
    """
    layers = []
    for it in part.items:
        st = it.style
        p = _item_to_path(it)
        kind, color, alpha, opaque = _fill_info(it)
        if kind != "none":
            layers.append({"path": p, "color": color, "alpha": alpha, "opaque": opaque,
                           "as_stroke": False, "stroke_attrs": None})
        spec = _stroke_spec(st)
        if spec:
            if stroke_to_fill:
                try:
                    outline = _stroke_outline(p, spec)
                except Exception:
                    outline = None
                if outline is not None:
                    layers.append({"path": outline, "color": spec["color"],
                                   "alpha": spec["alpha"], "opaque": spec["alpha"] >= 0.999,
                                   "as_stroke": False, "stroke_attrs": None})
                    continue
            layers.append({"path": p, "color": None, "alpha": 0.0, "opaque": False,
                           "as_stroke": True, "stroke_attrs": _stroke_attrs(st)})
    return layers


def _hex_to_rgb(c):
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _blend_hex(top, bottom, alpha):
    """top 颜色以 alpha 叠在 bottom 上后的不透明混合色（#RRGGBB）"""
    tr, tg, tb = _hex_to_rgb(top)
    br, bg, bb = _hex_to_rgb(bottom)
    r = int(round(alpha * tr + (1.0 - alpha) * br))
    g = int(round(alpha * tg + (1.0 - alpha) * bg))
    b = int(round(alpha * tb + (1.0 - alpha) * bb))
    return "#%02X%02X%02X" % (r, g, b)


def _flatten_translucent(layers, min_frac=0.6):
    """把半透明层与正下方可见底色预混合成不透明色。

    半透明层若不参与遮挡，下层区域会保留在它下面形成「区域重叠」，而 Animate 导入
    重叠轮廓时会丢面。这里找半透明层正下方（z 序最近、重叠面积占该层 60% 以上）的
    不透明层颜色做 alpha 混合，把该层改为不透明后参与遮挡；找不到明确底色则保持原样。
    """
    import pathops
    for k, ly in enumerate(layers):
        if ly["as_stroke"] or ly["opaque"] or ly["alpha"] >= 0.999 or not ly["color"]:
            continue
        if ly["color"].startswith("url("):
            continue
        area_k = ly["path"].area
        if area_k <= 1e-6:
            continue
        under = None
        for j in range(k - 1, -1, -1):
            lj = layers[j]
            if lj["as_stroke"] or not lj["opaque"] or not lj["color"] or lj["color"].startswith("url("):
                continue
            try:
                inter = pathops.op(ly["path"], lj["path"], pathops.PathOp.INTERSECTION)
            except Exception:
                inter = None
            if inter is not None and inter.area >= min_frac * area_k:
                under = lj["color"]
                break
        if under:
            ly["color"] = _blend_hex(ly["color"], under, ly["alpha"])
            ly["alpha"] = 1.0
            ly["opaque"] = True


def _rect_path(x, y, w, h):
    """矩形 pathops.Path（顺时针，闭合）"""
    import pathops
    p = pathops.Path()
    p.moveTo(x, y)
    p.lineTo(x + w, y)
    p.lineTo(x + w, y + h)
    p.lineTo(x, y + h)
    p.close()
    return p


def _clip_to_viewport(layers, viewport):
    """把所有绘制层裁剪到 SVG viewBox 内（画布外的部分不可见）。

    这同时修正了半透明层的覆盖判定：例如一个超出画布下半部的半透明椭圆，未裁剪时
    只有约 50% 面积落在底色矩形内，预混合阈值判定失败、保持 fill-opacity，就会与下层
    底色区域重叠导致 Animate 丢面；裁剪后它在画布内 100% 被底色覆盖，可正确混合。
    """
    import pathops
    if not viewport:
        return
    x, y, w, h = viewport
    rect = _rect_path(x, y, w, h)
    for ly in layers:
        if ly["as_stroke"]:
            continue
        try:
            r = pathops.op(ly["path"], rect, pathops.PathOp.INTERSECTION)
        except Exception:
            r = None
        if r is not None:
            ly["path"] = r


def _drop_tiny_contours(path, min_area=0.05):
    """去掉面积小于 min_area（px²）的碎轮廓。

    布尔差集与 gap 内缩会在交叉点/极窄缝隙处留下 0.8×0.8px 左右的退化小菱形
    （面积约 0.02px²），肉眼不可见，但会让 Animate 的面重建失败并丢掉同一路径里
    的大块区域。过滤后几何更干净。
    """
    import pathops
    if min_area <= 0:
        return path
    try:
        contours = list(path.contours)
    except Exception:
        return path
    if len(contours) <= 1:
        return path
    kept = [c for c in contours if abs(c.area) >= min_area]
    if len(kept) == len(contours):
        return path
    if not kept:
        return pathops.Path()
    out = pathops.Path()
    pen = out.getPen()
    for c in kept:
        c.draw(pen)
    return out


def composite_part(part, prec=3, overlap=0.0, stroke_to_fill=True, gap=0.15, viewport=None,
                   min_contour_area=0.05, disjoint=False):
    """把一个分件的图元列表按画家算法压平，返回 SVG 片段字符串（<path> 序列）。

    所有填充与描边都展开为绘制层，每层区域 = 本层路径 − 之后所有不透明层的并集，
    再向内缩 gap 像素，使输出的填充区域彼此既不相交也不共边——实测 Animate 的 XFL
    导入器在轮廓重叠或共边时面重建会失败并丢失整块填充。
    stroke_to_fill：True（默认）把描边展开为填充轮廓——实测 Animate 会把同一 DOMShape
    里的描边轮廓当作面切分边界，被切开的填充会整块丢失颜色，展开后仅剩纯填充区域最稳定。
    gap：区域向内缩的像素数（默认 0.15px），避免相邻区域共边；0 表示贴合（Animate 会丢面）。
    overlap：差集区域向外扩张的像素数（默认 0）。>0 会让区域互相重叠，Animate 会丢面，
    仅作为实验开关保留。
    viewport：(x, y, w, h) 画布范围；给定后所有层先裁剪到画布内。
    disjoint：输入图元已经互不重叠（例如 vtracer 的 cutout 模式输出，上千条路径时
    逐个求覆盖并集是 O(n²) 级开销），跳过覆盖并集/差集，只做内缩与碎轮廓过滤。
    """
    import pathops
    layers = _paint_layers(part, stroke_to_fill=stroke_to_fill)
    if viewport:
        _clip_to_viewport(layers, viewport)
    _flatten_translucent(layers)
    n = len(layers)
    # 后缀不透明覆盖并集：covers[k] = union(layers[j].path for j>k if opaque)
    cover = None
    covers = [None] * n
    if not disjoint:
        for k in range(n - 1, -1, -1):
            covers[k] = cover
            if layers[k]["opaque"] and not layers[k]["as_stroke"]:
                p = layers[k]["path"]
                if cover is None:
                    cover = p
                else:
                    u = pathops.op(cover, p, pathops.PathOp.UNION)
                    if u is not None:
                        cover = u
    out = []
    for k, ly in enumerate(layers):
        if ly["as_stroke"]:
            sa = ly["stroke_attrs"]
            d = _path_to_d(ly["path"], prec)
            if sa and d:
                out.append('<path d="%s" fill="none" %s/>' % (d, sa))
            continue
        region = ly["path"]
        cov = covers[k]
        if cov is not None:
            try:
                r = pathops.op(region, cov, pathops.PathOp.DIFFERENCE)
            except Exception:
                r = region
            if r is not None:
                region = r
        if overlap and cov is not None:
            region = _dilate(region, overlap)
        if gap:
            region = _shrink(region, gap)
        try:
            region.convertConicsToQuads(0.1)
        except Exception:
            pass
        region = _drop_tiny_contours(region, min_contour_area)
        d = _path_to_d(region, prec)
        if not d:
            continue
        fa = 'fill="%s"' % ly["color"]
        if ly["alpha"] < 0.999:
            fa += ' fill-opacity="%.3f"' % ly["alpha"]
        # 差集结果可能有孔洞：统一 evenodd
        out.append('<path d="%s" %s fill-rule="evenodd"/>' % (d, fa))
    return "\n".join(out)


def composite_svg(svg_path, out_path=None, prec=3, parts=None, overlap=0.0,
                  stroke_to_fill=True, gap=0.15, disjoint=False):
    """读取 SVG，按分件做布尔合成，返回（并可选写出）合成后的 SVG 文本。
    parts：只合成指定分件名（None=全部）；stroke_to_fill：描边是否展开为填充轮廓；
    gap：区域间保留的最小间隙（px）；disjoint：输入图元已互不重叠（跳过覆盖并集）。"""
    if not _has_pathops():
        txt = open(svg_path, encoding="utf-8").read()
        if out_path:
            open(out_path, "w", encoding="utf-8").write(txt)
        return txt
    doc = load_svg(svg_path, keep_1to1=True)
    w = doc.width or 0
    h = doc.height or 0
    viewport = (0.0, 0.0, w, h)
    vb_txt = None
    try:
        import xml.etree.ElementTree as ET
        root = ET.parse(svg_path).getroot()
        vb = root.get("viewBox")
        if vb:
            v = [float(x) for x in re.split(r"[ ,]+", vb.strip()) if x]
            if len(v) == 4 and v[2] > 0 and v[3] > 0:
                viewport = (v[0], v[1], v[2], v[3])
                vb_txt = "%g %g %g %g" % (v[0], v[1], v[2], v[3])
    except Exception:
        pass
    parts_xml = []
    want = set(parts) if parts else None
    for part in doc.parts:
        if want is not None and part.name not in want:
            continue
        body = composite_part(part, prec, overlap=overlap, stroke_to_fill=stroke_to_fill,
                              gap=gap, viewport=viewport, disjoint=disjoint)
        parts_xml.append('<g id="%s">\n%s\n</g>' % (part.name, body))
    txt = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="%s" width="%s" height="%s">\n%s\n</svg>\n'
           % (vb_txt or ("0 0 %g %g" % (w, h)), ("%g" % w), ("%g" % h), "\n".join(parts_xml)))
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(txt)
    return txt


def composite_stats(svg_path):
    """对比合成前后的图元/轮廓数量，便于检查。"""
    doc = load_svg(svg_path, keep_1to1=True)
    n_items = sum(len(p.items) for p in doc.parts)
    n_sub = sum(len(it.pathdata.subpaths) for p in doc.parts for it in p.items)
    txt = composite_svg(svg_path)
    return {"parts": [p.name for p in doc.parts], "items": n_items, "subpaths": n_sub,
            "composite_paths": txt.count("<path"), "composite_bytes": len(txt)}


if __name__ == "__main__":
    import sys
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + "_comp.svg"
    composite_svg(src, dst)
    print("wrote", dst, os.path.getsize(dst), "bytes", composite_stats(src))
