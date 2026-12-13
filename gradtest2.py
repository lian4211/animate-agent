"""
gradtest2.py —— 渐变矩阵语义变体实验（一次 6 帧全覆盖）
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import frame_xml, layer_xml, doc_xml, pack_fla, rect_edges, ellipse_edges

OUT = r"D:\an-toolkit\probe\gradtest2"
FLA = r"D:\an-toolkit\probe\gradtest2.fla"
W, H = 640, 480

STROKE_DEFAULT = ('<StrokeStyle index="1"><SolidStroke scaleMode="normal">'
                  '<fill><SolidColor/></fill></SolidStroke></StrokeStyle>')

ENT = ('<GradientEntry color="#0E7BD6" ratio="0"/>'
       '<GradientEntry color="#67C7F2" ratio="1"/>')


def rect_at(x, y, grad_xml):
    return (f'<DOMShape><fills><FillStyle index="1">{grad_xml}</FillStyle></fills>'
            f'<strokes>{STROKE_DEFAULT}</strokes>'
            f'<edges><Edge fillStyle1="1" edges="{rect_edges(x, y, 280, 180)}"/></edges></DOMShape>')


def variants():
    k = 180 * 20 / 32768.0
    out = {}
    out["v1_plain"] = ('<LinearGradient><matrix><Matrix a="1" d="1"/></matrix>' + ENT + '</LinearGradient>', (20, 20))
    out["v2_full_attrs"] = ('<LinearGradient><matrix><Matrix a="1" b="0" c="0" d="1" tx="0" ty="0"/></matrix>' + ENT + '</LinearGradient>', (320, 20))
    # 垂直：渐变->形状（小系数）
    out["v3_vert_small"] = (f'<LinearGradient><matrix><Matrix a="0" b="{k:.6f}" c="{-k:.6f}" d="0" tx="0" ty="0"/></matrix>' + ENT + '</LinearGradient>', (20, 220))
    # 垂直：形状->渐变（大系数）
    bigk = 4000 * 20 / 360.0
    out["v4_vert_big"] = (f'<LinearGradient><matrix><Matrix a="0" b="{bigk:.6f}" c="{-bigk:.6f}" d="0" tx="0" ty="0"/></matrix>' + ENT + '</LinearGradient>', (320, 220))
    # 带偏移的垂直小系数（tx=0 ty=240px*20=4800 处起点）
    out["v5_vert_offset"] = (f'<LinearGradient><matrix><Matrix a="0" b="{k:.6f}" c="{-k:.6f}" d="0" tx="0" ty="0"/></matrix>' + ENT + '</LinearGradient>', (20, 420))
    out["v6_radial_plain"] = ('<RadialGradient><matrix><Matrix a="1" d="1"/></matrix>' + ENT + '</RadialGradient>', (320, 420))
    return out


def main():
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "gradtest2.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')

    frames = ""
    for i, (name, (gx, pos)) in enumerate(sorted(variants().items())):
        frames += frame_xml(rect_at(pos[0], pos[1], gx), i)
        print(i + 1, name, pos)

    layers = layer_xml("grad_test", frames)
    xml = doc_xml(W, H, 24, "#FFFFFF", layers)
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)
    pack_fla(OUT, FLA, "gradtest2")
    print("built", FLA, os.path.getsize(FLA))


if __name__ == "__main__":
    main()
