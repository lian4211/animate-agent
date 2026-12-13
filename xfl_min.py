"""
xfl_min.py —— 最小 XFL 生成器（可行性验证）
目的：证明可以完全绕过 JSFL，直接生成 .fla 让 Animate 编译。
"""
import os, zipfile, uuid, shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(ROOT, "probe")
FLA = os.path.join(OUT_DIR, "min.fla")
PS_TEMPLATE = os.environ.get(
    "AN_TOOLKIT_PS_TEMPLATE",
    os.path.join(ROOT, "assets", "PublishSettings.xml"))

W, H, FPS = 640, 480, 24


def tw(px):
    """像素 -> twips"""
    return int(round(px * 20))


def rect_edges(x, y, w, h):
    """矩形边：!起点|角|角|角|回起点"""
    a, b = tw(x), tw(y)
    c, d = tw(x + w), tw(y + h)
    return f"!{a} {b}|{c} {b}|{c} {d}|{a} {d}|{a} {b}"


def doc_xml():
    guid = uuid.uuid4().hex.upper()
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<DOMDocument xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="http://ns.adobe.com/xfl/2008/" width="{W}" height="{H}" frameRate="{FPS}" backgroundColor="#FFFFFF" currentTimeline="1" xflVersion="2.971" creatorInfo="Adobe Animate" platform="Windows" versionInfo="Saved by Animate Windows 20.0 build 17400" majorVersion="20" buildNumber="17400" nextSceneIdentifier="2" playOptionsPlayLoop="false" playOptionsPlayPages="false" playOptionsPlayFrameActions="false" filetypeGUID="DD0DDBBF-5BEF-45B2-9F24-A3048D2A676F" fileGUID="{guid}">
     <media/>
     <symbols/>
     <timelines>
          <DOMTimeline name="\u573a\u666f 1">
               <layers>
                    <DOMLayer name="\u56fe\u5c42 1" color="#4FFF4F" current="true" isSelected="true" autoNamed="false">
                         <frames>
                              <DOMFrame index="0" keyMode="9728">
                                   <elements>
                                        <DOMShape>
                                             <fills>
                                                  <FillStyle index="1">
                                                       <SolidColor color="#FF0000"/>
                                                  </FillStyle>
                                             </fills>
                                             <edges>
                                                  <Edge fillStyle1="1" edges="{rect_edges(50, 50, 120, 80)}"/>
                                             </edges>
                                        </DOMShape>
                                   </elements>
                              </DOMFrame>
                         </frames>
                    </DOMLayer>
               </layers>
          </DOMTimeline>
     </timelines>
</DOMDocument>
'''


def build():
    if os.path.isdir(OUT_DIR):
        shutil.rmtree(OUT_DIR, ignore_errors=True)
    os.makedirs(OUT_DIR)

    open(os.path.join(OUT_DIR, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
    open(os.path.join(OUT_DIR, "min.xfl"), "w", encoding="utf-8").write("PROXY-CS5")
    open(os.path.join(OUT_DIR, "DOMDocument.xml"), "w", encoding="utf-8").write(doc_xml())
    if os.path.exists(PS_TEMPLATE):
        ps = open(PS_TEMPLATE, "r", encoding="utf-8").read()
        ps = ps.replace("TEMPLATE.swf", "min.swf").replace("TEMPLATE.html", "min.html")
        open(os.path.join(OUT_DIR, "PublishSettings.xml"), "w", encoding="utf-8").write(ps)

    os.makedirs(os.path.join(OUT_DIR, "META-INF"), exist_ok=True)
    open(os.path.join(OUT_DIR, "META-INF", "metadata.xml"), "w", encoding="utf-8").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<metadata/>\n')

    # 打包：mimetype 必须第一个且 STORED
    if os.path.exists(FLA):
        os.remove(FLA)
    z = zipfile.ZipFile(FLA, "w", zipfile.ZIP_DEFLATED)
    zi = zipfile.ZipInfo("mimetype")
    zi.compress_type = zipfile.ZIP_STORED
    z.writestr(zi, "application/vnd.adobe.xfl")
    for rel in ["min.xfl", "DOMDocument.xml", "PublishSettings.xml", "META-INF/metadata.xml"]:
        z.write(os.path.join(OUT_DIR, rel), rel)
    z.close()
    print("built", FLA, os.path.getsize(FLA), "bytes")


if __name__ == "__main__":
    build()
