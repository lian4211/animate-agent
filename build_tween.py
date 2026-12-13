"""
build_tween.py —— 工具链四件套验证：元件 + 双段补间 + 多图层 + AS3
产出 demo.fla，验证在 Animate 中呈现正常工程形态
"""
import os, sys, uuid, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import (ShapeBuilder, Draw, frame_xml, layer_xml, doc_xml,
                    pack_fla, ellipse_edges, rect_edges)

NS = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="http://ns.adobe.com/xfl/2008/"'
OUT = r"D:\an-toolkit\probe\demo"
FLA = r"D:\an-toolkit\probe\demo.fla"
W, H, FPS, TOTAL = 640, 480, 24, 60


def item_id():
    u = uuid.uuid4()
    return f"{u.hex[:8]}-{u.hex[8:12]}-0000{u.hex[12:16] if False else ''}" or u.hex


def symbol_ball():
    """元件：sym_ball（movie clip，蓝色圆，注册点在圆心）"""
    inner = (f'<DOMShape>'
             f'<fills><FillStyle index="1"><SolidColor color="#4A9DD0"/></FillStyle></fills>'
             f'<strokes><StrokeStyle index="1"><SolidStroke scaleMode="normal">'
             f'<fill><SolidColor/></fill></SolidStroke></StrokeStyle></strokes>'
             f'<edges><Edge fillStyle1="1" edges="{ellipse_edges(0, 0, 30, 30)}"/></edges>'
             f'</DOMShape>')
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<DOMSymbolItem {NS} name="sym_ball" itemID="{uuid.uuid4().hex[:8]}-{uuid.uuid4().hex[:4]}-0000-{uuid.uuid4().hex[:12]}" symbolType="movie clip" lastModified="{int(time.time())}">
  <timeline>
    <DOMTimeline name="sym_ball">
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


def sym_instance(tx, ty):
    return (f'<DOMSymbolInstance libraryItemName="sym_ball" name="ball_mc" '
            f'symbolType="movie clip" centerPoint3DX="{tx}" centerPoint3DY="{ty}">'
            f'<matrix><Matrix a="1.0" d="1.0" tx="{tx}" ty="{ty}"/></matrix>'
            f'</DOMSymbolInstance>')


AS3 = '''/* demo：工具链验证工程
   小球左右往返 + 点击跳回，60 帧 */
import flash.events.MouseEvent;

stage.addEventListener(MouseEvent.CLICK, function (e:MouseEvent):void {
    gotoAndPlay(1);
});
trace("demo loaded, totalFrames=" + totalFrames);
'''


def main():
    os.makedirs(os.path.join(OUT, "LIBRARY"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "demo.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')
    open(os.path.join(OUT, "LIBRARY", "sym_ball.xml"), "w", encoding="utf-8").write(symbol_ball())

    include = ('<Include href="sym_ball.xml" itemIcon="1" loadImmediate="false" '
               f'itemID="{uuid.uuid4().hex[:8]}-{uuid.uuid4().hex[:4]}-0000-000000000000" lastModified="{int(time.time())}"/>')

    # --- 背景层（形状，1 帧延伸 60） ---
    sb = ShapeBuilder()
    d = Draw(sb)
    d.rect(0, 0, W, H, "#E8F4FB")
    d.rect(0, 380, W, 100, "#CFE8F5")
    bg_frame = f'<DOMFrame index="0" duration="{TOTAL}" keyMode="9728"><elements>{sb.to_xml()}</elements></DOMFrame>'

    # --- 小球层（元件实例 + 双段补间） ---
    # 段1: 帧1(100,240) -> 帧30(500,240)；段2: 帧31(500,240) -> 帧60(100,240)
    ball_frames = (
        f'<DOMFrame index="0" duration="29" keyMode="22017" tweenType="motion" motionTweenSnap="true">'
        f'<elements>{sym_instance(100, 240)}</elements></DOMFrame>'
        f'<DOMFrame index="29" duration="1" keyMode="9728">'
        f'<elements>{sym_instance(500, 240)}</elements></DOMFrame>'
        f'<DOMFrame index="30" duration="29" keyMode="22017" tweenType="motion" motionTweenSnap="true">'
        f'<elements>{sym_instance(500, 240)}</elements></DOMFrame>'
        f'<DOMFrame index="59" duration="1" keyMode="9728">'
        f'<elements>{sym_instance(100, 240)}</elements></DOMFrame>'
    )

    # --- AS3 层 ---
    as3_frame = (f'<DOMFrame index="0" duration="{TOTAL}" keyMode="9728">'
                 f'<elements/>'
                 f'<Actionscript><script><![CDATA[{AS3}]]></script></Actionscript>'
                 f'</DOMFrame>')

    layers = (
        layer_xml("AS3_代码", as3_frame, color="#9933CC") + "\n" +
        layer_xml("char_小球", ball_frames, color="#FF6600") + "\n" +
        layer_xml("bg_背景", bg_frame, color="#00FFFF")
    )
    xml = doc_xml(W, H, FPS, "#FFFFFF", layers).replace("<symbols/>", f"<symbols>{include}</symbols>")
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)

    pack_fla(OUT, FLA, "demo")
    print("built", FLA, os.path.getsize(FLA), "bytes")


if __name__ == "__main__":
    main()
