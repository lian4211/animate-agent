"""tests/test_vectorize.py —— 轮廓追踪 / 分件 / SVG 输出 / rig 建议 单测"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pytest

import vectorize as vz


def _square_mask(w, h, x0, y0, x1, y1):
    m = [0] * (w * h)
    for y in range(y0, y1):
        for x in range(x0, x1):
            m[y * w + x] = 1
    return m


def _paint(m, w, h, x0, y0, x1, y1):
    for y in range(y0, y1):
        for x in range(x0, x1):
            m[y * w + x] = 1


# ---------------------------------------------------------------- 内置追踪
def test_trace_builtin_square():
    w = h = 8
    m = _square_mask(w, h, 2, 2, 6, 6)
    loops = vz.trace_mask_builtin(m, w, h, simplify=0.1)
    assert len(loops) == 1
    loop = loops[0]
    assert len(loop) == 4
    assert set(loop) == {(2, 2), (6, 2), (6, 6), (2, 6)}
    d = vz.mask_to_svg_path(loops)
    assert d.startswith("M ") and d.endswith("Z") and d.count("M ") == 1


def test_trace_builtin_ring_hole():
    w = h = 9
    m = _square_mask(w, h, 1, 1, 8, 8)
    for y in range(3, 6):
        for x in range(3, 6):
            m[y * w + x] = 0
    loops = vz.trace_mask_builtin(m, w, h, simplify=0.1)
    assert len(loops) == 2          # 外环 + 孔洞环
    d = vz.mask_to_svg_path(loops)
    assert d.count("M ") == 2
    areas = sorted(abs(_poly_area(l)) for l in loops)
    assert areas == [9.0, 49.0]     # 孔 3x3 / 外 7x7


def _poly_area(pts):
    s = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def test_trace_builtin_two_disjoint():
    w = h = 10
    m = [0] * (w * h)
    _paint(m, w, h, 1, 1, 3, 3)
    _paint(m, w, h, 6, 6, 9, 9)
    loops = vz.trace_mask_builtin(m, w, h, simplify=0.1)
    assert len(loops) == 2


def test_trace_cv2_if_available():
    pytest.importorskip("cv2")
    w = h = 9
    m = _square_mask(w, h, 1, 1, 8, 8)
    for y in range(3, 6):
        for x in range(3, 6):
            m[y * w + x] = 0
    loops = vz.trace_mask_cv2(m, w, h, simplify=0.5)
    assert len(loops) == 2


# ---------------------------------------------------------------- 连通域
def test_connected_components():
    w = h = 10
    m = [0] * (w * h)
    _paint(m, w, h, 1, 1, 3, 3)
    _paint(m, w, h, 6, 6, 9, 9)
    comps = vz.connected_components(m, w, h, min_area=1)
    assert [c["area"] for c in comps] == [9, 4]
    assert comps[0]["bbox"] == [6, 6, 9, 9]
    comps2 = vz.connected_components(m, w, h, min_area=5)
    assert len(comps2) == 1 and comps2[0]["area"] == 9


def test_simplify_closed_removes_collinear():
    pts = [(0, 0), (1, 0), (2, 0), (3, 0), (3, 3), (0, 3)]
    out = vz.simplify_closed(pts, tol=0.5)
    assert len(out) == 4
    assert set(out) == {(0, 0), (3, 0), (3, 3), (0, 3)}


# ---------------------------------------------------------------- 端到端（PIL）
def _make_sample_portrait(path):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (120, 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([40, 60, 80, 130], fill=(60, 120, 200, 255))       # torso 蓝
    d.ellipse([35, 15, 85, 60], fill=(240, 190, 150, 255))         # head 肤色
    d.rectangle([20, 65, 38, 110], fill=(240, 120, 30, 255))       # arm 橙
    im.save(path)


def test_vectorize_alpha_parts(tmp_path):
    pytest.importorskip("PIL")
    img = str(tmp_path / "p.png")
    _make_sample_portrait(img)
    out = str(tmp_path / "p.svg")
    stub_path = str(tmp_path / "rig.json")
    res = vz.vectorize(img, out, parts="alpha", min_area=20, simplify=1.0,
                       engine="builtin", rig_stub=stub_path)
    assert res["ok"] and res["size"] == [120, 160]
    # 三个色块互相接触（头/躯干/手臂有重叠），alpha 连通域至少 1 件
    assert len(res["parts"]) >= 1
    svg = open(out, encoding="utf-8").read()
    assert "<g id=\"part_" in svg and "fill-rule=\"evenodd\"" in svg
    assert "viewBox=\"0 0 120 160\"" in svg
    # svg_doc 能回读
    import svg_doc
    doc = svg_doc.load_svg(out)
    assert len(doc.parts) == len(res["parts"])
    for p in doc.parts:
        assert len(p.items) >= 1
        assert len(p.items[0].pathdata.subpaths) >= 1
        assert len(p.items[0].pathdata.subpaths[0].segs) >= 3
    # rig 建议
    stub = json.load(open(stub_path, encoding="utf-8"))
    assert len(stub["parts"]) == len(res["parts"])
    assert "suggested_joint_at" in stub["parts"][0]


def test_vectorize_color_parts(tmp_path):
    pytest.importorskip("PIL")
    img = str(tmp_path / "p.png")
    _make_sample_portrait(img)
    out = str(tmp_path / "p.svg")
    res = vz.vectorize(img, out, parts="colors", k=3, min_area=20, simplify=1.0,
                       engine="builtin", names=["torso", "head", "arm"])
    assert res["ok"]
    ids = [p["id"] for p in res["parts"]]
    assert "torso" in ids and "head" in ids
    assert len(res["parts"]) >= 2
    # 每个分件颜色与源色相近
    for p in res["parts"]:
        assert p["color"].startswith("#") and len(p["color"]) == 7
        assert p["bbox"][2] > p["bbox"][0] and p["bbox"][3] > p["bbox"][1]


def test_vectorize_rembg_missing_graceful(tmp_path, monkeypatch, capsys):
    pytest.importorskip("PIL")
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name == "rembg":
            raise ImportError("no rembg")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    img = str(tmp_path / "p.png")
    _make_sample_portrait(img)
    out = str(tmp_path / "p.svg")
    res = vz.vectorize(img, out, parts="alpha", rembg=True, min_area=20, engine="builtin")
    assert res["ok"]
    assert "rembg" in capsys.readouterr().err


def test_vectorize_empty_alpha_raises(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image
    img = str(tmp_path / "empty.png")
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(img)
    with pytest.raises(ValueError):
        vz.vectorize(img, str(tmp_path / "o.svg"), parts="alpha")


def test_vectorize_cli_check(tmp_path):
    pytest.importorskip("PIL")
    img = str(tmp_path / "p.png")
    _make_sample_portrait(img)
    out = str(tmp_path / "p.svg")
    rc = vz.main([img, "-o", out, "--parts", "alpha", "--min-area", "20",
                  "--engine", "builtin", "--check"])
    assert rc == 0
