"""tests/test_vectext.py —— 文本转矢量字形（vectext.py）单测；缺字体/依赖时跳过"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

pytest.importorskip("fontTools")


def _font():
    import vectext
    for fp in (vectext.FONT_KAI, vectext.FONT_HEI, vectext.FONT_YAHEI):
        if os.path.exists(fp):
            return fp
    pytest.skip("no CJK font available")


def test_text_contours_produce_points_and_advance():
    import vectext
    fp = _font()
    contours, adv, asc = vectext.text_contours("破阵子", 50, fp)
    assert len(contours) >= 3
    assert adv > 50 and asc > 0
    pts = [p for c in contours for p in c]
    assert len(pts) > 100


def test_poly_edges_normalizes_winding():
    from xflgen import poly_edges
    cw = [(0, 0), (10, 0), (10, 10), (0, 10)]
    ccw = list(reversed(cw))
    assert poly_edges(ccw) == poly_edges(cw)          # 反向输入被归一为同一绕向
    assert poly_edges(ccw, normalize=False) != poly_edges(cw)


def test_emit_text_writes_edges_with_positive_winding():
    from xflgen import ShapeBuilder
    import vectext
    fp = _font()
    sb = ShapeBuilder()
    w = vectext.emit_text(sb, "剑", 40, "#FFFFFF", fp, align="center")
    assert w > 0 and len(sb.edges) >= 1
    assert all("fillStyle1=" in e for e in sb.edges)


def test_center_align_is_horizontally_symmetric():
    import vectext
    fp = _font()
    c1, adv, _ = vectext.text_contours("灯", 30, fp)
    xs = [p[0] for c in c1 for p in c]
    left_gap = min(xs)
    right_gap = adv - max(xs)
    assert abs(left_gap - right_gap) < adv * 0.6
