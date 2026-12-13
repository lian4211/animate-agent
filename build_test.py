"""
build_test.py —— 验证 xflgen v2：三色形状 + 样式表模型
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import (ShapeBuilder, Draw, frame_xml, layer_xml, doc_xml, pack_fla)

OUT = r"D:\an-toolkit\probe\test3"
FLA = r"D:\an-toolkit\probe\test3.fla"
W, H, FPS = 640, 480, 24


def main():
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "test3.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')

    sb = ShapeBuilder()
    d = Draw(sb)
    d.rect(60, 60, 140, 90, "#FF3B30")
    d.ellipse(430, 130, 90, 60, "#34C759")
    d.poly([(320, 260), (240, 380), (400, 380)], "#007AFF")
    d.line(60, 420, 400, 460, "#FFD60A", 6)

    frames = frame_xml(sb.to_xml())
    layers = layer_xml("图形", frames)
    xml = doc_xml(W, H, FPS, "#FFFFFF", layers)
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)

    pack_fla(OUT, FLA, "test3")
    print("built", FLA, os.path.getsize(FLA), "bytes")


if __name__ == "__main__":
    main()
