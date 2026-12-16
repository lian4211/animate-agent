"""spikes/spike_xfl.py —— XFL 语法最小实验（在 Animate 2020 上实跑）

验证 5 条待定语法并输出量化结论：
  S1 旋转矩阵：<Matrix a b c d tx ty> 的 b/c 是否被 Animate 正确编译
  S2 补间缓动：DOMFrame tweenEasing 取值是否影响中间帧位置
  S3 描边端点/连接：SolidStroke caps / joins 是否生效
  S4 填充透明度：SolidColor alpha 属性是否生效
  S5 even-odd 孔洞：同 fillStyle 的嵌套/重叠子路径行为

用法：ANIMATE_EXE=<Animate.exe> python spikes/spike_xfl.py [S1 S2 ...]
结果：spikes/out/spike_results.json（含每条结论的样本文本）
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image
from anbuild import Doc, _iid  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
RESULTS = {}


# ------------------------------------------------------------------ 工具
def px(png, x, y):
    im = Image.open(png).convert("RGBA")
    return im.getpixel((int(x), int(y)))


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def close(c, rgb, tol=30):
    return all(abs(c[i] - rgb[i]) <= tol for i in range(3))


def render(doc, name, frames=None):
    import time as _t
    import bridge
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    fla = os.path.join(d, name + ".fla")
    doc.save(fla, total_frames=frames or 1)
    bridge.kill_animate()          # 连续多次启动 Animate 时避免实例冲突
    _t.sleep(1.5)
    r = doc.publish_and_render(render_dir=d, timeout=90)
    _t.sleep(0.5)
    return d, r


def frame_png(d, n=1):
    import time as _t
    p = os.path.join(d, "render_out%04d.png" % n)
    p1 = os.path.join(d, "render_out.png")   # 单帧工程 Animate 不编号
    t0 = _t.time()
    while _t.time() - t0 < 5:                # Animate 写盘与 result.json 有微小竞态
        if os.path.exists(p):
            return p
        if os.path.exists(p1) and n == 1:
            return p1
        _t.sleep(0.2)
    return p


def is_bg(c, bg_hex="#101820"):
    """exportPNG 的背景是透明的：alpha=0 或等于舞台底色都算背景"""
    return c[3] == 0 or close(c, hex2rgb(bg_hex))


def instance(lib, a=1, b=0, c=0, d=1, tx=0, ty=0, name=None, extra=""):
    nm = f' name="{name}"' if name else ""
    return (f'<DOMSymbolInstance libraryItemName="{lib}"{nm} symbolType="movie clip" '
            f'centerPoint3DX="{tx}" centerPoint3DY="{ty}"{extra}>'
            f'<matrix><Matrix a="{a}" b="{b}" c="{c}" d="{d}" tx="{tx}" ty="{ty}"/></matrix>'
            f'</DOMSymbolInstance>')


def shape(fills_xml, strokes_xml, edges_xml):
    return (f'<DOMShape><fills>{fills_xml}</fills><strokes>{strokes_xml}</strokes>'
            f'<edges>{edges_xml}</edges></DOMShape>')


# ------------------------------------------------------------------ S1 旋转矩阵
def s1_rotation():
    doc = Doc(640, 480, 24, "#101820")
    doc.symbol_shape("sym_bar", lambda d: d.rect(-40, -10, 80, 20, "#FF9F0A"))
    doc.layer("L")
    # 顺时针 90°：a=0 b=1 c=-1 d=0；局部 (40,0) -> (320,280)
    doc.layer_frames["L"].append((0, instance("sym_bar", 0, 1, -1, 0, 320, 240), None))
    d, r = render(doc, "s1_rotation")
    ok = r.get("ok")
    c_vert = px(frame_png(d), 320, 270)
    c_vert2 = px(frame_png(d), 320, 210)
    c_hole = px(frame_png(d), 360, 240)
    c_hole2 = px(frame_png(d), 280, 240)
    passed = (close(c_vert, hex2rgb("#FF9F0A")) and close(c_vert2, hex2rgb("#FF9F0A"))
              and is_bg(c_hole) and is_bg(c_hole2))
    RESULTS["S1_rotation"] = {
        "ok": bool(ok and passed), "bridge": r,
        "samples": {"(320,270)": c_vert, "(320,210)": c_vert2,
                    "(360,240)": c_hole, "(280,240)": c_hole2},
        "sample_xml": '<Matrix a="0" b="1" c="-1" d="0" tx="320" ty="240"/>',
        "conclusion": "6 值矩阵被正确编译，b/c 生效" if passed else "矩阵未按预期生效",
    }
    return passed


# ------------------------------------------------------------------ S2 补间缓动
def _centroid_x(png):
    im = Image.open(png).convert("RGB")
    w, h = im.size
    p = im.load()
    xs = []
    for y in range(200, 280, 2):
        for x in range(0, w, 2):
            r, g, b = p[x, y]
            if r > 200 and g > 200 and b > 200:
                xs.append(x)
    return (sum(xs) / len(xs)) if xs else None


def s2_easing():
    out = {}
    for tag, attrs in (("linear", ""), ("accel_100", ' acceleration="100"'),
                       ("accel_m100", ' acceleration="-100"'),
                       ("accel_50", ' acceleration="50"')):
        doc = Doc(640, 480, 24, "#101820")
        doc.symbol_shape("sym_dot", lambda d: d.ellipse(0, 0, 10, 10, "#FFFFFF"))
        doc.layer("L")
        doc.layer_frames["L"].append((0, instance("sym_dot", tx=100, ty=240), "motion"))
        doc.layer_frames["L"].append((20, instance("sym_dot", tx=500, ty=240), None))
        d = os.path.join(OUT, "s2_" + tag)
        os.makedirs(d, exist_ok=True)
        fla = os.path.join(d, "s2.fla")
        # 手工写帧属性以注入 acceleration（spike 阶段先于 anbuild 支持）
        doc.total_frames = 21
        orig = doc._frames_xml
        doc._frames_xml = lambda name, _a=attrs, _o=orig: _inject_easing(_o(name), _a)
        doc.save(fla, total_frames=21)
        import time as _t
        import bridge
        bridge.kill_animate()
        _t.sleep(1.5)
        r = doc.publish_and_render(render_dir=d, timeout=90)
        _t.sleep(0.5)
        xs = [_centroid_x(frame_png(d, n)) for n in (1, 6, 11, 16, 21)]
        out[tag] = {"attrs": attrs.strip(), "x_at_frames_1_6_11_16_21": xs,
                    "bridge_ok": r.get("ok")}
    xs_lin = out["linear"]["x_at_frames_1_6_11_16_21"]
    xs_e = out["accel_100"]["x_at_frames_1_6_11_16_21"]
    xs_e2 = out["accel_m100"]["x_at_frames_1_6_11_16_21"]
    # 判定：linear 中间帧接近线性中点 300；acceleration=100 应明显落后（前慢后快）
    works = False
    if xs_lin and xs_lin[2] is not None and xs_e and xs_e[2] is not None:
        works = (xs_e[2] < xs_lin[2] - 30) and (xs_e2[2] > xs_lin[2] + 30)
    RESULTS["S2_easing"] = {
        "ok": bool(works), "variants": out,
        "sample_xml": '<DOMFrame index="0" duration="20" keyMode="22017" tweenType="motion" '
                      'motionTweenSnap="true" acceleration="100">',
        "conclusion": ("acceleration 生效：+100 前慢后快（ease-in），-100 前快后慢（ease-out），"
                       "0 线性；注意属性名不是 tweenEasing（后者被静默忽略）" if works
                       else "acceleration 未观察到预期效果，缓动需走逐帧烘焙"),
    }
    return works


def _inject_easing(frames_xml, extra):
    if not extra:
        return frames_xml
    return frames_xml.replace('motionTweenSnap="true"', 'motionTweenSnap="true"' + extra)


# ------------------------------------------------------------------ S3 描边 caps/joins
def s3_stroke():
    doc = Doc(640, 480, 24, "#FFFFFF")
    doc.layer("L")
    fills = '<FillStyle index="1"><SolidColor color="#000000"/></FillStyle>'
    strokes = (
        '<StrokeStyle index="1"><SolidStroke scaleMode="normal" weight="20" caps="round" joins="round">'
        '<fill><SolidColor color="#FF0000"/></fill></SolidStroke></StrokeStyle>'
        '<StrokeStyle index="2"><SolidStroke scaleMode="normal" weight="20" caps="none" joins="miter">'
        '<fill><SolidColor color="#0000FF"/></fill></SolidStroke></StrokeStyle>'
    )
    edges = (
        '<Edge strokeStyle="1" fillStyle0="0" fillStyle1="0" edges="!2000 2000|6000 2000"/>'
        '<Edge strokeStyle="2" fillStyle0="0" fillStyle1="0" edges="!2000 4000|6000 4000"/>'
    )
    doc.layer_frames["L"].append((0, shape(fills, strokes, edges), None))
    d, r = render(doc, "s3_stroke")
    c_round_tip = px(frame_png(d), 92, 100)    # 圆帽应覆盖 x=90..100
    c_round_mid = px(frame_png(d), 100, 100)
    c_butt_tip = px(frame_png(d), 92, 200)     # 平帽不覆盖 x<100
    c_butt_mid = px(frame_png(d), 100, 200)
    passed = (close(c_round_tip, (255, 0, 0)) and close(c_round_mid, (255, 0, 0))
              and is_bg(c_butt_tip, "#FFFFFF") and close(c_butt_mid, (0, 0, 255)))
    RESULTS["S3_stroke"] = {
        "ok": bool(r.get("ok") and passed),
        "samples": {"round_tip(92,100)": c_round_tip, "round_mid(100,100)": c_round_mid,
                    "butt_tip(92,200)": c_butt_tip, "butt_mid(100,200)": c_butt_mid},
        "sample_xml": '<SolidStroke scaleMode="normal" weight="20" caps="round" joins="round">',
        "conclusion": "caps/joins 属性生效" if passed else "caps/joins 未按预期生效",
    }
    return passed


# ------------------------------------------------------------------ S4 填充透明度
def s4_alpha():
    doc = Doc(640, 480, 24, "#FFFFFF")
    doc.layer("L")
    fills = '<FillStyle index="1"><SolidColor color="#FF0000" alpha="0.5"/></FillStyle>'
    strokes = ('<StrokeStyle index="1"><SolidStroke scaleMode="normal">'
               '<fill><SolidColor/></fill></SolidStroke></StrokeStyle>')
    edges = '<Edge fillStyle1="1" fillStyle0="0" edges="!2000 2000|4000 2000|4000 4000|2000 4000|2000 2000"/>'
    doc.layer_frames["L"].append((0, shape(fills, strokes, edges), None))
    d, r = render(doc, "s4_alpha")
    c = px(frame_png(d), 150, 150)
    # 透明底 + 50% 红 => (255,0,0,128)；合成到白底则是 (255,127,127)
    passed = bool(r.get("ok")) and c[0] > 240 and c[1] < 15 and 115 <= c[3] <= 140
    RESULTS["S4_alpha"] = {
        "ok": bool(passed), "bridge": r, "pixel(150,150)": c,
        "sample_xml": '<FillStyle index="1"><SolidColor color="#FF0000" alpha="0.5"/></FillStyle>',
        "conclusion": ("SolidColor alpha=0.5 生效（PNG alpha=128；合成到白底≈(255,127,127)）" if passed
                       else "alpha 属性未按 0~1 生效（检查像素值）"),
    }
    return passed


# ------------------------------------------------------------------ S5 even-odd 孔洞
def s5_evenodd():
    """6 个变体各占一帧：绕向（同/反）× 嵌套/重叠 × 单 Edge/双 Edge"""
    outer = "!2000 2000|8000 2000|8000 8000|2000 8000|2000 2000"          # 顺时针
    inner_cw = "!3000 3000|5000 3000|5000 5000|3000 5000|3000 3000"      # 顺时针（嵌套）
    inner_ccw = "!3000 3000|3000 5000|5000 5000|5000 3000|3000 3000"     # 逆时针（嵌套）
    ov_cw = "!5000 5000|9000 5000|9000 9000|5000 9000|5000 5000"         # 顺时针（重叠）
    ov_ccw = "!5000 5000|5000 9000|9000 9000|9000 5000|5000 5000"        # 逆时针（重叠）

    def e1(a, b):
        return f'<Edge fillStyle1="1" fillStyle0="0" edges="{a}{b}"/>'

    def e2(a, b):
        return (f'<Edge fillStyle1="1" fillStyle0="0" edges="{a}"/>'
                f'<Edge fillStyle1="1" fillStyle0="0" edges="{b}"/>')

    variants = [
        ("single_nested_cw", e1(outer, inner_cw), (200, 200)),
        ("single_nested_ccw", e1(outer, inner_ccw), (200, 200)),
        ("two_nested_cw", e2(outer, inner_cw), (200, 200)),
        ("two_nested_ccw", e2(outer, inner_ccw), (200, 200)),
        ("two_overlap_cw", e2(outer, ov_cw), (300, 300)),
        ("two_overlap_ccw", e2(outer, ov_ccw), (300, 300)),
    ]
    doc = Doc(640, 480, 24, "#FFFFFF")
    doc.layer("L")
    fills = '<FillStyle index="1"><SolidColor color="#FF0000"/></FillStyle>'
    strokes = ('<StrokeStyle index="1"><SolidStroke scaleMode="normal">'
               '<fill><SolidColor/></fill></SolidStroke></StrokeStyle>')
    for i, (name, edges, _pt) in enumerate(variants):
        doc.layer_frames["L"].append((i, shape(fills, strokes, edges), None))
    d, r = render(doc, "s5_evenodd", frames=len(variants))
    report = {}
    any_hole = False
    for i, (name, _edges, pt) in enumerate(variants):
        c_in = px(frame_png(d, i + 1), pt[0], pt[1])
        c_out = px(frame_png(d, i + 1), 120, 120)
        hole = c_in[3] == 0 or (c_in[0] < 30 and c_in[1] > 200)   # 透明或底色
        any_hole = any_hole or hole
        report[name] = {"probe": list(pt), "pixel": c_in, "outer_pixel": c_out,
                        "outer_filled": bool(c_out[3] > 200 and c_out[0] > 200),
                        "hole": bool(hole)}
    RESULTS["S5_evenodd"] = {
        "ok": bool(r.get("ok") and any_hole),
        "variants": report,
        "sample_xml": '<Edge fillStyle1="1" fillStyle0="0" edges="!outer...!inner..."/>',
        "conclusion": ("部分变体打洞，见 variants（绕向/单双 Edge 决定是否成孔）" if any_hole
                       else "所有变体重叠区均被填充，未观察到 even-odd 打洞"),
    }
    return any_hole


def main():
    os.makedirs(OUT, exist_ok=True)
    want = [a.upper() for a in sys.argv[1:]]
    table = [("S1", s1_rotation), ("S2", s2_easing), ("S3", s3_stroke),
             ("S4", s4_alpha), ("S5", s5_evenodd)]
    for tag, fn in table:
        if want and tag not in want:
            continue
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            RESULTS[tag + "_error"] = repr(e)
    rp = os.path.join(OUT, "spike_results.json")
    old = {}
    if os.path.exists(rp):
        try:
            old = json.load(open(rp, encoding="utf-8"))
        except Exception:
            old = {}
    old.update(RESULTS)
    json.dump(old, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    for k, v in RESULTS.items():
        if not isinstance(v, dict):
            print(k, "-> ERROR", v)
            continue
        print(k, "->", v.get("ok"), "|", v.get("conclusion", ""))
        if "samples" in v:
            print("   samples:", v["samples"])
        if "pixel(150,150)" in v:
            print("   pixel:", v["pixel(150,150)"])
        if "single_edge" in v:
            print("   single_edge:", v["single_edge"], " two_edges:", v["two_edges"])
        if "variants" in v:
            for kk, vv in v["variants"].items():
                if isinstance(vv, dict) and "x_at_frames_1_6_11_16_21" in vv:
                    print("   ", kk, vv["x_at_frames_1_6_11_16_21"])
                else:
                    print("   ", kk, vv)


if __name__ == "__main__":
    main()
