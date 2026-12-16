"""tests/test_metrics.py —— 轮廓 IoU / 关键点误差 / 关节抖动 / visreg manifest 单测"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import metrics
from rig import Rig


# ---------------------------------------------------------------- 掩码与 IoU
def test_mask_stats_identical_and_disjoint():
    a = [1, 1, 0, 0, 1, 0]
    assert metrics.mask_stats(a, a)["iou"] == 1.0
    assert metrics.mask_stats(a, [0, 0, 1, 1, 0, 1])["iou"] == 0.0
    # 半重叠：a={0,1,4} b={1,4,5} -> inter=2 union=4
    r = metrics.mask_stats(a, [0, 1, 0, 0, 1, 1])
    assert r["intersection"] == 2 and r["union"] == 4
    assert r["iou"] == pytest.approx(0.5)
    assert r["dice"] == pytest.approx(4 / 6)


def test_mask_stats_empty():
    r = metrics.mask_stats([0, 0, 0], [0, 0, 0])
    assert r["iou"] == 1.0 and r["union"] == 0


def test_mask_stats_size_mismatch():
    with pytest.raises(ValueError):
        metrics.mask_stats([1, 0], [1, 0, 0])


def test_mask_from_alpha():
    assert metrics.mask_from_alpha([0, 8, 9, 255], threshold=8) == [0, 0, 1, 1]
    assert metrics.mask_from_alpha([0.0, 0.02, 0.5, 1.0], threshold=8) == [0, 0, 1, 1]


def test_bbox_and_boundary():
    # 5x5 掩码，中心 3x3 全 1
    w = h = 5
    mask = [0] * 25
    for y in range(1, 4):
        for x in range(1, 4):
            mask[y * w + x] = 1
    assert metrics.bbox_of_mask(mask, w, h) == (1, 1, 4, 4)
    b = set(metrics.boundary(mask, w, h))
    assert b == {(1, 1), (2, 1), (3, 1), (1, 2), (3, 2), (1, 3), (2, 3), (3, 3)}
    assert metrics.bbox_of_mask([0] * 25, w, h) is None
    assert metrics.boundary([0] * 25, w, h) == []


def test_chamfer():
    sq = [(x, y) for x in range(4) for y in range(4)]
    assert metrics.chamfer(sq, sq)["mean"] == 0.0
    line = [(0, y) for y in range(10)]
    shifted = [(4, y) for y in range(10)]
    r = metrics.chamfer(line, shifted)
    assert r["mean"] == pytest.approx(4.0, abs=1e-6)
    assert r["a_to_b"] == pytest.approx(4.0) and r["b_to_a"] == pytest.approx(4.0)


# ---------------------------------------------------------------- 关键点
def test_keypoint_errors():
    pred = {"head": [10, 10], "hand": [20, 20], "extra": [0, 0]}
    ref = {"head": [10, 10], "hand": [23, 24]}
    r = metrics.keypoint_errors(pred, ref)
    assert r["n"] == 2
    assert r["per_point"]["head"] == 0.0
    assert r["per_point"]["hand"] == pytest.approx(5.0)
    assert r["mean"] == pytest.approx(2.5)
    assert r["max"] == pytest.approx(5.0)
    assert r["rmse"] == pytest.approx((25 / 2) ** 0.5, abs=1e-4)


def test_keypoint_errors_list_form():
    r = metrics.keypoint_errors([[0, 0], [3, 4]], [[0, 0], [0, 0]])
    assert r["per_point"]["1"] == pytest.approx(5.0)


def test_keypoint_errors_no_common():
    with pytest.raises(ValueError):
        metrics.keypoint_errors({"a": [0, 0]}, {"b": [0, 0]})


# ---------------------------------------------------------------- 关节角统计
def test_angle_series_stats_constant_and_ramp():
    s = metrics.angle_series_stats([10.0] * 10)
    assert s["mean_speed"] == 0.0 and s["jitter"] == 0.0 and s["range"] == 0.0
    ramp = [i * 2.0 for i in range(10)]
    r = metrics.angle_series_stats(ramp)
    assert r["mean_speed"] == pytest.approx(2.0)
    assert r["max_speed"] == pytest.approx(2.0)
    assert r["jitter"] == pytest.approx(0.0)
    assert r["range"] == pytest.approx(18.0)


def test_angle_series_stats_zigzag_jitter():
    zig = [0.0, 10.0, 0.0, 10.0, 0.0]
    r = metrics.angle_series_stats(zig)
    assert r["mean_speed"] == pytest.approx(10.0)
    assert r["jitter"] == pytest.approx(20.0)


def test_angle_series_stats_wraps_180():
    # 179 -> -179 实际只转了 2 度，不应被当成 358 度
    r = metrics.angle_series_stats([179.0, -179.0, -177.0])
    assert r["max_speed"] == pytest.approx(2.0)
    assert r["jitter"] == pytest.approx(0.0)


def test_rig_angular_stats_smooth_motion():
    rig = Rig()
    rig.joint("chest", parent=None, at=(0, 0))
    rig.joint("shoulder", parent="chest", at=(0, 0))
    rig.key(1, angles={"shoulder": 0}, easing="linear")
    rig.key(11, angles={"shoulder": 90})
    st = metrics.rig_angular_stats(rig, frames=range(1, 12))
    ov = st["overall"]
    assert ov["frames"] == 11
    assert ov["max_speed"] == pytest.approx(9.0, abs=1e-6)   # 90/10 每帧
    assert ov["jitter"] == pytest.approx(0.0, abs=1e-6)


def test_rig_angular_stats_detects_jitter():
    rig = Rig()
    rig.joint("root", parent=None, at=(0, 0))
    for i, f in enumerate([1, 2, 3, 4, 5]):
        rig.key(f, angles={"root": 0 if i % 2 == 0 else 30}, easing="linear")
    st = metrics.rig_angular_stats(rig, frames=range(1, 6))
    assert st["joints"]["root"]["jitter"] > 0


# ---------------------------------------------------------------- PNG IoU
def _make_png(path, boxes):
    from PIL import Image
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    px = im.load()
    for (x0, y0, x1, y1) in boxes:
        for y in range(y0, y1):
            for x in range(x0, x1):
                px[x, y] = (255, 0, 0, 255)
    im.save(path)


def test_iou_png(tmp_path):
    pytest.importorskip("PIL")
    a = str(tmp_path / "a.png")
    b = str(tmp_path / "b.png")
    c = str(tmp_path / "c.png")
    _make_png(a, [(0, 0, 20, 20)])
    _make_png(b, [(0, 0, 20, 20)])
    _make_png(c, [(10, 0, 30, 20)])
    assert metrics.iou_png(a, b)["iou"] == 1.0
    r = metrics.iou_png(a, c)
    assert r["iou"] == pytest.approx(200 / 600)   # 交集 10x20 / 并集 30x20
    assert r["area_a"] == 400 and r["area_b"] == 400


def test_iou_png_size_mismatch(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image
    a = str(tmp_path / "a.png")
    b = str(tmp_path / "b.png")
    Image.new("RGBA", (10, 10)).save(a)
    Image.new("RGBA", (12, 10)).save(b)
    assert metrics.iou_png(a, b)["ok"] is False


# ---------------------------------------------------------------- visreg manifest
def _fake_baseline(tmp_path, frames_rgb, manifest=True):
    """构造一个假基线目录（PNG 序列 + baseline.json）"""
    from PIL import Image
    bdir = tmp_path / "base"
    bdir.mkdir()
    entries = []
    for i, color in enumerate(frames_rgb, start=1):
        p = bdir / ("frame%04d.png" % i)
        Image.new("RGBA", (32, 32), color).save(p)
        if manifest:
            import hashlib
            h = hashlib.sha1(p.read_bytes()).hexdigest()
            entries.append({"frame": i, "file": p.name, "sha1": h, "bytes": p.stat().st_size})
    meta = {"fla": "x.fla", "fla_sha1": "0" * 40, "frames": len(frames_rgb)}
    if manifest:
        meta["manifest"] = {"version": 1, "frame_count": len(entries), "files": entries}
    (bdir / "baseline.json").write_text(json.dumps(meta), encoding="utf-8")
    return str(bdir)


def _fake_render(tmp_path, frames_rgb):
    from PIL import Image
    rdir = tmp_path / "render"
    rdir.mkdir()
    paths = []
    for i, color in enumerate(frames_rgb, start=1):
        p = rdir / ("frame%04d.png" % i)
        Image.new("RGBA", (32, 32), color).save(p)
        paths.append(str(p))
    return paths


def _dummy_fla(tmp_path):
    p = tmp_path / "x.fla"
    p.write_bytes(b"fake-fla")
    return str(p)


def test_visreg_check_manifest_and_iou(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import visreg
    fla = _dummy_fla(tmp_path)
    base_colors = [(255, 0, 0, 255), (0, 255, 0, 255)]
    bdir = _fake_baseline(tmp_path, base_colors, manifest=True)
    # 第 2 帧整帧换成蓝色：像素差异 + 剪影不变 -> IoU=1
    rendered = _fake_render(tmp_path, [(255, 0, 0, 255), (0, 0, 255, 255)])
    monkeypatch.setattr(visreg, "_render_frames", lambda fla, out: ({"ok": True}, rendered))
    rep = visreg.check(fla, bdir)
    assert rep["ok"] and rep["verdict"] == "FAIL"
    assert rep["manifest_checked"] is True
    assert rep["bit_exact_frames"] == 1
    assert rep["manifest_mismatches"] == [2]
    assert rep["baseline_mismatches"] == []
    assert len(rep["changed_frames"]) == 1
    assert rep["changed_frames"][0]["frame"] == 2
    assert rep["changed_frames"][0]["iou"] == 1.0
    assert rep["iou_min"] == 1.0


def test_visreg_check_pass_bit_exact(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import visreg
    fla = _dummy_fla(tmp_path)
    colors = [(255, 0, 0, 255), (0, 255, 0, 255)]
    bdir = _fake_baseline(tmp_path, colors, manifest=True)
    rendered = _fake_render(tmp_path, colors)
    monkeypatch.setattr(visreg, "_render_frames", lambda fla, out: ({"ok": True}, rendered))
    rep = visreg.check(fla, bdir)
    assert rep["verdict"] == "PASS"
    assert rep["bit_exact_frames"] == 2
    assert rep["changed_frames"] == [] and rep["manifest_mismatches"] == []


def test_visreg_check_old_baseline_without_manifest(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import visreg
    fla = _dummy_fla(tmp_path)
    colors = [(255, 0, 0, 255)]
    bdir = _fake_baseline(tmp_path, colors, manifest=False)
    rendered = _fake_render(tmp_path, colors)
    monkeypatch.setattr(visreg, "_render_frames", lambda fla, out: ({"ok": True}, rendered))
    rep = visreg.check(fla, bdir)
    assert rep["verdict"] == "PASS"
    assert rep["manifest_checked"] is False
    assert rep["bit_exact_frames"] == 0


def test_visreg_check_detects_tampered_baseline(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import visreg
    fla = _dummy_fla(tmp_path)
    colors = [(255, 0, 0, 255)]
    bdir = _fake_baseline(tmp_path, colors, manifest=True)
    # 篡改基线帧文件（内容变但 manifest 未更新）
    from PIL import Image
    Image.new("RGBA", (32, 32), (1, 2, 3, 255)).save(os.path.join(bdir, "frame0001.png"))
    rendered = _fake_render(tmp_path, colors)
    monkeypatch.setattr(visreg, "_render_frames", lambda fla, out: ({"ok": True}, rendered))
    rep = visreg.check(fla, bdir)
    assert rep["baseline_mismatches"] == [1]


def test_flicker_scan_detects_isolated_single_frame_flash():
    pytest.importorskip("PIL")
    from PIL import Image
    from metrics import flicker_scan
    frames = [Image.new("RGB", (64, 36), (40, 40, 40)) for _ in range(20)]
    frames[9] = Image.new("RGB", (64, 36), (230, 230, 230))       # 第 10 帧孤立闪一下
    rep = flicker_scan(frames)
    hits = [s["frame"] for s in rep["spikes"]]
    assert hits == [10]
    assert rep["spikes"][0]["ratio"] > 2.0


def test_flicker_scan_ignores_smooth_motion():
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw
    from metrics import flicker_scan
    frames = []
    for i in range(20):
        im = Image.new("RGB", (64, 36), (0, 0, 0))
        ImageDraw.Draw(im).rectangle([i * 2, 10, i * 2 + 8, 20], fill=(200, 200, 200))
        frames.append(im)
    rep = flicker_scan(frames)
    assert rep["spikes"] == []
