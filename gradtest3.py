"""
gradtest3.py —— 垂直渐变矩阵决定性实验
E1: b=c=k 旋转矩阵 + ty 定位   E2: 仅 d   E3: 仅 b + ty   E4: 仅 c + ty
矩形统一 (20, 20) 280x180（渐变应上深下浅竖直变化）
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import frame_xml, layer_xml, doc_xml, pack_fla, rect_edges

OUT = r"D:\an-toolkit\probe\gradtest3"
FLA = r"D:\an-toolkit\probe\gradtest3.fla"
W, H = 640, 480
STROKE_DEFAULT = ('<StrokeStyle index="1"><SolidStroke scaleMode="normal">'
                  '<fill><SolidColor/></fill></SolidStroke></StrokeStyle>')
ENT = ('<GradientEntry color="#0E7BD6" ratio="0"/>'
       '<GradientEntry color="#67C7F2" ratio="1"/>')

# 渐变带：gx=-16384 -> y=400twips(20px)   gx=16384 -> y=7600(380px)
k = 7200.0 / 32768.0
TY = 400 + 16384 * k


def rect_grad(mat):
    return (f'<DOMShape><fills><FillStyle index="1">'
            f'<LinearGradient><matrix><Matrix {mat}/></matrix>{ENT}</LinearGradient>'
            f'</FillStyle></fills><strokes>{STROKE_DEFAULT}</strokes>'
            f'<edges><Edge fillStyle1="1" edges="{rect_edges(20, 20, 280, 180)}"/></edges></DOMShape>')


def main():
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "gradtest3.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')

    tests = [
        ("E1_rot_full",  f'a="0" b="{k:.6f}" c="{-k:.6f}" d="0" tx="400" ty="{TY:.1f}"'),
        ("E2_only_d",    f'a="0" d="{k:.6f}" tx="400" ty="{TY:.1f}"'),
        ("E3_only_b",    f'a="0" b="{k:.6f}" d="0" tx="400" ty="{TY:.1f}"'),
        ("E4_only_c",    f'a="0" c="{-k:.6f}" d="0" tx="400" ty="{TY:.1f}"'),
    ]
    frames = ""
    for i, (name, mat) in enumerate(tests):
        frames += frame_xml(rect_grad(mat), i)
        print(i + 1, name, "mat=", mat)

    layers = layer_xml("grad_test", frames)
    xml = doc_xml(W, H, 24, "#FFFFFF", layers)
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)
    pack_fla(OUT, FLA, "gradtest3")
    print("built", FLA, os.path.getsize(FLA))


if __name__ == "__main__":
    main()
