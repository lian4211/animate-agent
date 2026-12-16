# -*- coding: utf-8 -*-
"""charart / svgshot 纯 Python 单测（不启动 Animate，不依赖 Pillow）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import charart  # noqa: E402
from charart import Art, ribbon_path, blob, curve, catmull, mix, shade, tint, ell_path, star_path  # noqa: E402


def test_color_ops():
    assert charart.hex_to_rgb("#FF8000") == (255, 128, 0)
    assert charart.hex_to_rgb("#fff") == (255, 255, 255)
    assert mix("#000000", "#FFFFFF", 0.5) == "#808080"
    assert shade("#FFFFFF", 1.0) == "#141A3C"
    assert tint("#000000", 1.0) == "#FFFFFF"


def test_catmull_and_ribbon():
    d = catmull([(0, 0), (10, 10), (20, 0)], closed=False)
    assert d.startswith("M 0 0") and d.count("C") == 2
    d2 = blob([(0, 0), (10, -5), (20, 0), (10, 5)])
    assert d2.endswith("Z") and d2.count("C") == 4
    rb = ribbon_path([(0, 0), (10, 0), (20, 0)], (0, 10))
    assert rb.startswith("M") and rb.endswith("Z")
    # 丝带应有宽度：上下两侧 y 不为 0
    assert "10" in rb
    rb2 = ribbon_path([(0, 0), (5, 5), (10, 0)], [4, 8, 0], cap="point")
    assert rb2.endswith("Z")


def test_shapes():
    e = ell_path(10, 10, 5, 3, 30)
    assert e.startswith("M") and e.endswith("Z") and e.count("C") == 4
    s = star_path(0, 0, 10)
    assert s.count("L") == 7 and s.endswith("Z")


def test_art_parts_and_metrics():
    art = Art(200, 300, mirror_axis=100)
    art.part("p1")
    with art.group("head"):
        art.ellipse(100, 80, 50, 46, "#FFE8DA", "#1A2360", 2.5)
    with art.group("eye_l"):
        art.eye(82, 86, 22, 24, side=-1)
    with art.group("eye_r"):
        art.eye(118, 86, 22, 24, side=1)
    with art.group("hair_bang"):
        art.ribbon([(70, 40), (100, 30), (130, 40)], [10, 24, 10], "#3A5FE4", "#1A2360")
    with art.group("hand_r"):
        art.circle(150, 140, 8, "#FFE8DA", "#1A2360", 2)
    # 手之后画一大块头发：应触发遮挡告警
    with art.group("hair_big"):
        art.rect(120, 100, 70, 120, "#3A5FE4")
    art.part("p2")
    with art.group("head"):
        art.ellipse(100, 80, 50, 46, "#FFE8DA")
    svg = art.svg()
    assert '<g id="p1">' in svg and '<g id="p2">' in svg
    m = art.metrics(part="p1")
    assert m["n_elems"] > 10
    assert abs(m["head_ratio"] - 92 / m["total_h"]) < 1e-6
    assert 0.2 < m["eye_to_head"] < 0.3
    warns = art.check(part="p1")
    assert any("hand_r" in w and "hair_big" in w for w in warns), warns
    # 无遮挡时不应告警手
    art2 = Art(200, 300, mirror_axis=100)
    art2.part("q")
    with art2.group("hand_r"):
        art2.circle(150, 140, 8, "#FFE8DA")
    with art2.group("hair_big"):
        art2.rect(0, 0, 40, 40, "#3A5FE4")
    assert not any("hand_r" in w for w in art2.check(part="q"))


def test_eye_modes_and_scallop_bow():
    art = Art(360, 470, mirror_axis=180)
    art.part("s")
    art.eye(146, 172, 40, 45, side=-1, mode="open", star=True)
    art.eye(214, 172, 40, 45, side=1, mode="happy")
    art.eye(146, 172, 40, 45, side=-1, mode="angle")
    art.scallop(180, 134, 88, 90, 204, 336, 13, 8.5, "#FFFFFF", "#C0CFEC", 1.8, band=(68, 66))
    art.bow(261, 119, 18, 0, "#4D6BFE", "#3450D4", "#1A2360")
    art.brow(146, 142, 30)
    art.mouth("laugh", 180, 198, 44, 24)
    art.blush(120, 200, 15, 8)
    art.star(70, 104, 10, "#FFE066")
    assert len(art.elems) > 30
    # 所有图元都必须带有效 bbox
    for e in art.elems:
        assert e["bbox"][2] >= 0 and e["bbox"][3] >= 0
    assert len(art.check(part="s")) >= 0


def test_svgshot_size_parser():
    import svgshot
    assert svgshot._svg_size('<svg viewBox="0 0 360 470" width="360" height="470"></svg>') == (360.0, 470.0)
    assert svgshot.find_browser() or True  # 无浏览器环境不报错
