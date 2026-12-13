"""
build_bitmap.py —— 位图导入通道验证（v2：media 内联结构）
XFL 规范：位图条目内联在 DOMDocument.xml 的 <media>，PNG 文件在 bin/，
不进 LIBRARY/（symbol 专用），也不进 symbols Include。
"""
import os, sys, time, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import doc_xml, layer_xml, pack_fla

OUT = r"D:\an-toolkit\probe\bmtest"
FLA = r"D:\an-toolkit\probe\bmtest.fla"
W, H = 640, 480

PNG_NAME = "bm_test.png"
ITEM_NAME = "bm_test.png"


def make_png(path):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (200, 150))
    px = im.load()
    for y in range(150):
        for x in range(200):
            px[x, y] = (int(30 + x * 0.9), int(80 + y * 1.1), 180 + (x + y) // 8)
    d = ImageDraw.Draw(im)
    d.ellipse([60, 35, 140, 115], fill=(255, 214, 10))
    d.text((12, 8), "Pillow Render", fill=(255, 255, 255))
    im.save(path, "PNG")
    print("png", path)


def media_item_xml():
    return (f'<DOMBitmapItem name="{ITEM_NAME}" '
            f'sourceExternalFilepath="./bin/{PNG_NAME}" '
            f'sourceLastImported="{int(time.time())}" sourceIsExternalFile="true" '
            f'quality="50" allowSmoothing="true" useImportedJPEGQuality="false" '
            f'bitDepth="32" width="200" height="150"/>')


def main():
    os.makedirs(os.path.join(OUT, "bin"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "bmtest.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')
    make_png(os.path.join(OUT, "bin", PNG_NAME))

    frame = (f'<DOMFrame index="0" keyMode="9728"><elements>'
             f'<DOMBitmapInstance libraryItemName="{ITEM_NAME}" '
             f'centerPoint3DX="240" centerPoint3DY="160">'
             f'<matrix><Matrix a="1" d="1" tx="140" ty="85"/></matrix>'
             f'</DOMBitmapInstance>'
             f'<DOMBitmapInstance libraryItemName="{ITEM_NAME}" '
             f'centerPoint3DX="470" centerPoint3DY="330">'
             f'<matrix><Matrix a="1.2" d="1.2" tx="370" ty="255"/></matrix>'
             f'</DOMBitmapInstance>'
             f'</elements></DOMFrame>')
    layers = layer_xml("art_位图", frame, color="#FF66FF")
    xml = doc_xml(W, H, 24, "#202028", layers)
    xml = xml.replace("     <media/>", "     <media>\n          " + media_item_xml() + "\n     </media>")
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)

    pack_fla(OUT, FLA, "bmtest")
    print("built", FLA, os.path.getsize(FLA), "bytes")


if __name__ == "__main__":
    main()
