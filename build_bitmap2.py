"""
build_bitmap2.py —— 位图通道验证 v3（结构完全对照 Animate 真实输出）
只省略 bitmapDataHRef（.dat 私有缓存），看 Animate 是否能从 href 的 PNG 加载。
"""
import os, sys, time, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import doc_xml, layer_xml, pack_fla

OUT = r"D:\an-toolkit\probe\bmtest2"
FLA = r"D:\an-toolkit\probe\bmtest2.fla"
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


def main():
    os.makedirs(os.path.join(OUT, "bin"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "LIBRARY"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "META-INF"), exist_ok=True)
    open(os.path.join(OUT, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT, "bmtest2.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')
    png = os.path.join(OUT, "bin", PNG_NAME)
    make_png(png)
    import shutil
    shutil.copy(png, os.path.join(OUT, "LIBRARY", PNG_NAME))

    iid = uuid.uuid4().hex[:8] + "-" + uuid.uuid4().hex[:4] + "-0000-" + uuid.uuid4().hex[:12]
    media_item = (f'<DOMBitmapItem name="{ITEM_NAME}" itemID="{iid}" '
                  f'sourceExternalFilepath="{png.replace(chr(92), "/")}" '
                  f'sourceLastImported="{int(time.time())}" '
                  f'externalFileCRC32="{os.path.getsize(png)}" externalFileSize="{os.path.getsize(png)}" '
                  f'allowSmoothing="true" originalCompressionType="lossless" quality="50" '
                  f'href="{PNG_NAME}" frameRight="4000" frameBottom="3000"/>')

    frame = (f'<DOMFrame index="0" keyMode="9728"><elements>'
             f'<DOMBitmapInstance libraryItemName="{ITEM_NAME}">'
             f'<matrix><Matrix tx="140" ty="85"/></matrix></DOMBitmapInstance>'
             f'<DOMBitmapInstance libraryItemName="{ITEM_NAME}">'
             f'<matrix><Matrix a="1.2" d="1.2" tx="370" ty="255"/></matrix></DOMBitmapInstance>'
             f'</elements></DOMFrame>')
    layers = layer_xml("art_位图", frame, color="#FF66FF")
    xml = doc_xml(W, H, 24, "#202028", layers)
    xml = xml.replace("     <media/>", "     <media>\n          " + media_item + "\n     </media>")
    open(os.path.join(OUT, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)

    pack_fla(OUT, FLA, "bmtest2")
    print("built", FLA, os.path.getsize(FLA), "bytes")


if __name__ == "__main__":
    main()
