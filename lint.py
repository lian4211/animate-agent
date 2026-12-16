# -*- coding: utf-8 -*-
"""lint.py —— 生成后的 XFL 目录静态预检（纯 Python，不需要启动 Animate）。

检查三类「编译能过、但运行时画面出问题」的隐患：

1. 文本元素（DOMDynamicText / DOMStaticText）：Animate 运行时会用播放端字体栅格化，
   文本元件刚出场常闪一帧。建议改用 vectext.emit_text 转成矢量字形。
2. 补间跨度内多实例 alpha 不一致：Animate 对同一图层、同一补间跨度内的多个实例，
   补间帧的 alpha **全部按第一个实例的轨迹**插值（scale 不受影响），
   到关键帧帧才各用各的 alpha —— 不同 alpha 轨迹同跨度时每个关键帧处亮度跳变（闪烁）。
   修法：把不同 alpha 轨迹拆到不同图层，或让同跨度所有实例 alpha 一致。
3. 补间跨度起止关键帧的实例名集合不一致：补间按实例名匹配，名字不同会导致补间断裂。

用法：
    python lint.py <xfl_dir>            # 例：python lint.py probe/my_build
    from lint import lint; r = lint("probe/my_build"); r["issues"]
"""
import os
import sys
import xml.etree.ElementTree as ET

NS = "{http://ns.adobe.com/xfl/2008/}"
TEXT_TAGS = ("DOMDynamicText", "DOMStaticText")


def _strip(tag):
    return tag.split("}")[-1]


def _inst_info(el):
    """返回 [(tag, name, alpha_or_None)]（直接子元素中的实例/文本）"""
    out = []
    for ch in el:
        t = _strip(ch.tag)
        if t in ("DOMSymbolInstance", "DOMBitmapInstance"):
            nm = ch.get("name") or ""
            alpha = 1.0
            for c in ch:
                if _strip(c.tag) == "color":
                    for cc in c:
                        if _strip(cc.tag) == "Color" and cc.get("alphaMultiplier") is not None:
                            alpha = round(float(cc.get("alphaMultiplier")), 4)
            out.append((t, nm, alpha))
        elif t in TEXT_TAGS:
            out.append((t, ch.get("name") or "", None))
    return out


def lint(path):
    """扫描 XFL 目录（或单个 xml 文件），返回
    {"text_elements": int, "motion_spans": int, "issues": [str], "ok": bool}"""
    if os.path.isfile(path):
        files = [path]
    else:
        files = []
        for root, _, fs in os.walk(path):
            for f in fs:
                if f.endswith(".xml"):
                    files.append(os.path.join(root, f))
    issues = []
    text_hits = 0
    spans = 0
    for fp in files:
        try:
            tree = ET.parse(fp)
        except Exception:
            continue
        root = tree.getroot()
        name = os.path.basename(fp)
        for el in root.iter():
            if _strip(el.tag) in TEXT_TAGS:
                text_hits += 1
                issues.append(f"[TEXT] {name}: 发现 {_strip(el.tag)}（建议改用 vectext 矢量字形）")
        if name != "DOMDocument.xml":
            continue
        for layer in root.iter(NS + "DOMLayer"):
            lname = layer.get("name")
            fr = layer.find(NS + "frames")
            if fr is None:
                continue
            frames = fr.findall(NS + "DOMFrame")
            for k, f in enumerate(frames):
                if f.get("tweenType") != "motion":
                    continue
                spans += 1
                els0 = f.find(NS + "elements")
                els1 = frames[k + 1].find(NS + "elements") if k + 1 < len(frames) else None
                a0 = _inst_info(els0) if els0 is not None else []
                a1 = _inst_info(els1) if els1 is not None else []
                n0 = sorted(x[1] for x in a0)
                n1 = sorted(x[1] for x in a1)
                if n0 != n1:
                    issues.append(f"[NAME] {lname} 帧{f.get('index')}: 起止实例名不一致 {n0} -> {n1}")
                for tag, arr in (("起", a0), ("止", a1)):
                    vals = set(x[2] for x in arr if x[2] is not None)
                    if len(vals) > 1:
                        issues.append(
                            f"[ALPHA] {lname} 帧{f.get('index')} {tag}关键帧多实例 alpha 不一致: "
                            + ", ".join(f"{x[1]}={x[2]}" for x in arr if x[2] is not None))
                m0 = {x[1]: x[2] for x in a0 if x[2] is not None}
                m1 = {x[1]: x[2] for x in a1 if x[2] is not None}
                traj = set((m0[k2], m1.get(k2)) for k2 in m0 if k2 in m1)
                if len(traj) > 1:
                    issues.append(
                        f"[TRACK] {lname} 帧{f.get('index')}: 同跨度多实例 alpha 轨迹不同 {sorted(traj)}")
    return {"text_elements": text_hits, "motion_spans": spans,
            "issues": issues, "ok": not issues}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    r = lint(sys.argv[1])
    print(f"text_elements={r['text_elements']} motion_spans={r['motion_spans']} "
          f"issues={len(r['issues'])}")
    for s in r["issues"][:60]:
        print(" ", s)
    raise SystemExit(0 if r["ok"] else 1)
