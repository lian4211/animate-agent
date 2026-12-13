"""
xfl_analyze.py —— XFL (.fla) 结构分析器
用途：解析 Animate 工程的 XFL 内部结构，输出可读报告。
      既是逆向调研工具，也是后续工具链的审计/校验模块。
"""
import sys, os, zipfile, io, re
import xml.etree.ElementTree as ET

NS = "{http://ns.adobe.com/xfl/2008/}"


def fix_name(raw):
    try:
        return raw.encode("cp437").decode("gbk")
    except Exception:
        return raw


def load_fla(path):
    """读取 .fla（ZIP）或已解包的 XFL 目录，返回 {文件名: bytes}"""
    out = {}
    if os.path.isdir(path):
        for dirpath, dirs, fs in os.walk(path):
            for f in fs:
                full = os.path.join(dirpath, f)
                rel = os.path.relpath(full, path).replace("\\", "/")
                key = "/".join(fix_name(p) for p in rel.split("/"))
                try:
                    out[key] = open(full, "rb").read()
                except Exception:
                    pass
        return out

    z = zipfile.ZipFile(path)
    for info in z.infolist():
        name = fix_name(info.filename)
        try:
            out[name] = z.read(info)
        except Exception:
            pass
    return out


def parse(xml_bytes):
    return ET.fromstring(xml_bytes)


def doc_info(root):
    a = root.attrib
    return {
        "width": a.get("width"), "height": a.get("height"),
        "fps": a.get("frameRate"), "bg": a.get("backgroundColor"),
        "xfl": a.get("xflVersion"), "ver": a.get("majorVersion"),
    }


def walk_layers(timeline):
    layers = []
    node = timeline.find(f"{NS}layers")
    if node is None:
        return layers
    for i, lay in enumerate(node.findall(f"{NS}DOMLayer")):
        layers.append({
            "i": i,
            "name": lay.get("name"),
            "type": lay.get("layerType") or "normal",
            "parent": lay.get("parentLayerIndex"),
            "locked": lay.get("locked") == "true",
            "visible": lay.get("visible") != "false",
            "el": lay,
        })
    return layers


def walk_frames(lay_el):
    frames = []
    fn = lay_el.find(f"{NS}frames")
    if fn is None:
        return frames
    for f in fn.findall(f"{NS}DOMFrame"):
        els = []
        en = f.find(f"{NS}elements")
        if en is not None:
            for e in en:
                tag = e.tag.replace(NS, "")
                els.append({
                    "tag": tag,
                    "name": e.get("name"),
                    "lib": e.get("libraryItemName"),
                    "type": e.get("symbolType"),
                })
        acts = ""
        an = f.find(f"{NS}actionscript")
        if an is not None:
            sc = an.find(f"{NS}script")
            if sc is not None and sc.text:
                acts = sc.text
        frames.append({
            "index": int(f.get("index", 0)),
            "duration": int(f.get("duration", 1)),
            "tween": f.get("tweenType"),
            "key": f.get("keyMode"),
            "label": f.get("name"),
            "els": els,
            "as": acts,
            "el": f,
        })
    return frames


def analyze(path, verbose=True):
    files = load_fla(path)
    dom_key = next((k for k in files if k.endswith("DOMDocument.xml")), None)
    root = parse(files[dom_key])

    info = doc_info(root)
    tls = root.find(f"{NS}timelines")
    timeline = tls.find(f"{NS}DOMTimeline") if tls is not None else None

    symbols = []
    sn = root.find(f"{NS}symbols")
    if sn is not None:
        for inc in sn.findall(f"{NS}Include"):
            symbols.append(inc.get("href"))

    print("=" * 72)
    print(f"FILE  {os.path.basename(path)}   ({os.path.getsize(path)/1024:.0f} KB)")
    print(f"DOC   {info['width']}x{info['height']} @{info['fps']}fps  bg={info['bg']}  "
          f"xfl={info['xfl']} major={info['ver']}")
    print(f"SYMS  {len(symbols)} 个")

    layers = walk_layers(timeline)
    print(f"LAYER {len(layers)} 层")

    stat = {"tween": 0, "mask": 0, "guided": 0, "instance": 0,
            "shape": 0, "text": 0, "as": 0, "frames": 0}

    for L in layers:
        frames = walk_frames(L["el"])
        if not frames:
            print(f"  [{L['i']:2d}] {L['name']:<14} type={L['type']:<8} (空)")
            continue
        last = frames[-1]
        total = last["index"] + last["duration"]
        tw = [f for f in frames if f["tween"]]
        stat["frames"] = max(stat["frames"], total)
        if L["type"] == "mask":
            stat["mask"] += 1
        if L["type"] == "guide":
            stat["guided"] += 1
        stat["tween"] += len(tw)

        flags = []
        if not L["visible"]:
            flags.append("hidden")
        if L["locked"]:
            flags.append("locked")
        if L["parent"]:
            flags.append(f"parent={L['parent']}")

        print(f"  [{L['i']:2d}] {L['name']:<14} type={L['type']:<8} "
              f"frames={total:<5} kf={len(frames):<3} tw={len(tw):<3} {' '.join(flags)}")

        for f in frames:
            for e in f["els"]:
                if e["tag"] == "DOMSymbolInstance":
                    stat["instance"] += 1
                elif e["tag"] == "DOMShape":
                    stat["shape"] += 1
                elif e["tag"] == "DOMText":
                    stat["text"] += 1
            if f["as"]:
                stat["as"] += 1
                lines = [x for x in f["as"].splitlines() if x.strip()]
                print(f"        AS3 @frame{f['index']+1}: {len(f['as'])} 字符 / {len(lines)} 行")

    print(f"STAT  frames={stat['frames']} tweenSeg={stat['tween']} mask={stat['mask']} "
          f"guide={stat['guided']} inst={stat['instance']} shape={stat['shape']} "
          f"text={stat['text']} as3Frames={stat['as']}")
    return {"info": info, "layers": layers, "stat": stat, "files": files, "symbols": symbols}


if __name__ == "__main__":
    for p in sys.argv[1:]:
        try:
            analyze(p)
        except Exception as e:
            print(f"ERROR {p}: {e}")
