"""
gradtest.py —— 渐变矩阵对照实验
帧1: solid 对照 | 帧2: linear 无矩阵 | 帧3: linear 带矩阵 | 帧4: stroke-only 圆
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import frame_xml, layer_xml, doc_xml, pack_fla, ellipse_edges, rect_edges

OUT = r"D:\an-toolkit\probe\gradtest"
FLA = r"D:\an-toolkit\probe\gradtest.fla"
W, H = 640, 480


def solid_rect():
    return (f'<DOMShape><fills><FillStyle index="1"><SolidColor color="#FF3B30"/></FillStyle></fills>'
            f'<strokes><StrokeStyle index="1"><SolidStroke scaleMode="normal">'
            f'<fill><SolidColor/></fill></SolidStroke></StrokeStyle></strokes>'
            f'<edges><Edge fillStyle1="1" edges="{rect_edges(20, 20, 280, 200)}"/></edges></DOMShape>')


def grad_rect(grad_xml, y_off):
    return (f'<DOMShape><fills><FillStyle index="1">{grad_xml}</FillStyle></fills>'
            f'<strokes><StrokeStyle index="1"><SolidStroke scaleMode="normal">'
            f'<fill><SolidColor/></fill></SolidStroke></StrokeStyle></strokes>'
            f'<edges><Edge fillStyle1="1" edges="{rect_edges(320, y_off, 280, 200)}"/></edges></DOMShape>')


def stroke_circle():
    """只有描边、无填充的圆 —— 验证 stroke-only 边"""
    st = ('<strokes><StrokeStyle index="1"><SolidStroke scaleMode="normal" weight="30">'
          '<fill><SolidColor color="#FFFFFF"/></fill></SolidStroke></StrokeStyle></strokes>')
    return (f'<DOMShape><fills><FillStyle index="1"><SolidColor/></FillStyle></fills>'
            f'{st}'
            f'<edges><Edge strokeStyle="1" edges="{ellipse_edges(180, 360, 100, 80)}"/></edges></DOMShape>')


def linear_plain():
    return ('<LinearGradient><matrix><Matrix a="1" d="1"/></matrix>'
            '<GradientEntry color="#0E7BD6" ratio="0"/>'
            '<GradientEntry color="#67C7F2" ratio="1"/></LinearGradient>')


def linear_matrix():
    # 垂直渐变：矩形 (320, 240) 280x200 → 中心 y 240~440
    k = 200 * 20 / 32768.0
    a, b, c, d = 0.0, k, -k, 0.0
    tx = 320 * 20 + 16384 * a
    ty = 240 * 20 + 16384 * b
    return (f'<LinearGradient><matrix>'
            f'<Matrix a="{a}" b="{b}" c="{c}" d="{d}" tx="{tx}" ty="{ty}"/></matrix>'
            '<GradientEntry color="#0E7BD6" ratio="0"/>'
            '<GradientEntry color="#67C7F2" ratio="1"/></LinearGradient>')


def main():
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "gradtest.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')

    frames = (
        frame_xml(solid_rect(), 0) +
        frame_xml(grad_rect(linear_plain(), 20), 1) +
        frame_xml(grad_rect(linear_matrix(), 240), 2) +
        frame_xml(stroke_circle(), 3)
    )
    layers = layer_xml("grad_test", frames)
    xml = doc_xml(W, H, 24, "#FFFFFF", layers)
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)
    pack_fla(OUT, FLA, "gradtest")
    print("built", FLA, os.path.getsize(FLA))


if __name__ == "__main__":
    main()
