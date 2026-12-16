"""tests/test_svg.py —— SVG 解析 / 变换 / 样式 / 分组 / 孔洞 单测（纯 Python）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from geom import Mat
from svg2xfl import parse_path, ops_to_pathdata, parse_transform, SubPath, PathData
from svg_doc import (load_svg, emit_item, transcribe, parse_color, grad_xml, parse_gradients)
from xflgen import ShapeBuilder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(ROOT, "probe", "test_svg")


def write_svg(name, body, vb="0 0 200 200", extra=""):
    os.makedirs(TMP, exist_ok=True)
    p = os.path.join(TMP, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" {extra}>{body}</svg>')
    return p


# ---------------------------------------------------------------- transform
def test_parse_transform_translate_scale():
    m = parse_transform("translate(10 20) scale(2)")
    # 先缩放再平移：点 (3,4) -> (6,8) -> (16,28)
    assert m.apply((3, 4)) == pytest.approx((16, 28))


def test_parse_transform_rotate_about_point():
    m = parse_transform("rotate(90 50 60)")
    assert m.apply((60, 60)) == pytest.approx((50, 70))


def test_parse_transform_matrix_and_skew():
    m = parse_transform("matrix(1 0 0 1 5 6)")
    assert m.apply((1, 2)) == pytest.approx((6, 8))
    s = parse_transform("skewX(45)")
    assert s.apply((0, 10)) == pytest.approx((10, 10))


# ---------------------------------------------------------------- pathdata
def test_ops_to_pathdata_keeps_cubics():
    ops = parse_path("M 0 0 C 10 0 20 10 20 20 Z")
    pd = ops_to_pathdata(ops)
    assert len(pd.subpaths) == 1
    sp = pd.subpaths[0]
    assert sp.closed
    assert sp.segs[0][0] == "C"
    # 三次曲线端点精确保留
    assert sp.segs[0][-2:] == (20, 20)
    # bbox 覆盖到控制点范围之外的实际曲线
    bx, by, bw, bh = pd.bbox()
    assert bx == pytest.approx(0, abs=1e-6)
    assert by == pytest.approx(0, abs=1e-6)
    assert bw == pytest.approx(20, abs=0.1)
    assert bh == pytest.approx(20, abs=0.1)


def test_subpath_transform_and_reverse():
    sp = SubPath((0, 0), [("L", 10, 0), ("C", 20, 0, 20, 10, 10, 10)], closed=True)
    m = Mat.translate(5, 5) @ Mat.scale(2)
    t = sp.transform(m)
    assert t.start == pytest.approx((5, 5))
    assert t.segs[0] == ("L", 25, 5)
    assert t.segs[1][-2:] == pytest.approx((25, 25))
    rev = sp.reversed()
    assert rev.start == pytest.approx((10, 10))
    # 反向后再反向应回到等价路径
    assert rev.reversed().segs[-1][-2:] == pytest.approx((10, 10))


def test_to_edge_closes_and_uses_twips():
    sp = SubPath((0, 0), [("L", 10, 0), ("L", 10, 10)], closed=True)
    e = sp.to_edge()
    assert e.startswith("!0 0")
    assert "|200 0" in e
    assert e.endswith("|0 0")


def test_subpath_to_edge_tolerance_changes_segments():
    sp = SubPath((0, 0), [("C", 0, 100, 100, 100, 100, 0)], closed=False)
    coarse = sp.to_edge(tol=5.0).count("[")
    fine = sp.to_edge(tol=0.02).count("[")
    assert fine >= coarse


# ---------------------------------------------------------------- 样式解析
def test_parse_color():
    assert parse_color("#abc") == ("#AABBCC", 1.0)
    assert parse_color("#ff0000") == ("#FF0000", 1.0)
    c, a = parse_color("rgba(255, 0, 0, 0.5)")
    assert c == "#FF0000" and a == pytest.approx(0.5)
    assert parse_color("none") == (None, 0.0)
    assert parse_color("red") == ("#FF0000", 1.0)
    c, a = parse_color("#FF000080")
    assert c == "#FF0000" and a == pytest.approx(128 / 255, abs=1e-3)


def test_stroke_and_alpha_emitted_into_shapebuilder():
    p = write_svg("stroke.svg", """
      <g id="arm">
        <path d="M 20 20 L 100 20" fill="none" stroke="#FF0000" stroke-width="6"
              stroke-linecap="round" stroke-linejoin="round" stroke-opacity="0.5"/>
      </g>""")
    doc = load_svg(p, keep_1to1=True)
    part = doc.part("arm")
    sb = ShapeBuilder()
    emit_item(sb, part.items[0], doc.grads)
    xml = sb.to_xml()
    assert 'weight="6.0"' in xml
    assert 'caps="round"' in xml
    assert 'joins="round"' in xml
    assert 'color="#FF0000" alpha="0.5000"' in xml
    assert "<DOMShape>" in xml


def test_fill_alpha_and_opacity_multiply():
    p = write_svg("alpha.svg", """
      <g id="g1" opacity="0.5">
        <rect x="10" y="10" width="40" height="40" fill="#00FF00" fill-opacity="0.5"/>
      </g>""")
    doc = load_svg(p, keep_1to1=True)
    sb = ShapeBuilder()
    emit_item(sb, doc.part("g1").items[0], doc.grads)
    assert 'alpha="0.2500"' in sb.to_xml()


def test_transform_applied_to_geometry():
    p = write_svg("tf.svg", """
      <g id="g" transform="translate(50 0) scale(2)">
        <rect x="0" y="0" width="10" height="10" fill="#000000"/>
      </g>""")
    doc = load_svg(p, keep_1to1=True)
    it = doc.part("g").items[0]
    # rect(0,0,10,10) -> scale2 -> (0..20) -> translate 50 -> (50..70)
    assert it.bbox() == pytest.approx((50, 0, 20, 20))


def test_evenodd_vs_nonzero_fill_index():
    d = "M 0 0 H 100 V 100 H 0 Z M 25 25 H 75 V 75 H 25 Z"
    p1 = write_svg("eo.svg", f'<g id="p"><path d="{d}" fill="#FF0000" fill-rule="evenodd"/></g>')
    doc = load_svg(p1, keep_1to1=True)
    sb = ShapeBuilder()
    emit_item(sb, doc.part("p").items[0], doc.grads)
    # evenodd：两个子路径共享同一 fillStyle（Animate 原生成孔）
    edges = [e for e in sb.edges if "fillStyle1" in e]
    assert len(edges) == 2
    assert 'fillStyle1="1"' in edges[0] and 'fillStyle1="1"' in edges[1]
    assert len(sb.fills) == 1

    p2 = write_svg("nz.svg", f'<g id="p"><path d="{d}" fill="#FF0000" fill-rule="nonzero"/></g>')
    doc2 = load_svg(p2, keep_1to1=True)
    sb2 = ShapeBuilder()
    emit_item(sb2, doc2.part("p").items[0], doc2.grads)
    edges2 = [e for e in sb2.edges if "fillStyle1" in e]
    # nonzero：每个子路径独立 fillStyle，避免同色重叠被打洞
    assert 'fillStyle1="1"' in edges2[0] and 'fillStyle1="2"' in edges2[1]
    assert len(sb2.fills) == 2


def test_groups_split_into_parts():
    p = write_svg("groups.svg", """
      <g id="body"><circle cx="100" cy="100" r="40" fill="#336699"/></g>
      <g data-layer="head"><circle cx="100" cy="50" r="20" fill="#FFCC00"/></g>""")
    doc = load_svg(p, keep_1to1=True)
    assert [pt.name for pt in doc.parts] == ["body", "head"]
    assert len(doc.part("head").items) == 1


def test_transcribe_legacy_signature():
    p = write_svg("legacy.svg", '<rect x="10" y="10" width="50" height="30" fill="#123456"/>',
                  vb="0 0 100 100")
    sb = ShapeBuilder()
    tr = transcribe(p, 200, 200, sb)
    assert tr.doc is not None
    # viewBox 100x100 -> 舞台 200x200，缩放 2 倍，居中无偏移：rect(10,10,50,30) -> (20,20,100,60)
    assert '!400 400' in "".join(sb.edges)


def test_linear_gradient_xml():
    p = write_svg("grad.svg", """
      <defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="#FF0000"/><stop offset="1" stop-color="#0000FF"/>
      </linearGradient></defs>
      <g id="g"><rect x="0" y="0" width="100" height="50" fill="url(#lg)"/></g>""")
    doc = load_svg(p, keep_1to1=True)
    sb = ShapeBuilder()
    emit_item(sb, doc.part("g").items[0], doc.grads)
    xml = sb.to_xml()
    assert "<LinearGradient>" in xml and "GradientEntry" in xml
    assert "#FF0000" in xml and "#0000FF" in xml


def test_rounded_rect_supported():
    p = write_svg("rrect.svg", '<g id="g"><rect x="0" y="0" width="100" height="60" rx="10" fill="#00AA00"/></g>')
    doc = load_svg(p, keep_1to1=True)
    it = doc.part("g").items[0]
    assert len(it.pathdata.subpaths) == 1
    assert len(it.pathdata.subpaths[0].segs) >= 8
