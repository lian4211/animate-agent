"""
smoke_test.py —— anbuild 统一 API 冒烟测试
一次验证：元件/位图/文本/补间/遮罩/引导/AS3 全链路
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anbuild import Doc, Draw
from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe", "smoke")
FLA = os.path.join(OUT, "smoke.fla")


def main():
    doc = Doc(640, 480, 24, "#101820")

    # 元件（矢量）
    doc.symbol_shape("sym_ball", lambda d: d.ellipse(0, 0, 26, 26, "#FF9F0A"))
    doc.symbol_shape("sym_mask", lambda d: d.ellipse(0, 0, 110, 110, "#000000"))
    doc.symbol_shape("sym_bar", lambda d: d.rect(-320, -180, 640, 360, "#007AFF"))

    # 位图
    png = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "assets", "smoke_img.png")
    if not os.path.exists(png):
        os.makedirs(os.path.dirname(png), exist_ok=True)
        im = Image.new("RGB", (160, 120))
        px = im.load()
        for y in range(120):
            for x in range(160):
                px[x, y] = (40 + x // 2, 90 + y // 2, 150)
        d = ImageDraw.Draw(im)
        d.ellipse([45, 25, 115, 95], fill=(255, 200, 60))
        d.text((10, 6), "Pillow", fill=(255, 255, 255))
        im.save(png)
    doc.symbol_bitmap("smoke_img", png)

    # 图层（顶->底）
    doc.layer("AS3_代码", color="#9933CC")
    doc.layer("ui_文本", color="#FFCC00")
    doc.layer("mask_圆", color="#FF3366")
    doc.layer("fx_被遮罩", color="#33FF66")
    doc.layer("guide_线", color="#66CCFF")
    doc.layer("char_球", color="#FF6600")
    doc.layer("ui_位图", color="#FF66FF")
    doc.layer("bg_背景", color="#00FFFF")
    doc.mask("mask_圆", "fx_被遮罩")
    doc.guide("guide_线", "char_球")

    # 背景
    doc.shape_at("bg_背景", lambda d: d.rect(0, 0, 640, 480, "#16222E"))
    doc.shape_at("bg_背景", lambda d: d.rect(0, 380, 640, 100, "#22384A"))

    # 位图实例
    doc.place("ui_位图", "smoke_img", 140, 85, name="bmA")
    doc.place("ui_位图", "smoke_img", 470, 330, name="bmB", sx=1.2, sy=1.2)

    # 小球沿引导线补间
    doc.place("char_球", "sym_ball", 80, 100, name="ball_mc")
    doc.keyframe("char_球", 60); doc.move("char_球", 60, 320, 300)
    doc.tween("char_球", 1)
    doc.keyframe("char_球", 120); doc.move("char_球", 120, 580, 120)
    doc.tween("char_球", 60)

    # 遮罩圆补间
    doc.place("mask_圆", "sym_mask", 320, 100)
    doc.keyframe("mask_圆", 60); doc.move("mask_圆", 60, 320, 380)
    doc.tween("mask_圆", 1)
    doc.keyframe("mask_圆", 120); doc.move("mask_圆", 120, 320, 100)
    doc.tween("mask_圆", 60)

    # 被遮罩条纹
    doc.shape_at("fx_被遮罩", lambda d: [d.rect(0, 60 + i * 60, 640, 62, c)
                                         for i, c in enumerate(
        ["#FF3B30", "#FF9F0A", "#FFD60A", "#34C759", "#007AFF", "#BF5AF2"])])

    # 引导线
    doc.shape_at("guide_线", lambda d: [d.line(80, 100, 200, 180, "#00FF00", 1),
                                        d.line(200, 180, 320, 300, "#00FF00", 1),
                                        d.line(320, 300, 460, 240, "#00FF00", 1),
                                        d.line(460, 240, 580, 120, "#00FF00", 1)])

    # 文本
    doc.text("ui_文本", 24, 14, "统一 API 冒烟测试", 22, "#FFFFFF", name="txtTitle")
    doc.text("ui_文本", 24, 44, "全能力集成", 14, "#9AC7E8", name="txtStatus")

    # AS3
    doc.as3("AS3_代码", '/* smoke */\ntrace("smoke ok, frames=" + totalFrames);\nstop();')

    doc.save(FLA, total_frames=120)
    print("built", FLA, os.path.getsize(FLA), "bytes")

    r = doc.publish_and_render()
    print("bridge:", r)
    if r.get("ok"):
        doc.verify_swf()


if __name__ == "__main__":
    main()
