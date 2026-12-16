"""tests/test_svgcomp.py —— 画家算法布尔合成 svgcomp 单测（纯 Python，需 skia-pathops）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

pathops = pytest.importorskip("pathops")

import svgcomp
import svg_doc
from xflgen import ShapeBuilder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(ROOT, "probe", "test_svgcomp")


def write_svg(name, body, vb="0 0 200 200"):
    os.makedirs(TMP, exist_ok=True)
    p = os.path.join(TMP, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}">{body}</svg>')
    return p


def parse_items(svg_text, name="_comp.svg"):
    p = os.path.join(TMP, name)
    os.makedirs(TMP, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(svg_text)
    return svg_doc.load_svg(p, keep_1to1=True).parts[0].items


def item_path(it):
    return svgcomp._item_to_path(it)


def inter_area(a, b):
    r = pathops.op(a, b, pathops.PathOp.INTERSECTION)
    return r.area if r is not None else 0.0


# ---------------------------------------------------------------- 描边展开为填充
def test_stroke_expanded_to_fill():
    """描边被展开成填充轮廓：输出不含 stroke 属性，颜色为描边色，面积近似 长×宽"""
    svg = write_svg("stroke.svg",
                    '<g id="p"><path d="M 20 100 L 180 100" fill="none" stroke="#FF0000" '
                    'stroke-width="10" stroke-linecap="butt"/></g>')
    txt = svgcomp.composite_svg(svg, gap=0.0)
    assert 'stroke="' not in txt and 'fill="none"' not in txt
    assert '#FF0000' in txt
    items = parse_items(txt)
    assert len(items) == 1
    # 160x10 的矩形带（butt 端帽），允许圆弧/取整误差
    assert item_path(items[0]).area == pytest.approx(1600, rel=0.03)


def test_stroke_and_fill_same_item_two_layers():
    """同一图元先填充后描边：输出两条路径，描边层面积小于填充层"""
    svg = write_svg("both.svg",
                    '<g id="p"><rect x="40" y="40" width="120" height="120" fill="#00FF00" '
                    'stroke="#000000" stroke-width="8"/></g>')
    txt = svgcomp.composite_svg(svg, gap=0.0)
    items = parse_items(txt)
    assert len(items) == 2
    fills = [it for it in items if it.style.get("fill") == "#00FF00"]
    strokes = [it for it in items if it.style.get("fill") == "#000000"]
    assert len(fills) == 1 and len(strokes) == 1
    # 填充被描边环切开后，两者面积之和 = 描边外沿矩形 (120+8)^2 = 16384
    total = item_path(fills[0]).area + item_path(strokes[0]).area
    assert total == pytest.approx(128 * 128, rel=0.03)


# ---------------------------------------------------------------- 画家算法：互不相交
def test_overlapping_rects_disjoint_output():
    """后画矩形覆盖先画矩形：输出区域互不相交，且总面积等于后者（完全遮挡）"""
    svg = write_svg("overlap.svg",
                    '<g id="p">'
                    '<rect x="20" y="20" width="100" height="100" fill="#FF0000"/>'
                    '<rect x="70" y="70" width="100" height="100" fill="#0000FF"/>'
                    '</g>')
    txt = svgcomp.composite_svg(svg, gap=0.0)
    items = parse_items(txt)
    assert len(items) == 2
    p0, p1 = item_path(items[0]), item_path(items[1])
    assert inter_area(p0, p1) < 1e-3
    assert p0.area == pytest.approx(10000 - 50 * 50, rel=0.02)   # 被覆盖的 50x50 角被挖掉
    assert p1.area == pytest.approx(10000, rel=0.02)


def test_same_color_overlap_keeps_full_union():
    """同色重叠图形：差集后仍是不重叠的两块，合起来覆盖并集"""
    svg = write_svg("same.svg",
                    '<g id="p">'
                    '<rect x="20" y="20" width="80" height="80" fill="#123456"/>'
                    '<rect x="60" y="20" width="80" height="80" fill="#123456"/>'
                    '</g>')
    txt = svgcomp.composite_svg(svg, gap=0.0)
    items = parse_items(txt)
    assert len(items) == 2
    p0, p1 = item_path(items[0]), item_path(items[1])
    assert inter_area(p0, p1) < 1e-3
    assert p0.area + p1.area == pytest.approx(120 * 80, rel=0.02)


def test_gap_shrinks_regions_and_separates_edges():
    """gap>0：相邻区域之间留出间隙，不再共边；面积略小于 gap=0"""
    svg = write_svg("gap.svg",
                    '<g id="p">'
                    '<rect x="20" y="20" width="80" height="160" fill="#AA0000"/>'
                    '<rect x="100" y="20" width="80" height="160" fill="#00AA00"/>'
                    '</g>')
    tight = parse_items(svgcomp.composite_svg(svg, gap=0.0), "_tight.svg")
    gapped = parse_items(svgcomp.composite_svg(svg, gap=0.2), "_gap.svg")
    a0, a1 = (item_path(it) for it in gapped)
    assert a0.area < item_path(tight[0]).area
    assert a0.area == pytest.approx(79.8 * 159.6, rel=0.03)
    # 间隙 0.4px 左右：两区域不相交
    assert inter_area(a0, a1) == pytest.approx(0.0, abs=1e-3)


# ---------------------------------------------------------------- 半透明层预混合
def test_translucent_layer_blended_opaque():
    """半透明描边叠在填充上：与底色混合成不透明色，且下层被挖空（不重叠）"""
    svg = write_svg("trans.svg",
                    '<g id="p">'
                    '<rect x="20" y="20" width="160" height="160" fill="#000000"/>'
                    '<path d="M 40 100 L 160 100" fill="none" stroke="#FFFFFF" '
                    'stroke-width="20" stroke-opacity="0.5" stroke-linecap="butt"/>'
                    '</g>')
    txt = svgcomp.composite_svg(svg, gap=0.0)
    assert "fill-opacity" not in txt
    items = parse_items(txt)
    assert len(items) == 2
    # 白 50% 叠黑 = #808080 左右
    c = items[1].style.get("fill").upper()
    r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    assert abs(r - 128) <= 2 and abs(g - 128) <= 2 and abs(b - 128) <= 2
    assert inter_area(item_path(items[0]), item_path(items[1])) < 1e-3


# ---------------------------------------------------------------- 分件过滤 / 统计
def test_composite_svg_parts_filter_and_stats():
    svg = write_svg("parts.svg",
                    '<g id="a"><rect x="10" y="10" width="40" height="40" fill="#111111"/></g>'
                    '<g id="b"><rect x="60" y="10" width="40" height="40" fill="#222222"/></g>')
    txt = svgcomp.composite_svg(svg, parts=["b"])
    assert 'id="b"' in txt and 'id="a"' not in txt
    assert "#222222" in txt and "#111111" not in txt
    stats = svgcomp.composite_stats(svg)
    assert stats["parts"] == ["a", "b"]
    assert stats["items"] == 2
    assert stats["composite_paths"] == 2


def test_composite_svg_without_pathops_falls_back(monkeypatch):
    """缺 skia-pathops 时原样返回源 SVG"""
    svg = write_svg("fallback.svg",
                    '<g id="a"><rect x="10" y="10" width="40" height="40" fill="#111111"/></g>')
    monkeypatch.setattr(svgcomp, "_has_pathops", lambda: False)
    txt = svgcomp.composite_svg(svg)
    assert txt == open(svg, encoding="utf-8").read()


# ---------------------------------------------------------------- 轮廓序列化 / 画布裁剪 / 碎轮廓
def test_path_to_d_keeps_all_contours_with_cubics():
    """多条轮廓（含 CUBIC 开头）序列化后每条都有自己的 M（回归：path.draw 漏 moveTo）"""
    p = pathops.Path()
    p.moveTo(0, 0)
    p.cubicTo(10, 0, 10, 10, 0, 10)
    p.close()
    p.moveTo(20, 20)
    p.lineTo(30, 20)
    p.lineTo(30, 30)
    p.close()
    d = svgcomp._path_to_d(p, 3)
    assert d.count("M") == 2 and d.count("Z") == 2
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
           '<g id="p"><path d="%s" fill="#000000"/></g></svg>' % d)
    items = parse_items(svg, "_d.svg")
    assert len(items[0].pathdata.subpaths) == 2


def test_viewport_clip_blends_partially_offscreen_translucent():
    """一半在画布外的半透明椭圆：裁剪到画布后 100% 被底色覆盖，应预混合为不透明"""
    svg = write_svg("vb.svg",
                    '<g id="p"><rect x="0" y="0" width="200" height="100" fill="#000000"/>'
                    '<ellipse cx="100" cy="100" rx="60" ry="30" fill="#FFFFFF" '
                    'fill-opacity="0.5"/></g>',
                    vb="0 0 200 100")
    txt = svgcomp.composite_svg(svg, gap=0.0)
    assert "fill-opacity" not in txt
    items = parse_items(txt, "_vb.svg")
    assert len(items) == 2
    c = items[1].style.get("fill").upper()
    r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    assert abs(r - 128) <= 2 and abs(g - 128) <= 2 and abs(b - 128) <= 2
    # 椭圆被裁到画布内：面积约为半椭圆 (π*60*30/2 ≈ 2827)
    assert item_path(items[1]).area == pytest.approx(2827, rel=0.05)


def test_drop_tiny_contours():
    """面积小于阈值的碎轮廓被去掉，正常轮廓保留"""
    p = pathops.Path()
    p.moveTo(0, 0)
    p.lineTo(100, 0)
    p.lineTo(100, 100)
    p.lineTo(0, 100)
    p.close()
    p.moveTo(10, 10)
    p.lineTo(10.1, 10)
    p.lineTo(10.1, 10.1)
    p.close()
    q = svgcomp._drop_tiny_contours(p, 0.05)
    assert len(list(q.contours)) == 1
    assert q.area == pytest.approx(10000, abs=1e-3)
    assert len(list(svgcomp._drop_tiny_contours(p, 0.0).contours)) == 2


# ---------------------------------------------------------------- XFL 输出健全性
def test_composite_output_emits_valid_xfl_edges():
    """合成结果经 emit_item 写入 XFL：每轮廓闭合、正绕向、无零长度线、全为 fillStyle1"""
    svg = write_svg("xfl.svg",
                    '<g id="p">'
                    '<rect x="20" y="20" width="100" height="100" fill="#FF0000"/>'
                    '<circle cx="110" cy="110" r="60" fill="#00FF00" stroke="#0000FF" stroke-width="6"/>'
                    '</g>')
    txt = svgcomp.composite_svg(svg, gap=0.15)
    items = parse_items(txt)
    sb = ShapeBuilder()
    for it in items:
        svg_doc.emit_item(sb, it, {}, tol=0.05)
    assert all("strokeStyle" not in e for e in sb.edges)
    import re
    for e in sb.edges:
        s = re.search(r'edges="([^"]*)"', e).group(1)
        assert "|0 0" not in s
        # 末点回到起点（闭合）：| 与 ! 的坐标即端点，[ 的后两个数为端点
        nums = re.findall(r'([!\|\[])((?:\s*-?\d+)+)', s)
        first = nums[0][1].split()
        assert nums[-1][1].split()[-2:] == first
        # 不存在与上一锚点重合的零长度直线
        prev = first
        for cmd, val in nums[1:]:
            pts = val.split()
            if cmd == "|":
                assert pts != prev
            prev = pts[-2:] if cmd == "[" else pts
