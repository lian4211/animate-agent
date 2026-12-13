"""
build_verif.py —— 工具链集成验证工程
验证：遮罩层/被遮罩层 + 引导层/被引导层 + 动态文本 + AS3 帧脚本
120 帧，渲染多帧核对动画行为
"""
import os, sys, time, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import (ShapeBuilder, Draw, frame_xml, layer_xml, doc_xml,
                    pack_fla, ellipse_edges, rect_edges)

NS = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="http://ns.adobe.com/xfl/2008/"'
OUT = r"D:\an-toolkit\probe\verif"
FLA = r"D:\an-toolkit\probe\verif.fla"
W, H, FPS, TOTAL = 640, 480, 24, 120

AS3 = '''/* 集成验证：帧脚本 */
stage.addEventListener("click", function (e) { gotoAndPlay(1); });
trace("verif loaded: totalFrames=" + totalFrames);
'''


def iid():
    return uuid.uuid4().hex[:8] + "-" + uuid.uuid4().hex[:4] + "-0000-" + uuid.uuid4().hex[:12]


def symbol(name, inner, stype="movie clip"):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<DOMSymbolItem {NS} name="{name}" itemID="{iid()}" symbolType="{stype}" lastModified="{int(time.time())}">
  <timeline>
    <DOMTimeline name="{name}">
      <layers>
        <DOMLayer name="图层_1" color="#00FFFF" autoNamed="false">
          <frames>
            <DOMFrame index="0" keyMode="9728">
              <elements>{inner}</elements>
            </DOMFrame>
          </frames>
        </DOMLayer>
      </layers>
    </DOMTimeline>
  </timeline>
</DOMSymbolItem>
'''


def ball_symbol(name, color, r):
    shape = (f'<DOMShape>'
             f'<fills><FillStyle index="1"><SolidColor color="{color}"/></FillStyle></fills>'
             f'<strokes><StrokeStyle index="1"><SolidStroke scaleMode="normal">'
             f'<fill><SolidColor/></fill></SolidStroke></StrokeStyle></strokes>'
             f'<edges><Edge fillStyle1="1" edges="{ellipse_edges(0, 0, r, r)}"/></edges>'
             f'</DOMShape>')
    return symbol(name, shape)


def sym_instance(lib, x, y, name=None):
    nm = f' name="{name}"' if name else ""
    return (f'<DOMSymbolInstance libraryItemName="{lib}"{nm} symbolType="movie clip" '
            f'centerPoint3DX="{x}" centerPoint3DY="{y}">'
            f'<matrix><Matrix a="1" d="1" tx="{x}" ty="{y}"/></matrix>'
            f'</DOMSymbolInstance>')


def dyn_text(x, y, w, h, inst_name, chars, size, color, ps_face="MicrosoftYaHei"):
    return (f'<DOMDynamicText name="{inst_name}" width="{w}" height="{h}" '
            f'autoExpand="false" isSelectable="false" lineType="single line">'
            f'<matrix><Matrix a="1" d="1" tx="{x}" ty="{y}"/></matrix>'
            f'<textRuns><DOMTextRun><characters>{chars}</characters>'
            f'<textAttrs><DOMTextAttrs aliasText="false" lineHeight="{size*1.45:.1f}" '
            f'size="{size}" bitmapSize="{size*20}" face="{ps_face}" fillColor="{color}"/>'
            f'</textAttrs></DOMTextRun></textRuns></DOMDynamicText>')


def static_text(x, y, w, h, chars, size, color):
    return (f'<DOMStaticText width="{w}" height="{h}" autoExpand="false">'
            f'<matrix><Matrix a="1" d="1" tx="{x}" ty="{y}"/></matrix>'
            f'<textRuns><DOMTextRun><characters>{chars}</characters>'
            f'<textAttrs><DOMTextAttrs aliasText="false" lineHeight="{size*1.45:.1f}" '
            f'size="{size}" bitmapSize="{size*20}" face="MicrosoftYaHei" fillColor="{color}"/>'
            f'</textAttrs></DOMTextRun></textRuns></DOMStaticText>')


def frames2(kf_list):
    """关键帧序列 [(frame, elements_xml, tween?, pos...)] -> DOMFrame XML
    简化版：两段补间 (1->60, 60->120)，kf_list = [(f, x, y), ...]"""
    out = []
    for i, (f, xml, tween) in enumerate(kf_list):
        last = (i == len(kf_list) - 1)
        dur = (kf_list[i + 1][0] - f) if not last else 1
        attrs = f'index="{f-1}" duration="{dur}" keyMode="9728"'
        if tween and not last:
            attrs = f'index="{f-1}" duration="{dur}" keyMode="22017" tweenType="motion" motionTweenSnap="true"'
        out.append(f'<DOMFrame {attrs}><elements>{xml}</elements></DOMFrame>')
    return "".join(out)


def main():
    os.makedirs(os.path.join(OUT, "LIBRARY"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "verif.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')
    open(os.path.join(OUT, "LIBRARY", "sym_ball.xml"), "w", encoding="utf-8").write(
        ball_symbol("sym_ball", "#FF9F0A", 26))
    open(os.path.join(OUT, "LIBRARY", "sym_maskcircle.xml"), "w", encoding="utf-8").write(
        ball_symbol("sym_maskcircle", "#000000", 120))

    includes = "".join(
        f'<Include href="{n}.xml" itemIcon="1" loadImmediate="false" itemID="{iid()}" lastModified="{int(time.time())}"/>'
        for n in ("sym_ball", "sym_maskcircle"))

    # ---- 背景层（静态） ----
    sb = ShapeBuilder()
    d = Draw(sb)
    d.rect(0, 0, W, H, "#101820")
    d.rect(0, 380, W, 100, "#1B2A38")
    bg_frame = f'<DOMFrame index="0" duration="{TOTAL}" keyMode="9728"><elements>{sb.to_xml()}</elements></DOMFrame>'

    # ---- 小球沿引导层（被引导） ----
    ball_kf = [(1, sym_instance("sym_ball", 80, 100, "ball_mc"), True),
               (60, sym_instance("sym_ball", 320, 300, "ball_mc"), True),
               (120, sym_instance("sym_ball", 580, 120, "ball_mc"), False)]
    ball_frames = frames2(ball_kf)

    # ---- 引导层（曲线用折线近似） ----
    sb2 = ShapeBuilder()
    d2 = Draw(sb2)
    d2.line(80, 100, 200, 180, "#00FF00", 1)
    d2.line(200, 180, 320, 300, "#00FF00", 1)
    d2.line(320, 300, 460, 240, "#00FF00", 1)
    d2.line(460, 240, 580, 120, "#00FF00", 1)
    guide_frame = f'<DOMFrame index="0" duration="{TOTAL}" keyMode="9728"><elements>{sb2.to_xml()}</elements></DOMFrame>'

    # ---- 被遮罩层：彩色条纹 ----
    sb3 = ShapeBuilder()
    d3 = Draw(sb3)
    for i, c in enumerate(["#FF3B30", "#FF9F0A", "#FFD60A", "#34C759", "#007AFF", "#BF5AF2"]):
        d3.rect(0, 60 + i * 60, W, 62, c)
    masked_frame = f'<DOMFrame index="0" duration="{TOTAL}" keyMode="9728"><elements>{sb3.to_xml()}</elements></DOMFrame>'

    # ---- 遮罩层：黑色大圆上下移动（补间） ----
    mask_kf = [(1, sym_instance("sym_maskcircle", 320, 100), True),
               (60, sym_instance("sym_maskcircle", 320, 380), True),
               (120, sym_instance("sym_maskcircle", 320, 100), False)]
    mask_frames = frames2(mask_kf)

    # ---- 文本层 ----
    ui_frame = (f'<DOMFrame index="0" duration="{TOTAL}" keyMode="9728"><elements>'
                f'{dyn_text(24, 14, 420, 34, "txtTitle", "工具链集成验证", 22, "#FFFFFF")}'
                f'{dyn_text(24, 44, 500, 26, "txtStatus", "遮罩+引导+文本+AS3", 14, "#9AC7E8")}'
                f'{static_text(452, 44, 180, 26, "Static 文本", 14, "#6E8CA0")}'
                f'</elements></DOMFrame>')

    # ---- AS3 层 ----
    as3_frame = (f'<DOMFrame index="0" duration="{TOTAL}" keyMode="9728"><elements/>'
                 f'<Actionscript><script><![CDATA[{AS3}]]></script></Actionscript>'
                 f'</DOMFrame>')

    # 层顺序（顶->底）：索引即 DOMLayer 顺序
    # 0 AS3_代码 | 1 ui_文本 | 2 mask_遮罩(mask) | 3 test_被遮罩(parent=2)
    # 4 guide_引导(guide) | 5 char_小球(parent=4) | 6 bg_背景
    layers = (
        layer_xml("AS3_代码", as3_frame, color="#9933CC") + "\n" +
        layer_xml("ui_文本", ui_frame, color="#FFCC00") + "\n" +
        layer_xml("mask_遮罩", mask_frames, color="#FF3366", layer_type="mask") + "\n" +
        layer_xml("test_被遮罩", masked_frame, color="#33FF66", parent_index=2) + "\n" +
        layer_xml("guide_引导", guide_frame, color="#66CCFF", layer_type="guide") + "\n" +
        layer_xml("char_小球", ball_frames, color="#FF6600", parent_index=4) + "\n" +
        layer_xml("bg_背景", bg_frame, color="#00FFFF")
    )
    xml = doc_xml(W, H, FPS, "#101820", layers).replace("<symbols/>", f"<symbols>{includes}</symbols>")
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)

    pack_fla(OUT, FLA, "verif")
    print("built", FLA, os.path.getsize(FLA), "bytes")


if __name__ == "__main__":
    main()
