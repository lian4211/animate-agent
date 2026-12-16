"""
smoke_character.py —— 角色端到端验收样例

P0（变换与造型保真）：分件 SVG（描边/渐变/透明度/孔洞/圆角）-> symbol_svg 关节注册
        -> place(rot)/move(rot)/tween(easing) 绕关节旋转挥手 + 点头
P1（绑定与形变烘焙）：10+ 关节 Rig（FK + 2-bone IK）-> 行走循环 + 挥手 + 口型曝光表
        -> rig.bake 逐帧烘焙（静止段折叠）-> 编译渲染 -> SWF/像素/矩阵断言

用法：
    set ANIMATE_EXE=<Animate.exe>
    python smoke_character.py [--stage p0|p1|all] [--baseline]
退出码：0 = 全部断言通过；1 = 有断言失败。
"""
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from anbuild import Doc  # noqa: E402
from geom import Mat  # noqa: E402
from rig import Rig, mirror_pose  # noqa: E402
from PIL import Image  # noqa: E402

W, H, FPS = 640, 480, 24


# ================================================================ 通用断言
class Checks:
    def __init__(self):
        self.items = []

    def add(self, name, cond, detail=""):
        self.items.append({"name": name, "pass": bool(cond), "detail": str(detail)})
        return bool(cond)

    @property
    def ok(self):
        return all(c["pass"] for c in self.items)

    def dump(self):
        for c in self.items:
            print(("PASS " if c["pass"] else "FAIL ") + c["name"]
                  + ("  " + c["detail"] if c["detail"] else ""))
        return self.ok


def px(png, x, y):
    return Image.open(png).convert("RGBA").getpixel((int(x), int(y)))


def is_orange(c):
    return c[3] > 200 and c[0] > 200 and 110 <= c[1] <= 200 and c[2] < 80


def is_blue(c):
    return c[3] > 200 and c[2] > c[0] + 20


def is_skin(c):
    return c[3] > 200 and c[0] > 220 and 180 <= c[1] <= 235 and 120 <= c[2] <= 200


def is_bg(c):
    return c[3] == 0 or (c[0] < 40 and c[1] < 40 and c[2] < 50)


def frame_png(out_dir, n):
    p = os.path.join(out_dir, "render_out%04d.png" % n)
    if os.path.exists(p):
        return p
    p1 = os.path.join(out_dir, "render_out.png")
    return p1 if (n == 1 and os.path.exists(p1)) else p


def clear_stale(out_dir):
    """渲染前清掉上一轮的 swf / 帧 PNG，避免桥超时后误读旧产物判 PASS"""
    if not os.path.isdir(out_dir):
        return
    for fn in os.listdir(out_dir):
        if fn.startswith("render_out") and fn.endswith(".png") or fn.endswith(".swf"):
            try:
                os.remove(os.path.join(out_dir, fn))
            except OSError:
                pass


def changed_ratio(png_a, png_b, box=None):
    ia = Image.open(png_a).convert("RGBA")
    ib = Image.open(png_b).convert("RGBA")
    pa, pb = ia.load(), ib.load()
    x0, y0, x1, y1 = box or (0, 0, ia.width, ia.height)
    cnt = tot = 0
    for y in range(y0, y1, 2):
        for x in range(x0, x1, 2):
            tot += 1
            if pa[x, y] != pb[x, y]:
                cnt += 1
    return cnt / max(1, tot)


# ================================================================ P0
P0_OUT = os.path.join(HERE, "probe", "character_p0")
P0_FLA = os.path.join(P0_OUT, "character_p0.fla")
P0_SVG = os.path.join(HERE, "assets", "char_p0.svg")
P0_TOTAL = 60


def build_p0():
    os.makedirs(P0_OUT, exist_ok=True)
    doc = Doc(W, H, FPS, "#101820")
    warnings = []
    doc.symbol_svg("sym_body", P0_SVG, part="body", origin=(100, 120), tol=0.02, warnings=warnings)
    doc.symbol_svg("sym_head", P0_SVG, part="head", origin=(100, 117), tol=0.02, warnings=warnings)
    doc.symbol_svg("sym_arm", P0_SVG, part="arm", origin=(100, 120), tol=0.02, warnings=warnings)

    doc.layer("char_arm", color="#FF6600")
    doc.layer("char_head", color="#FFCC00")
    doc.layer("char_body", color="#3399FF")

    doc.place("char_body", "sym_body", 320, 190, name="body")

    doc.place("char_head", "sym_head", 320, 187, name="head")
    doc.keyframe("char_head", 30)
    doc.move("char_head", 30, rot=-10, name="head")
    doc.tween("char_head", 1, easing="inout")
    doc.keyframe("char_head", 60)
    doc.move("char_head", 60, rot=0, name="head")
    doc.tween("char_head", 30, easing="inout")

    doc.place("char_arm", "sym_arm", 352, 190, rot=0, name="arm")
    for f, ang in ((16, -140), (31, -100), (46, -140)):
        doc.keyframe("char_arm", f)
        doc.move("char_arm", f, rot=ang, name="arm")
    doc.tween("char_arm", 1, easing="out")
    doc.tween("char_arm", 16, easing="inout")
    doc.tween("char_arm", 31, easing="inout")
    doc.keyframe("char_arm", 60)
    doc.move("char_arm", 60, rot=0, name="arm")
    doc.tween("char_arm", 46, easing="in")

    doc.layer("AS3_代码", color="#9933CC")
    doc.as3("AS3_代码", '/* character p0 */\nstop();')
    doc.save(P0_FLA, total_frames=P0_TOTAL)
    return doc, warnings


def run_p0(baseline=False):
    print("=== P0 变换与造型保真 ===")
    doc, warnings = build_p0()
    print("built", P0_FLA, os.path.getsize(P0_FLA), "bytes; svg warnings:", warnings)
    clear_stale(P0_OUT)
    r = doc.publish_and_render(render_dir=P0_OUT, timeout=120)
    print("bridge:", r)
    from swfparse import parse_info
    info = parse_info(doc.stage_dir + ".swf")
    print(f"swf: frames={info['frames']} fps={info['fps']} stage={info['stage']} tags={info['tags']}")
    ck = Checks()
    ck.add("swf_frames==60", info["frames"] == P0_TOTAL, info["frames"])
    ck.add("swf_fps==24", abs(info["fps"] - FPS) < 0.01, info["fps"])
    ck.add("stage==640x480", info["stage"] == ((0, 0), (W * 20, H * 20)), info["stage"])
    ck.add("DefineSprite>=3", info["tags"].get("DefineSprite", 0) >= 3, info["tags"].get("DefineSprite"))
    ck.add("bridge ok", r.get("ok"), r)

    c1 = px(frame_png(P0_OUT, 1), 352, 230)
    ck.add("f1 arm hangs down (352,230) orange", is_orange(c1), c1)
    ck.add("f16 arm left original position", is_bg(px(frame_png(P0_OUT, 16), 352, 230)),
           px(frame_png(P0_OUT, 16), 352, 230))
    ck.add("f16 raised arm visible at (381,155)", is_orange(px(frame_png(P0_OUT, 16), 381, 155)),
           px(frame_png(P0_OUT, 16), 381, 155))
    ck.add("f31 arm still raised", is_bg(px(frame_png(P0_OUT, 31), 352, 230)),
           px(frame_png(P0_OUT, 31), 352, 230))
    ck.add("f60 arm back down", is_orange(px(frame_png(P0_OUT, 60), 352, 230)),
           px(frame_png(P0_OUT, 60), 352, 230))
    cb = px(frame_png(P0_OUT, 1), 320, 265)
    ck.add("body gradient blue at (320,265)", is_blue(cb), cb)
    ch = px(frame_png(P0_OUT, 1), 320, 155)
    ck.add("head face at (320,155)", ch[3] > 200 and ch[0] > 200 and ch[1] > 150, ch)
    ring_c = px(frame_png(P0_OUT, 1), 320, 210)
    ring_b = px(frame_png(P0_OUT, 1), 320, 200)
    ck.add("evenodd ring hole shows body blue", is_blue(ring_c), ring_c)
    ck.add("evenodd ring itself yellow", ring_b[0] > 200 and ring_b[1] > 180 and ring_b[2] < 100, ring_b)
    r1_16 = changed_ratio(frame_png(P0_OUT, 1), frame_png(P0_OUT, 16))
    ck.add("f1 vs f16 changed pixels > 0.5%", r1_16 > 0.005, f"ratio={r1_16:.4f}")

    ok = ck.dump()
    report = {"ok": ok, "swf": {k: v for k, v in info.items() if k != "raw"},
              "checks": ck.items, "svg_warnings": warnings, "bridge": r}
    json.dump(report, open(os.path.join(P0_OUT, "report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    if baseline:
        import visreg
        res = visreg.save_baseline(P0_FLA, os.path.join(P0_OUT, "visreg_baseline"))
        print("visreg baseline:", json.dumps(res, ensure_ascii=False)[:160])
    return ok


# ================================================================ P1
P1_OUT = os.path.join(HERE, "probe", "character_p1")
P1_FLA = os.path.join(P1_OUT, "character_p1.fla")
P1_SVG = os.path.join(HERE, "assets", "char_p1.svg")
P1_TOTAL = 72

# SVG 关节坐标（与 assets/char_p1.svg 对应）
P1_SYMBOLS = {
    # part: (symbol_name, origin_x, origin_y)
    "torso": ("sym_torso", 120, 110),
    "head": ("sym_head", 120, 108),
    "upper_arm_L": ("sym_upper_arm_L", 94, 122),
    "lower_arm_L": ("sym_lower_arm_L", 94, 178),
    "upper_arm_R": ("sym_upper_arm_R", 146, 122),
    "lower_arm_R": ("sym_lower_arm_R", 146, 178),
    "thigh_L": ("sym_thigh_L", 109, 210),
    "shin_L": ("sym_shin_L", 109, 274),
    "thigh_R": ("sym_thigh_R", 131, 210),
    "shin_R": ("sym_shin_R", 131, 274),
}
MOUTH_SYMBOLS = {
    "mouth_idle": ("sym_mouth_idle", 120, 90),
    "mouth_A": ("sym_mouth_A", 120, 90),
    "mouth_O": ("sym_mouth_O", 120, 90),
    "mouth_E": ("sym_mouth_E", 120, 90),
}

# 行走循环四个关键姿势（FK 角度差，度；正 = 顺时针）
WALK_A = {"hip_L": 26, "knee_L": -12, "hip_R": -24, "knee_R": 12,
          "shoulder_L": -24, "elbow_L": -18, "shoulder_R": 24, "elbow_R": -22, "head": 0}
WALK_B = {"hip_L": 4, "knee_L": -34, "hip_R": -4, "knee_R": 0,
          "shoulder_L": -6, "elbow_L": -12, "shoulder_R": 6, "elbow_R": -14, "head": 0}
WALK_C = mirror_pose(WALK_A)
WALK_D = mirror_pose(WALK_B)
STAND = {"hip_L": 0, "knee_L": 0, "hip_R": 0, "knee_R": 0,
         "shoulder_L": 0, "elbow_L": 0, "shoulder_R": 0, "elbow_R": 0, "head": 0}

TALK = {1: "mouth_idle", 49: "mouth_idle", 52: "mouth_A", 55: "mouth_idle",
        58: "mouth_O", 61: "mouth_A", 64: "mouth_E", 67: "mouth_O",
        70: "mouth_A", 72: "mouth_idle"}
MOUTH_OFFSET = (0, -18)     # 嘴中心相对头关节的偏移（SVG: (120,90) vs (120,108)）


def build_p1():
    os.makedirs(P1_OUT, exist_ok=True)
    doc = Doc(W, H, FPS, "#101820")
    warnings = []
    for part, (sym, ox, oy) in P1_SYMBOLS.items():
        doc.symbol_svg(sym, P1_SVG, part=part, origin=(ox, oy), tol=0.02, warnings=warnings)
    for part, (sym, ox, oy) in MOUTH_SYMBOLS.items():
        doc.symbol_svg(sym, P1_SVG, part=part, origin=(ox, oy), tol=0.02, warnings=warnings)

    # 口型图层先建（顶层）；其余 part 图层由 rig.bake 按 parts 顺序创建
    doc.layer("face_mouth", color="#FF66AA")

    rig = Rig()
    rig.joint("pelvis", at=(320, 260))
    rig.joint("chest", parent="pelvis", at=(0, -100))
    rig.joint("head", parent="chest", at=(0, -2))
    rig.joint("shoulder_L", parent="chest", at=(-26, 12))
    rig.joint("elbow_L", parent="shoulder_L", at=(0, 56))
    rig.joint("wrist_L", parent="elbow_L", at=(0, 54))
    rig.joint("shoulder_R", parent="chest", at=(26, 12))
    rig.joint("elbow_R", parent="shoulder_R", at=(0, 56))
    rig.joint("wrist_R", parent="elbow_R", at=(0, 54))
    rig.joint("hip_L", parent="pelvis", at=(-11, 0))
    rig.joint("knee_L", parent="hip_L", at=(0, 64))
    rig.joint("ankle_L", parent="knee_L", at=(0, 62))
    rig.joint("hip_R", parent="pelvis", at=(11, 0))
    rig.joint("knee_R", parent="hip_R", at=(0, 64))
    rig.joint("ankle_R", parent="knee_R", at=(0, 62))

    # z 序：头/手臂在前，躯干居中，腿在后
    rig.part("head", "sym_head", joint="head", layer="char_head")
    rig.part("upper_arm_R", "sym_upper_arm_R", joint="shoulder_R", layer="arm_R_up")
    rig.part("lower_arm_R", "sym_lower_arm_R", joint="elbow_R", layer="arm_R_lo")
    rig.part("upper_arm_L", "sym_upper_arm_L", joint="shoulder_L", layer="arm_L_up")
    rig.part("lower_arm_L", "sym_lower_arm_L", joint="elbow_L", layer="arm_L_lo")
    rig.part("torso", "sym_torso", joint="chest", layer="char_torso")
    rig.part("thigh_R", "sym_thigh_R", joint="hip_R", layer="leg_R_up")
    rig.part("shin_R", "sym_shin_R", joint="knee_R", layer="leg_R_lo")
    rig.part("thigh_L", "sym_thigh_L", joint="hip_L", layer="leg_L_up")
    rig.part("shin_L", "sym_shin_L", joint="knee_L", layer="leg_L_lo")

    # ---- 行走循环：2 个 24 帧周期（帧 1..49）
    rig.key(1, angles=WALK_A, root=(0, 0), easing="inout")
    rig.key(7, angles=WALK_B, root=(0, -6), easing="inout")
    rig.key(13, angles=WALK_C, root=(0, 0), easing="inout")
    rig.key(19, angles=WALK_D, root=(0, -6), easing="inout")
    rig.key(25, angles=WALK_A, root=(0, 0), easing="inout")
    rig.key(31, angles=WALK_B, root=(0, -6), easing="inout")
    rig.key(37, angles=WALK_C, root=(0, 0), easing="inout")
    rig.key(43, angles=WALK_D, root=(0, -6), easing="inout")
    rig.key(49, angles=WALK_A, root=(0, 0), easing="inout")

    # ---- 站立 + 抬手挥动（帧 55..67 用 2-bone IK 把右手腕送到目标点）+ 说话口型
    rig.key(55, angles=dict(STAND, shoulder_L=-10, elbow_L=-10, head=8),
            root=(0, 0), ik={"wrist_R": ((392, 132), 1)}, easing="inout")
    rig.key(61, angles=dict(STAND, shoulder_L=-10, elbow_L=-10, head=8),
            root=(0, 0), ik={"wrist_R": ((404, 126), 1)}, easing="inout")
    rig.key(67, angles=dict(STAND, shoulder_L=-10, elbow_L=-10, head=8),
            root=(0, 0), ik={"wrist_R": ((392, 132), 1)}, easing="inout")
    rig.key(72, angles=dict(STAND, wrist_R=0), root=(0, 0))

    # 口型曝光表（跟随 head 关节矩阵）
    mapping = {}
    for f, name in TALK.items():
        sym = MOUTH_SYMBOLS[name][0]        # 曝光表引用的是元件名（sym_mouth_xxx）
        mapping[f] = (sym, MOUTH_OFFSET[0], MOUTH_OFFSET[1])
    rig.expose("face_mouth", mapping, follow="head")

    stats = rig.bake(doc, total_frames=P1_TOTAL, step=1, easing="inout")

    doc.layer("AS3_代码", color="#9933CC")
    doc.as3("AS3_代码", '/* character p1 */\nstop();')
    doc.save(P1_FLA, total_frames=P1_TOTAL)
    return doc, rig, stats, warnings


def _matrix_of(inst_xml):
    m = re.search(r'<Matrix ([^>]*)/>', inst_xml).group(1)
    return {k: float(v) for k, v in re.findall(r'(\w+)="([^"]*)"', m)}


def run_p1(baseline=False):
    print("=== P1 绑定与形变烘焙 ===")
    doc, rig, stats, warnings = build_p1()
    print("built", P1_FLA, os.path.getsize(P1_FLA), "bytes; svg warnings:", warnings)
    print("bake stats:", stats)
    clear_stale(P1_OUT)
    r = doc.publish_and_render(render_dir=P1_OUT, timeout=180)
    print("bridge:", r)
    from swfparse import parse_info
    info = parse_info(doc.stage_dir + ".swf")
    print(f"swf: frames={info['frames']} fps={info['fps']} stage={info['stage']} "
          f"size={info['actual']} tags={info['tags']}")

    ck = Checks()
    ck.add("bridge ok", r.get("ok"), r)
    ck.add("swf_frames==72", info["frames"] == P1_TOTAL, info["frames"])
    ck.add("swf_fps==24", abs(info["fps"] - FPS) < 0.01, info["fps"])
    ck.add("stage==640x480", info["stage"] == ((0, 0), (W * 20, H * 20)), info["stage"])
    ck.add("DefineSprite>=10", info["tags"].get("DefineSprite", 0) >= 10, info["tags"].get("DefineSprite"))
    ck.add("swf size < 200KB", info["actual"] < 200 * 1024, info["actual"])
    ck.add("bake folded static frames", stats["folded"] > 0, stats["folded"])
    ck.add("rig joint count >= 12", len(rig.joints) >= 12, len(rig.joints))

    # 每层关键帧数（静止段折叠效果）
    kf_counts = {name: len(doc.layer_frames[name]) for name in doc.layer_frames}
    print("keyframes per layer:", kf_counts)
    ck.add("torso layer folded (<72 keyframes)", kf_counts["char_torso"] < P1_TOTAL, kf_counts["char_torso"])
    ck.add("mouth layer == %d keys" % len(TALK), kf_counts["face_mouth"] == len(TALK), kf_counts["face_mouth"])

    # ---- 行走循环：帧 1 与帧 13 腿部区域应有明显差异（左右腿互换）
    leg_box = (250, 290, 420, 400)
    r_walk = changed_ratio(frame_png(P1_OUT, 1), frame_png(P1_OUT, 13), leg_box)
    ck.add("walk: leg region differs f1 vs f13", r_walk > 0.01, f"ratio={r_walk:.4f}")

    # ---- 挥手：帧 55 右手腕到达 IK 目标 (392,132) 附近 -> 皮肤色
    ck.add("f1 hand at (392,132) is background (arm down)",
           is_bg(px(frame_png(P1_OUT, 1), 392, 132)), px(frame_png(P1_OUT, 1), 392, 132))
    c_hand = px(frame_png(P1_OUT, 55), 392, 132)
    ck.add("f55 IK hand at (392,132) is skin", is_skin(c_hand), c_hand)
    ck.add("f61 hand moved to (404,126)", is_skin(px(frame_png(P1_OUT, 61), 404, 126)),
           px(frame_png(P1_OUT, 61), 404, 126))
    ck.add("f72 hand back down (392,132) background",
           is_bg(px(frame_png(P1_OUT, 72), 392, 132)), px(frame_png(P1_OUT, 72), 392, 132))

    # ---- 口型曝光表：帧 1 闭嘴（深色），帧 52 张嘴（亮红内腔），且随头部旋转
    c_idle = px(frame_png(P1_OUT, 1), 320, 141)
    c_open = px(frame_png(P1_OUT, 52), 320, 141)
    ck.add("f1 mouth idle dark", c_idle[3] > 200 and c_idle[0] < 160, c_idle)
    ck.add("f52 mouth_A inner bright", c_open[3] > 200 and c_open[0] > 190 and c_open[1] > 80, c_open)
    r_talk = changed_ratio(frame_png(P1_OUT, 1), frame_png(P1_OUT, 52), (295, 130, 345, 155))
    ck.add("talk: mouth region changes f1 vs f52", r_talk > 0.01, f"ratio={r_talk:.4f}")

    # ---- 解析 XFL 断言：右前臂（arm_R_lo）矩阵角度在挥手阶段变化
    def angle_at(frame):
        inst = next(x for idx, x, _ in doc.layer_frames["arm_R_lo"] if idx == frame - 1)
        a = _matrix_of(inst)
        return math.degrees(math.atan2(a["b"], a["a"]))
    ang1, ang55, ang61, ang67 = angle_at(1), angle_at(55), angle_at(61), angle_at(67)
    ck.add("arm_R_lo angle differs at wave keys",
           abs(ang55 - ang1) > 20 and abs(ang61 - ang55) > 2, f"{ang1:.1f}/{ang55:.1f}/{ang61:.1f}")
    # 帧 55 手腕世界位置 == IK 目标（由 bake 前矩阵解算校验）
    w55 = rig.matrices_at(55)["wrist_R"].apply((0, 0))
    ck.add("IK wrist reaches target at f55", abs(w55[0] - 392) < 0.5 and abs(w55[1] - 132) < 0.5,
           f"({w55[0]:.2f},{w55[1]:.2f})")

    ok = ck.dump()
    report = {"ok": ok, "swf": {k: v for k, v in info.items() if k != "raw"},
              "bake": stats, "keyframes_per_layer": kf_counts,
              "checks": ck.items, "svg_warnings": warnings, "bridge": r}
    json.dump(report, open(os.path.join(P1_OUT, "report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    if baseline:
        import visreg
        res = visreg.save_baseline(P1_FLA, os.path.join(P1_OUT, "visreg_baseline"))
        print("visreg baseline:", json.dumps(res, ensure_ascii=False)[:160])
    return ok


def main():
    args = sys.argv[1:]
    stage = "all"
    if "--stage" in args:
        stage = args[args.index("--stage") + 1]
    baseline = "--baseline" in args
    results = {}
    if stage in ("p0", "all"):
        results["p0"] = run_p0(baseline)
    if stage in ("p1", "all"):
        results["p1"] = run_p1(baseline)
    ok = all(results.values())
    print("RESULT:", {k: ("PASS" if v else "FAIL") for k, v in results.items()})
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
