"""
smoke_character.py —— 角色端到端验收样例（P0：变换与造型保真）

验证链路：分件 SVG（描边/渐变/透明度/孔洞/圆角/变换）
        -> symbol_svg 以关节为注册点生成元件
        -> place(rot)/move(rot)/tween(easing) 绕关节旋转挥手 + 点头
        -> 打包 FLA -> Animate 编译发布 SWF + 逐帧 PNG
        -> swfparse 审计 + 像素断言 + visreg 基线

用法：
    set ANIMATE_EXE=<Animate.exe>
    python smoke_character.py [--baseline]     # --baseline 时额外建立 visreg 基线
退出码：0 = 全部断言通过；1 = 有断言失败。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from anbuild import Doc  # noqa: E402
from PIL import Image  # noqa: E402

OUT = os.path.join(HERE, "probe", "character_p0")
FLA = os.path.join(OUT, "character_p0.fla")
SVG = os.path.join(HERE, "assets", "char_p0.svg")

W, H, FPS, TOTAL = 640, 480, 24, 60

# 布局参数（舞台坐标）
BODY_AT = (320, 190)       # 身体注册点 = 颈部（身体顶部中心）
HEAD_AT = (320, 187)       # 头部注册点 = 脖子关节
ARM_AT = (352, 190)        # 手臂注册点 = 右肩关节


def build():
    os.makedirs(OUT, exist_ok=True)
    doc = Doc(W, H, FPS, "#101820")

    # 1) 分件 SVG -> 元件（注册点 = 关节；tol=0.02 精修曲线）
    warnings = []
    doc.symbol_svg("sym_body", SVG, part="body", origin=(100, 120), tol=0.02, warnings=warnings)
    doc.symbol_svg("sym_head", SVG, part="head", origin=(100, 117), tol=0.02, warnings=warnings)
    doc.symbol_svg("sym_arm", SVG, part="arm", origin=(100, 120), tol=0.02, warnings=warnings)

    # 2) 图层（顶 -> 底）
    doc.layer("char_arm", color="#FF6600")
    doc.layer("char_head", color="#FFCC00")
    doc.layer("char_body", color="#3399FF")

    # 3) 身体：静止
    doc.place("char_body", "sym_body", *BODY_AT, name="body")

    # 4) 头部：点头（绕脖子关节旋转，缓入缓出）
    doc.place("char_head", "sym_head", *HEAD_AT, name="head")
    doc.keyframe("char_head", 30)
    doc.move("char_head", 30, rot=-10, name="head")
    doc.tween("char_head", 1, easing="inout")
    doc.keyframe("char_head", 60)
    doc.move("char_head", 60, rot=0, name="head")
    doc.tween("char_head", 30, easing="inout")

    # 5) 手臂：挥手循环（负角度 = 向上抬，绕肩关节旋转）
    doc.place("char_arm", "sym_arm", *ARM_AT, rot=0, name="arm")
    for f, ang, ease in ((16, -140, "out"), (31, -100, "inout"), (46, -140, "out")):
        doc.keyframe("char_arm", f)
        doc.move("char_arm", f, rot=ang, name="arm")
    doc.tween("char_arm", 1, easing="out")
    doc.tween("char_arm", 16, easing="inout")
    doc.tween("char_arm", 31, easing="inout")
    doc.keyframe("char_arm", 60)
    doc.move("char_arm", 60, rot=0, name="arm")
    doc.tween("char_arm", 46, easing="in")

    # 6) AS3 帧脚本（保持工具链 AS3 能力覆盖）
    doc.layer("AS3_代码", color="#9933CC")
    doc.as3("AS3_代码", '/* character p0 */\nstop();')

    doc.save(FLA, total_frames=TOTAL)
    return doc, warnings


# ---------------------------------------------------------------- 断言工具
def px(png, x, y):
    im = Image.open(png).convert("RGBA")
    return im.getpixel((int(x), int(y)))


def is_orange(c):
    return c[3] > 200 and c[0] > 200 and 110 <= c[1] <= 200 and c[2] < 80


def is_bg(c):
    return c[3] == 0 or (c[0] < 40 and c[1] < 40 and c[2] < 50)


def is_blue(c):
    return c[3] > 200 and c[2] > c[0] + 20


def main():
    want_baseline = "--baseline" in sys.argv
    doc, warnings = build()
    print("built", FLA, os.path.getsize(FLA), "bytes")
    print("svg warnings:", warnings)

    r = doc.publish_and_render(render_dir=OUT, timeout=120)
    print("bridge:", r)
    assert r.get("ok"), f"bridge failed: {r}"

    # swfparse 审计
    from swfparse import parse_info
    info = parse_info(doc.stage_dir + ".swf")
    frames = info["frames"]
    fps = info["fps"]
    stage = info["stage"]
    tags = info["tags"]
    print(f"swf: frames={frames} fps={fps} stage={stage} tags={tags}")

    checks = []

    def check(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    check("swf_frames==60", frames == TOTAL, f"frames={frames}")
    check("swf_fps==24", abs((fps or 0) - FPS) < 0.01, f"fps={fps}")
    check("stage==640x480", stage == ((0, 0), (W * 20, H * 20)), f"stage={stage}")
    check("DefineSprite>=3", tags.get("DefineSprite", 0) >= 3, f"sprite={tags.get('DefineSprite')}")
    check("PlaceObject2 present", tags.get("PlaceObject2", 0) > 0, f"po2={tags.get('PlaceObject2')}")

    def frame_png(n):
        p = os.path.join(OUT, "render_out%04d.png" % n)
        return p

    # 帧 1：手臂自然下垂 -> (352, 230) 应为橙色；肩部附近无手臂遮挡
    c1 = px(frame_png(1), 352, 230)
    check("f1 arm hangs down (352,230) orange", is_orange(c1), str(c1))
    # 帧 16：手臂抬起 -> 原位应露出背景；抬起的臂段出现在 (385,160) 附近
    c16_old = px(frame_png(16), 352, 230)
    check("f16 arm left original position", is_bg(c16_old), str(c16_old))
    # 帧 16：手臂抬起 -140°：中线局部 (0,45) -> 世界 (352+0.643*45, 190-0.766*45) ≈ (381,155)
    c16_new = px(frame_png(16), 381, 155)
    check("f16 raised arm visible at (381,155)", is_orange(c16_new), str(c16_new))
    # 帧 31：手臂半抬（-100°）-> 原位仍空
    c31 = px(frame_png(31), 352, 230)
    check("f31 arm still raised", is_bg(c31), str(c31))
    # 帧 60：手臂回到下垂
    c60 = px(frame_png(60), 352, 230)
    check("f60 arm back down", is_orange(c60), str(c60))

    # 身体渐变（蓝）在 (320, 260)；头部肤色在 (320, 155)；腮红半透明在 (306, 160) 附近
    cb = px(frame_png(1), 320, 265)
    check("body gradient blue at (320,265)", is_blue(cb), str(cb))
    ch = px(frame_png(1), 320, 155)
    check("head face at (320,155)", ch[3] > 200 and ch[0] > 200 and ch[1] > 150, str(ch))
    # 身体上的 evenodd 环形装饰：中心 (320, 210) 为孔洞（露出身体渐变），环上为黄色
    ring_center = px(frame_png(1), 320, 210)
    ring_body = px(frame_png(1), 320, 200)
    check("evenodd ring hole shows body blue", is_blue(ring_center), str(ring_center))
    check("evenodd ring itself yellow", ring_body[0] > 200 and ring_body[1] > 180 and ring_body[2] < 100,
          str(ring_body))

    # 帧间差异：挥手阶段应有变化像素
    def changed_ratio(a, b):
        ia = Image.open(frame_png(a)).convert("RGBA")
        ib = Image.open(frame_png(b)).convert("RGBA")
        pa, pb = ia.load(), ib.load()
        cnt = 0
        for y in range(0, H, 2):
            for x in range(0, W, 2):
                if pa[x, y] != pb[x, y]:
                    cnt += 1
        return cnt / ((W // 2) * (H // 2))

    r1_16 = changed_ratio(1, 16)
    check("f1 vs f16 changed pixels > 0.5%", r1_16 > 0.005, f"ratio={r1_16:.4f}")

    ok = True
    for name, passed, detail in checks:
        print(("PASS " if passed else "FAIL ") + name + ("  " + detail if detail else ""))
        ok = ok and passed

    report = {"ok": ok,
              "swf": {k: v for k, v in info.items() if k != "raw"},
              "checks": [{"name": n, "pass": p, "detail": d} for n, p, d in checks],
              "svg_warnings": warnings, "bridge": r}
    json.dump(report, open(os.path.join(OUT, "report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    if want_baseline:
        import visreg
        import bridge as br
        br.kill_animate()
        res = visreg.save_baseline(FLA, os.path.join(OUT, "visreg_baseline"))
        print("visreg baseline:", json.dumps(res, ensure_ascii=False)[:200])

    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
