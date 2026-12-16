"""tests/test_anbuild.py —— anbuild 新增 API 的 XML 级单测（纯 Python，不启动 Animate）"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from anbuild import Doc
from geom import Mat

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(ROOT, "probe", "test_anbuild")


def make_doc():
    d = Doc(640, 480, 24, "#FFFFFF")
    d.symbol_shape("sym_box", lambda dr: dr.rect(-10, -5, 20, 10, "#FF0000"))
    d.layer("L")
    return d


def matrix_attrs(xml):
    m = re.search(r'<Matrix ([^>]*)/>', xml)
    return dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))


def test_place_with_rotation_writes_six_values():
    d = make_doc()
    inst = d.place("L", "sym_box", 100, 200, rot=90)
    a = matrix_attrs(inst)
    assert float(a["a"]) == pytest.approx(0, abs=1e-6)
    assert float(a["b"]) == pytest.approx(1, abs=1e-6)
    assert float(a["c"]) == pytest.approx(-1, abs=1e-6)
    assert float(a["d"]) == pytest.approx(0, abs=1e-6)
    assert float(a["tx"]) == pytest.approx(100) and float(a["ty"]) == pytest.approx(200)


def test_place_matrix_uses_full_matrix():
    d = make_doc()
    m = Mat.translate(320, 240) @ Mat.rotate(90) @ Mat.scale(2)
    inst = d.place_matrix("L", "sym_box", m)
    a = matrix_attrs(inst)
    assert float(a["a"]) == pytest.approx(0, abs=1e-6)
    assert float(a["b"]) == pytest.approx(2, abs=1e-6)
    assert float(a["c"]) == pytest.approx(-2, abs=1e-6)
    assert float(a["tx"]) == pytest.approx(320) and float(a["ty"]) == pytest.approx(240)


def test_move_rot_updates_matrix():
    d = make_doc()
    d.place("L", "sym_box", 100, 100, name="box")
    d.keyframe("L", 20)
    d.move("L", 20, x=300, y=200, rot=45)
    xml = d.layer_frames["L"][-1][1]
    a = matrix_attrs(xml)
    assert float(a["a"]) == pytest.approx(0.707107, abs=1e-5)
    assert float(a["b"]) == pytest.approx(0.707107, abs=1e-5)
    assert float(a["tx"]) == pytest.approx(300) and float(a["ty"]) == pytest.approx(200)
    assert 'centerPoint3DX="300.0000"' in xml


def test_move_without_rot_keeps_legacy_behavior():
    d = make_doc()
    d.place("L", "sym_box", 100, 100)
    d.keyframe("L", 20)
    d.move("L", 20, 300, 200)
    xml = d.layer_frames["L"][-1][1]
    a = matrix_attrs(xml)
    assert float(a["a"]) == pytest.approx(1) and float(a["d"]) == pytest.approx(1)
    assert float(a["tx"]) == pytest.approx(300) and float(a["ty"]) == pytest.approx(200)


def test_tween_easing_writes_acceleration():
    d = make_doc()
    d.place("L", "sym_box", 100, 100)
    d.keyframe("L", 20)
    d.move("L", 20, 300, 100)
    d.tween("L", 1, easing="in")
    d.total_frames = 20
    frames = d._frames_xml("L")
    assert 'acceleration="100"' in frames
    assert 'tweenType="motion"' in frames


def test_tween_custom_easing_fitted():
    d = make_doc()
    d.place("L", "sym_box", 100, 100)
    d.keyframe("L", 20)
    d.move("L", 20, 300, 100)
    d.tween("L", 1, easing=lambda t: 1 - (1 - t) ** 2)
    assert d.tween_easing[("L", 0)] == -100


def test_tween_default_has_no_acceleration_attr():
    d = make_doc()
    d.place("L", "sym_box", 100, 100)
    d.keyframe("L", 20)
    d.move("L", 20, 300, 100)
    d.tween("L", 1)
    d.total_frames = 20
    assert "acceleration" not in d._frames_xml("L")


def test_symbol_svg_with_origin_and_parts():
    os.makedirs(TMP, exist_ok=True)
    svg = os.path.join(TMP, "char.svg")
    with open(svg, "w", encoding="utf-8") as f:
        f.write("""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">
          <g id="arm"><rect x="80" y="40" width="20" height="60" fill="#FF0000"/></g>
          <g id="head"><circle cx="100" cy="30" r="20" fill="#00FF00" stroke="#000000" stroke-width="2"/></g>
        </svg>""")
    d = Doc(640, 480, 24, "#FFFFFF")
    # 以关节 (90, 40) 为注册点：arm 的 rect 局部坐标应变为 (80-90, 40-40)=(-10, 0)
    d.symbol_svg("sym_arm", svg, part="arm", origin=(90, 40))
    assert "sym_arm" in d.symbols
    xml = d.symbols["sym_arm"]
    # composite 默认开启：纯填充轮廓，描边展开为填充，区域向内缩 gap=0.15px（3 twips）
    assert 'fillStyle1="1"' in xml
    assert 'strokeStyle=' not in xml
    import re
    pts = [(int(a), int(b)) for a, b in re.findall(r"[!|](-?\d+) (-?\d+)", xml)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    # rect (80,40,20,60) 平移 (-90,-40) => (-10,0)-(10,60) => twips -200,0 .. 200,1200
    assert min(xs) == pytest.approx(-200, abs=6)
    assert max(xs) == pytest.approx(200, abs=6)
    assert min(ys) == pytest.approx(0, abs=6)
    assert max(ys) == pytest.approx(1200, abs=6)
    # 关闭 composite：保留原始填充 + 描边两条样式
    d.symbol_svg("sym_head", svg, part="head", origin=(100, 30), composite=False)
    assert 'strokeStyle="1"' in d.symbols["sym_head"]


def test_symbol_svg_missing_part_raises():
    os.makedirs(TMP, exist_ok=True)
    svg = os.path.join(TMP, "p.svg")
    with open(svg, "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<g id="a"><rect width="5" height="5" fill="#000"/></g></svg>')
    d = Doc()
    with pytest.raises(KeyError):
        d.symbol_svg("x", svg, part="nope")
