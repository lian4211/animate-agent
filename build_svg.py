"""
build_svg.py —— SVG -> FLA 全流程测试
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import frame_xml, layer_xml, doc_xml, pack_fla
from svg_doc import transcribe

OUT = r"D:\an-toolkit\probe\svgtest"
FLA = r"D:\an-toolkit\probe\svgtest.fla"
SVG = r"D:\an-toolkit\test_scene.svg"
W, H, FPS = 640, 480, 24


def main():
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "svgtest.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')

    sb_shapes = transcribe(SVG, W, H, None)
    sb = sb_shapes.shape
    print("fills:", len(sb.fills), "strokes:", len(sb.strokes), "edges:", len(sb.edges))

    frames = frame_xml(sb.to_xml())
    layers = layer_xml("art_矢量转录", frames, color="#00FF66")
    xml = doc_xml(W, H, FPS, "#FFFFFF", layers)
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)

    pack_fla(OUT, FLA, "svgtest")
    print("built", FLA, os.path.getsize(FLA), "bytes")


if __name__ == "__main__":
    main()
