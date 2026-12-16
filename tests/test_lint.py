"""tests/test_lint.py —— XFL 静态预检（lint.py）与 anbuild.preflight() 单测"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lint
from anbuild import Doc


def _clean_doc():
    d = Doc(320, 240, 24, "#FFFFFF")
    d.symbol_shape("sym_box", lambda dr: dr.rect(-5, -5, 10, 10, "#FF0000"))
    d.layer("L")
    d.place("L", "sym_box", 20, 20, 1, name="a", alpha=0.4)
    d.place("L", "sym_box", 200, 20, 20, name="a", alpha=0.4)
    d.tween("L", 1)
    return d


def test_clean_project_passes(tmp_path):
    d = _clean_doc()
    fla = str(tmp_path / "clean.fla")
    d.save(fla, total_frames=20)
    rep = d.preflight()
    assert rep["ok"] is True
    assert rep["motion_spans"] == 1
    assert rep["text_elements"] == 0 and rep["issues"] == []


def test_multiple_instances_with_different_alpha_tracks_flagged(tmp_path):
    d = Doc(320, 240, 24, "#FFFFFF")
    d.symbol_shape("sym_box", lambda dr: dr.rect(-5, -5, 10, 10, "#FF0000"))
    d.layer("L")
    d.place("L", "sym_box", 20, 20, 1, name="a", alpha=0.2)
    d.place("L", "sym_box", 200, 20, 1, name="b", alpha=0.6)
    d.place("L", "sym_box", 20, 200, 20, name="a", alpha=0.5)
    d.place("L", "sym_box", 200, 200, 20, name="b", alpha=0.9)
    d.tween("L", 1)
    fla = str(tmp_path / "bad.fla")
    d.save(fla, total_frames=20)
    rep = d.preflight()
    assert rep["ok"] is False
    joined = "\n".join(rep["issues"])
    assert "[ALPHA]" in joined and "[TRACK]" in joined


def test_text_element_flagged(tmp_path):
    # 手写一个含 DOMStaticText 的假 XFL 目录
    lib = tmp_path / "LIBRARY"
    lib.mkdir()
    (lib / "sym_t.xml").write_text(
        '<DOMSymbolItem xmlns="http://ns.adobe.com/xfl/2008/" name="sym_t">'
        '<DOMStaticText><textRuns><DOMTextRun><characters>hi</characters>'
        '</DOMTextRun></textRuns></DOMStaticText></DOMSymbolItem>', encoding="utf-8")
    rep = lint.lint(str(tmp_path))
    assert rep["text_elements"] == 1
    assert any("[TEXT]" in s for s in rep["issues"])
    assert rep["ok"] is False
