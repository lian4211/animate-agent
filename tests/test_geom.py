"""tests/test_geom.py —— Mat 仿射库与缓动单测（纯 Python，不启动 Animate）"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from geom import Mat, ease, easing_to_acceleration, acceleration_curve, fit_acceleration


def approx(a, b, eps=1e-9):
    return abs(a - b) <= eps


def test_identity_and_translate():
    m = Mat.identity()
    assert m.apply((3, 4)) == (3, 4)
    t = Mat.translate(10, -5)
    assert t.apply((3, 4)) == (13, -1)
    assert t.invert().apply((13, -1)) == pytest.approx((3, 4))


def test_rotate_screen_clockwise():
    # 屏幕坐标 y 向下，正角度顺时针：局部 (40,0) 绕原点转 90° -> (0,40)
    r = Mat.rotate(90)
    x, y = r.apply((40, 0))
    assert x == pytest.approx(0, abs=1e-9)
    assert y == pytest.approx(40, abs=1e-9)
    # 与 spike S1 的 XFL 矩阵一致：a=0 b=1 c=-1 d=0
    assert (round(r.a), round(r.b), round(r.c), round(r.d)) == (0, 1, -1, 0)


def test_scale_skew_compose():
    m = Mat.translate(100, 200) @ Mat.rotate(90) @ Mat.scale(2, 3) @ Mat.skew(0, 0)
    # 先缩放 (1,0)->(2,0)，再旋转 90°->(0,2)，再平移 ->(100,202)
    x, y = m.apply((1, 0))
    assert (x, y) == pytest.approx((100, 202))
    # 复合矩阵的逆
    inv = m.invert()
    px, py = inv.apply((100, 202))
    assert (px, py) == pytest.approx((1, 0))
    assert (m @ inv).approx_eq(Mat.identity(), 1e-9)


def test_pivot_rotation():
    """绕关节 (cx, cy) 旋转：T(cx,cy) · R · T(-cx,-cy)"""
    cx, cy = 50, 60
    m = Mat.translate(cx, cy) @ Mat.rotate(90) @ Mat.translate(-cx, -cy)
    x, y = m.apply((cx + 10, cy))
    assert (x, y) == pytest.approx((cx, cy + 10))


def test_skew():
    m = Mat.skew(45, 0)     # x' = x + y
    x, y = m.apply((0, 10))
    assert (x, y) == pytest.approx((10, 10))
    m2 = Mat.skew(0, 45)    # y' = y + x
    x, y = m2.apply((10, 0))
    assert (x, y) == pytest.approx((10, 10))


def test_decompose_roundtrip():
    m = Mat.translate(12, 34) @ Mat.rotate(30) @ Mat.scale(2, 1.5)
    tx, ty, rot, sx, sy, skew = m.decompose()
    assert (tx, ty) == pytest.approx((12, 34))
    assert rot == pytest.approx(30)
    assert sx == pytest.approx(2)
    assert sy == pytest.approx(1.5)
    assert skew == pytest.approx(0, abs=1e-6)


def test_to_xfl_pixels():
    # 实例矩阵 tx/ty 为像素（spike S1 / smoke_test 实测约定）
    m = Mat.translate(10.5, -2)
    s = m.to_xfl()
    assert 'tx="10.5000"' in s and 'ty="-2.0000"' in s
    assert 'a="1.000000"' in s and 'd="1.000000"' in s


def test_ease_named_and_callable():
    assert ease("linear", 0.25) == pytest.approx(0.25)
    assert ease("in", 0.5) == pytest.approx(0.25)
    assert ease("out", 0.5) == pytest.approx(0.75)
    assert ease("inout", 0.5) == pytest.approx(0.5)
    assert ease(lambda t: t ** 3, 0.5) == pytest.approx(0.125)
    with pytest.raises(ValueError):
        ease("nope", 0.5)


def test_acceleration_curve_matches_spike():
    # spike S2 实测：accel=100，t=0.25 -> 0.0625；accel=-100，t=0.25 -> 0.4375
    assert acceleration_curve(100, 0.25) == pytest.approx(0.0625)
    assert acceleration_curve(-100, 0.25) == pytest.approx(0.4375)
    assert acceleration_curve(0, 0.3) == pytest.approx(0.3)
    assert acceleration_curve(50, 0.25) == pytest.approx(0.15625)


def test_easing_to_acceleration():
    assert easing_to_acceleration(None) == 0
    assert easing_to_acceleration("linear") == 0
    assert easing_to_acceleration("in") == 100
    assert easing_to_acceleration("out") == -100
    assert easing_to_acceleration("inout") == 0
    assert easing_to_acceleration(-42) == -42
    assert easing_to_acceleration(250) == 100


def test_fit_acceleration():
    assert fit_acceleration(lambda t: t * t) == 100
    assert fit_acceleration(lambda t: 1 - (1 - t) ** 2) == -100
    assert fit_acceleration(lambda t: t) == 0
