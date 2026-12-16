"""tests/test_morph.py —— 轮廓重采样 / 对齐 / 插值 / 烘焙 单测（纯 Python）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from morph import (ContourMorph, resample_closed, align_closed, polygon_area,
                   morph_points, bake_morph)
from anbuild import Doc

SQUARE = [(0, 0), (100, 0), (100, 100), (0, 100)]
BIG = [(-50, -50), (150, -50), (150, 150), (-50, 150)]


def test_polygon_area_sign():
    assert polygon_area(SQUARE) == pytest.approx(10000)       # 屏幕坐标顺时针为正
    assert polygon_area(list(reversed(SQUARE))) == pytest.approx(-10000)


def test_resample_closed_equal_spacing():
    pts = resample_closed(SQUARE, 40)
    assert len(pts) == 40
    # 每条边 100px，周长 400 -> 相邻采样点间距 10px
    d = [((pts[(i + 1) % 40][0] - pts[i][0]) ** 2 + (pts[(i + 1) % 40][1] - pts[i][1]) ** 2) ** 0.5
         for i in range(40)]
    assert max(d) == pytest.approx(10, abs=0.5)
    assert min(d) == pytest.approx(10, abs=0.5)
    # 面积近似保持
    assert polygon_area(pts) == pytest.approx(10000, rel=0.02)


def test_resample_accepts_closed_with_duplicate_end():
    pts = resample_closed(SQUARE + [(0, 0)], 16)
    assert len(pts) == 16
    assert polygon_area(pts) == pytest.approx(10000, rel=0.05)


def test_align_closed_handles_reversed_and_rotated():
    a = resample_closed(SQUARE, 32)
    b = resample_closed(SQUARE, 32)
    # 反转并循环移位
    b_bad = list(reversed(b))
    b_bad = b_bad[7:] + b_bad[:7]
    aligned = align_closed(a, b_bad)
    cost = sum((a[i][0] - aligned[i][0]) ** 2 + (a[i][1] - aligned[i][1]) ** 2 for i in range(32))
    assert cost == pytest.approx(0, abs=1e-6)


def test_morph_points_midpoint():
    pts = morph_points(SQUARE, BIG, 0.5, n=64)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    # 中点应为 (-25,-25)-(125,125) 的正方形
    assert min(xs) == pytest.approx(-25, abs=0.5)
    assert max(xs) == pytest.approx(125, abs=0.5)
    assert min(ys) == pytest.approx(-25, abs=0.5)
    assert max(ys) == pytest.approx(125, abs=0.5)


def test_contour_morph_endpoints():
    m = ContourMorph(SQUARE, BIG, n=48)
    p0 = m.points_at(0)
    p1 = m.points_at(1)
    assert min(p[0] for p in p0) == pytest.approx(0, abs=0.5)
    assert max(p[0] for p in p0) == pytest.approx(100, abs=0.5)
    assert min(p[0] for p in p1) == pytest.approx(-50, abs=0.5)
    assert max(p[0] for p in p1) == pytest.approx(150, abs=0.5)
    sp = m.at(0.5)
    assert sp.closed and len(sp.segs) == 47


def test_bake_morph_writes_shape_per_frame():
    doc = Doc()
    doc.layer("m")
    n = bake_morph(doc, "m", SQUARE, BIG, 1, 12, "#FF0000", easing="linear")
    assert n == 12
    idxs = sorted(e[0] for e in doc.layer_frames["m"])
    assert idxs == list(range(12))
    xml0 = doc.layer_frames["m"][0][1]
    xml11 = doc.layer_frames["m"][-1][1]
    assert "<DOMShape>" in xml0 and "<DOMShape>" in xml11
    assert xml0 != xml11
