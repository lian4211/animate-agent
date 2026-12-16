# -*- coding: utf-8 -*-
"""vtrace 位图临摹闭环单测：背景分离 / 描摹 / 坐标系包装 / 指标评审 / 闭环搜索。"""
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import vtrace


def _synthetic(size=80):
    """蓝色渐变背景 + 红圆 + 白方块 + 一个小孤立点。"""
    h = w = size
    y = np.linspace(0, 1, h)[:, None]
    bg = np.zeros((h, w, 3), np.uint8)
    bg[:, :, 0] = (20 + 30 * y).astype(np.uint8)
    bg[:, :, 1] = (70 + 20 * y).astype(np.uint8)
    bg[:, :, 2] = (150 - 40 * y).astype(np.uint8)
    im = Image.fromarray(bg, "RGB")
    d = ImageDraw.Draw(im)
    d.ellipse([20, 18, 56, 54], fill=(200, 40, 50), outline=(80, 10, 20), width=2)
    d.rectangle([30, 30, 44, 44], fill=(245, 240, 235))
    d.ellipse([66, 6, 72, 12], fill=(250, 250, 250))  # 孤立小点
    return im


def test_cut_background_synthetic():
    im = _synthetic()
    rgba = vtrace.cut_background(im)
    a = np.array(rgba)[:, :, 3]
    assert rgba.mode == "RGBA"
    assert a[36, 38] > 200            # 红圆内部
    assert a[37, 37] > 200            # 白方块内部
    assert a[2, 2] < 30               # 左上角背景
    assert a[78, 78] < 30             # 右下角背景
    # 孤立小点默认不保留（只留最大连通域）
    assert a[9, 69] < 30


def test_cut_background_keep_all():
    im = _synthetic()
    rgba = vtrace.cut_background(im, keep="all", min_area=10)
    a = np.array(rgba)[:, :, 3]
    assert a[9, 69] > 200             # keep="all" 保留小点
    assert a[36, 38] > 200


def test_prepare_scale_and_crop():
    im = _synthetic()
    up = vtrace.prepare(im, scale=3)
    assert up.size == (240, 240) and up.mode == "RGBA"
    cr = vtrace.prepare(im, scale=2, crop=(10, 10, 50, 50))
    assert cr.size == (80, 80)


def test_trace_svg_produces_paths_with_viewbox():
    pytest.importorskip("vtracer")
    im = _synthetic()
    rgba = vtrace.prepare(im, scale=1)
    svg = vtrace.trace_svg(rgba, filter_speckle=2, simplify=1.0)
    assert svg.count("<path") >= 3
    assert 'viewBox="0 0 80 80"' in svg
    # 颜色：#C82832 之类的红色系应出现
    assert "fill=\"#" in svg


def test_wrap_svg_scales_group():
    svg = '<svg><path d="M0,0L10,0L10,10Z" fill="#112233"/></svg>'
    out = vtrace.wrap_svg(svg, 100, 120, scale=0.5, group_id="art")
    assert 'viewBox="0 0 100 120"' in out
    assert 'id="art"' in out
    assert 'transform="scale(0.5)"' in out
    out2 = vtrace.wrap_svg(svg, 100, 120, scale=1, group_id="x")
    assert "transform" not in out2


def test_evaluate_identical_and_shifted():
    im = _synthetic()
    rgb = vtrace.composite_on_bg(vtrace.cut_background(im))
    m0 = vtrace.evaluate(rgb, rgb)
    assert m0["ssim"] == pytest.approx(1.0, abs=1e-6)
    assert m0["mae"] == pytest.approx(0.0, abs=1e-9)
    arr = np.array(rgb)
    shifted = np.roll(arr, 12, axis=1)
    m1 = vtrace.evaluate(rgb, Image.fromarray(shifted))
    assert m1["ssim"] < m0["ssim"]
    assert m1["mae"] > 1.0


def test_error_regions_locates_modified_block():
    a = np.full((96, 96, 3), 255, np.uint8)
    b = a.copy()
    b[50:70, 60:80] = (0, 0, 0)
    d = np.abs(a.astype(float) - b.astype(float)).mean(axis=2)
    top = vtrace.error_regions(d, block=48, top=1)
    err, (x0, y0, x1, y1) = top[0]
    assert x0 <= 60 < x1 and y0 <= 50 < y1


def test_search_smoke(tmp_path):
    pytest.importorskip("vtracer")
    try:
        import svgshot
        svgshot.find_browser()
    except Exception:
        pytest.skip("无可用浏览器，跳过渲染闭环")
    im = _synthetic(64)
    out = str(tmp_path / "trace_out")
    rep = vtrace.search(im, out, scale=2, strategy="none", verbose=False)
    assert os.path.exists(os.path.join(out, "report.json"))
    assert os.path.exists(os.path.join(out, "best.svg"))
    assert os.path.exists(os.path.join(out, "best_side.png"))
    rep2 = json.load(open(os.path.join(out, "report.json"), encoding="utf-8"))
    assert rep2["best"]["ssim"] > 0.6
    assert rep2["best"]["paths"] >= 3
    svg = open(os.path.join(out, "best.svg"), encoding="utf-8").read()
    assert 'viewBox="0 0 64 64"' in svg
    assert "scale(0.5)" in svg
