"""
anbuild.py —— an-agent-toolkit 统一构建 API
声明式描述 Animate 工程 -> 生成 .fla -> (可选)编译/渲染验证

能力（全部经渲染验证）：
  元件(sym_xxx) / 多图层 / 关键帧与运动补间 / 遮罩层与被遮罩层 /
  引导层与被引导层 / 矢量形状(SVG path 转录) / 位图导入 /
  静态与动态文本(实例名) / AS3 帧脚本 / 编译 / 渲染 / SWF 审计

示例：
    doc = Doc(960, 540, 24, "#FFFFFF")
    doc.sym_from_svg("sym_sky", "assets/sky.svg")
    doc.layer("bg_天空"); doc.place("sym_sky", 480, 270)
    doc.keyframe("bg_天空", 60); doc.move("bg_天空", 60, 520, 270); doc.tween("bg_天空", 1)
    doc.mask("mask_水面", masked_layer="ripple_波纹")
    doc.as3("AS3_代码", open("main.as").read())
    doc.save("out.fla"); doc.publish_and_render(frames=[1, 30, 60])
"""
import os, sys, time, uuid, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xflgen import (ShapeBuilder, Draw, frame_xml, layer_xml, doc_xml,
                    pack_fla, ellipse_edges, rect_edges, poly_edges)
from svg2xfl import parse_path, subpath_to_edge, split_subpaths


def _iid():
    h = uuid.uuid4().hex
    return f"{h[:8]}-{h[8:12]}-0000-{h[16:28]}"


def _now():
    return int(time.time())


class Doc:
    def __init__(self, w=960, h=540, fps=24, bg="#FFFFFF"):
        self.w, self.h, self.fps, self.bg = w, h, fps, bg
        self.symbols = {}          # name -> xml(str)
        self.bitmaps = {}          # name -> (png_abs_path, w, h)
        self.layers = []           # 顺序 = 顶层到底层
        self.layer_props = {}      # name -> dict(type, parent, color)
        self.layer_frames = {}     # name -> [(index0, xml, tween)]
        self.frame_meta = {}       # (layer, index0) -> {"as3": code, "label": name}
        self.sounds = {}           # name -> (wav_abs_path, linkage_class)
        self.stage_dir = None

    # ---------------------------------------------------------------- 元件
    def symbol_shape(self, name, draw_fn, stype="movie clip"):
        """draw_fn(draw: Draw) 在元件内部绘制（注册点=中心）"""
        sb = ShapeBuilder()
        draw_fn(Draw(sb))
        inner = sb.to_xml()
        self.symbols[name] = (
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<DOMSymbolItem xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'xmlns="http://ns.adobe.com/xfl/2008/" name="{name}" itemID="{_iid()}" '
            f'symbolType="{stype}" lastModified="{_now()}">\n  <timeline>\n'
            f'    <DOMTimeline name="{name}">\n      <layers>\n'
            f'        <DOMLayer name="图层_1" color="#00FFFF" autoNamed="false">\n'
            f'          <frames><DOMFrame index="0" keyMode="9728">'
            f'<elements>{inner}</elements></DOMFrame></frames>\n'
            f'        </DOMLayer>\n      </layers>\n    </DOMTimeline>\n  </timeline>\n'
            f'</DOMSymbolItem>\n')
        return name

    def symbol_bitmap(self, name, png_path):
        """PNG -> 位图元件（内联 media + LIBRARY 副本）"""
        from PIL import Image
        im = Image.open(png_path)
        self.bitmaps[name] = (os.path.abspath(png_path), im.width, im.height)
        return name

    # ---------------------------------------------------------------- 图层
    def layer(self, name, layer_type=None, parent=None, color="#5B00C7"):
        self.layers.append(name)
        self.layer_props[name] = {"type": layer_type, "parent": parent, "color": color}
        if name not in self.layer_frames:
            self.layer_frames[name] = []
        return name

    # ---------------------------------------------------------------- 帧/实例
    def place(self, layer, lib_name, x, y, frame=1, name=None, sx=1.0, sy=1.0,
              alpha=None, new_keyframe=True):
        """放置元件/位图实例。frame=1 且无关键帧则自动建帧。"""
        if new_keyframe:
            self.keyframe(layer, frame)
        inst = self._instance_xml(lib_name, x, y, name, sx, sy, alpha)
        self.layer_frames[layer].append((frame - 1, inst, None))
        return inst

    def shape_at(self, layer, draw_fn, frame=1):
        """在图层上直接绘制矢量（不经元件）"""
        self.keyframe(layer, frame)
        sb = ShapeBuilder()
        draw_fn(Draw(sb))
        self.layer_frames[layer].append((frame - 1, sb.to_xml(), None))

    def keyframe(self, layer, frame):
        """在 frame 处建立关键帧边界（持续到下一个关键帧）"""
        fl = self.layer_frames.setdefault(layer, [])
        idx = frame - 1
        if not any(e[0] == idx for e in fl):
            fl.append((idx, None, None))   # 占位条目：xml=None 表示空关键帧

    def tween(self, layer, frame, kind="motion"):
        """把 layer 的 frame 帧关键帧标记为补间起点（kind=motion 传统补间 / shape 形状补间）"""
        fl = self.layer_frames.get(layer, [])
        for i, (idx, xml, tw) in enumerate(fl):
            if idx == frame - 1:
                fl[i] = (idx, xml, kind)
                return True
        raise ValueError(f"no keyframe at {frame} on {layer}")

    def move(self, layer, frame, x=None, y=None, sx=None, sy=None, alpha=None,
             name=None):
        """把 frame 帧的（第一个）实例移动/缩放/变透明（补间终点）。

        name 给定时按实例名匹配条目；目标帧无该实例时，自动拷贝此前
        最近一条同名（或任意）实例条目并改属性——即“在 frame 建关键帧
        并延续上一帧的实例内容”的补间语义。
        """
        fl = self.layer_frames.setdefault(layer, [])
        idx = frame - 1
        hit = f'name="{name}"' if name else None
        target = next((i for i, e in enumerate(fl)
                       if e[0] == idx and (hit is None or (e[1] and hit in e[1]))),
                      None)
        if target is not None and fl[target][1]:
            xml = fl[target][1]
        else:
            src = None
            for e in sorted(fl, key=lambda e: e[0]):
                if e[0] >= idx:
                    break
                if e[1] and "<Matrix" in e[1] and (hit is None or hit in e[1]):
                    src = e[1]
            if src is None:
                raise ValueError(f"no instance before frame {frame} on {layer}"
                                 + (f" named {name}" if name else ""))
            xml = src
        # 位置 / 缩放（Matrix a/d/tx/ty）
        m = re.search(r'<Matrix [^>]*/?>', xml)
        if not m:
            raise ValueError(f"no matrix to move at frame {frame} on {layer}")
        el = m.group(0)
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', el))
        if x is not None:
            attrs["tx"] = str(x)
        if y is not None:
            attrs["ty"] = str(y)
        if sx is not None:
            attrs["a"] = str(sx)
        if sy is not None:
            attrs["d"] = str(sy)
        body = " ".join(f'{k}="{v}"' for k, v in attrs.items())
        new_el = f'<Matrix {body}/>'
        xml = xml[:m.start()] + new_el + xml[m.end():]
        # 透明度（Color alphaMultiplier）
        if alpha is not None:
            cm = re.search(r'<color><Color alphaMultiplier="[^"]*"/></color>', xml)
            blk = f'<color><Color alphaMultiplier="{alpha}"/></color>'
            if cm:
                xml = xml[:cm.start()] + blk + xml[cm.end():]
            else:
                xml = xml.replace('</matrix>', '</matrix>' + blk, 1)
        if target is not None:
            fl[target] = (idx, xml, fl[target][2])
        else:
            fl.append((idx, xml, None))
        return True

    def _instance_xml(self, lib_name, x, y, name, sx, sy, alpha):
        nm = f' name="{name}"' if name else ""
        mat = f'<matrix><Matrix a="{sx}" d="{sy}" tx="{x}" ty="{y}"/></matrix>'
        if lib_name in self.bitmaps and lib_name not in self.symbols:
            # 位图实例：必须用 DOMBitmapInstance（DOMSymbolInstance 指向位图会崩 Animate）
            return (f'<DOMBitmapInstance libraryItemName="{lib_name}"{nm}>{mat}'
                    f'</DOMBitmapInstance>')
        st = ' symbolType="movie clip"' if lib_name in self.symbols else ""
        col = (f'<color><Color alphaMultiplier="{alpha}"/></color>') if alpha is not None else ""
        return (f'<DOMSymbolInstance libraryItemName="{lib_name}"{nm}{st} '
                f'centerPoint3DX="{x}" centerPoint3DY="{y}">'
                f'{mat}{col}</DOMSymbolInstance>')

    # ---------------------------------------------------------------- 文本
    def text(self, layer, x, y, chars, size=14, color="#17394D",
             name=None, static=False, frame=1, face="MicrosoftYaHei",
             width=None):
        """直接在图层上放文本。注意：文本元素不能带 <color>（Animate 会拒解析）；
        需要透明度动画的文本请用 symbol_text 包成元件后 place(alpha=...)。
        width：显式字段宽度（px）。AS3 运行时改写 .text 的字段必须给足宽度，
        否则按初始文本算的窄字段会裁掉新文字。"""
        self.keyframe(layer, frame)
        w = width if width is not None else max(60, int(len(chars) * size * 1.15))
        h = int(size * 1.6)
        if static:
            xml = (f'<DOMStaticText width="{w}" height="{h}" autoExpand="false">'
                   f'<matrix><Matrix a="1" d="1" tx="{x}" ty="{y}"/></matrix>'
                   f'<textRuns><DOMTextRun><characters>{chars}</characters>'
                   f'<textAttrs><DOMTextAttrs aliasText="false" '
                   f'lineHeight="{size*1.45:.1f}" size="{size}" bitmapSize="{size*20}" '
                   f'face="{face}" fillColor="{color}"/></textAttrs></DOMTextRun></textRuns></DOMStaticText>')
        else:
            xml = (f'<DOMDynamicText name="{name}" width="{w}" height="{h}" '
                   f'autoExpand="false" isSelectable="false" lineType="single line">'
                   f'<matrix><Matrix a="1" d="1" tx="{x}" ty="{y}"/></matrix>'
                   f'<textRuns><DOMTextRun><characters>{chars}</characters>'
                   f'<textAttrs><DOMTextAttrs aliasText="false" '
                   f'lineHeight="{size*1.45:.1f}" size="{size}" bitmapSize="{size*20}" '
                   f'face="{face}" fillColor="{color}"/></textAttrs></DOMTextRun></textRuns></DOMDynamicText>')
        self.layer_frames[layer].append((frame - 1, xml, None))

    def symbol_text(self, name, chars, size=20, color="#134A66",
                    face="MicrosoftYaHei", stype="movie clip"):
        """把静态文本包成元件（注册点=文本左上角），供 place(alpha=...) 做透明度动画"""
        w = max(60, int(len(chars) * size * 1.15))
        h = int(size * 1.6)
        inner = (f'<DOMStaticText width="{w}" height="{h}" autoExpand="false">'
                 f'<matrix><Matrix a="1" d="1" tx="0" ty="0"/></matrix>'
                 f'<textRuns><DOMTextRun><characters>{chars}</characters>'
                 f'<textAttrs><DOMTextAttrs aliasText="false" '
                 f'lineHeight="{size*1.45:.1f}" size="{size}" bitmapSize="{size*20}" '
                 f'face="{face}" fillColor="{color}"/></textAttrs></DOMTextRun></textRuns></DOMStaticText>')
        self.symbols[name] = (
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<DOMSymbolItem xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'xmlns="http://ns.adobe.com/xfl/2008/" name="{name}" itemID="{_iid()}" '
            f'symbolType="{stype}" lastModified="{_now()}">\n  <timeline>\n'
            f'    <DOMTimeline name="{name}">\n      <layers>\n'
            f'        <DOMLayer name="图层_1" color="#00FFFF" autoNamed="false">\n'
            f'          <frames><DOMFrame index="0" keyMode="9728">'
            f'<elements>{inner}</elements></DOMFrame></frames>\n'
            f'        </DOMLayer>\n      </layers>\n    </DOMTimeline>\n  </timeline>\n'
            f'</DOMSymbolItem>\n')
        return name

    def symbol_card(self, name, texts, w, h, face="MicrosoftYaHei", stype="movie clip"):
        """多行文本卡元件（整卡做透明度补间用）：texts = [(chars, size, color, x, y), ...]"""
        els = ""
        for chars, size, color, x, y in texts:
            lw = max(60, int(len(chars) * size * 1.15))
            lh = int(size * 1.6)
            els += (f'<DOMStaticText width="{lw}" height="{lh}" autoExpand="false">'
                    f'<matrix><Matrix a="1" d="1" tx="{x}" ty="{y}"/></matrix>'
                    f'<textRuns><DOMTextRun><characters>{chars}</characters>'
                    f'<textAttrs><DOMTextAttrs aliasText="false" '
                    f'lineHeight="{size*1.45:.1f}" size="{size}" bitmapSize="{size*20}" '
                    f'face="{face}" fillColor="{color}"/></textAttrs></DOMTextRun></textRuns>'
                    f'</DOMStaticText>')
        self.symbols[name] = (
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<DOMSymbolItem xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'xmlns="http://ns.adobe.com/xfl/2008/" name="{name}" itemID="{_iid()}" '
            f'symbolType="{stype}" lastModified="{_now()}">\n  <timeline>\n'
            f'    <DOMTimeline name="{name}">\n      <layers>\n'
            f'        <DOMLayer name="图层_1" color="#00FFFF" autoNamed="false">\n'
            f'          <frames><DOMFrame index="0" keyMode="9728">'
            f'<elements>{els}</elements></DOMFrame></frames>\n'
            f'        </DOMLayer>\n      </layers>\n    </DOMTimeline>\n  </timeline>\n'
            f'</DOMSymbolItem>\n')
        return name

    # ---------------------------------------------------------------- AS3 / 帧标签
    def _ensure_entry(self, layer, frame):
        fl = self.layer_frames.setdefault(layer, [])
        idx = frame - 1
        if not any(e[0] == idx for e in fl):
            fl.append((idx, None, None))
        return idx

    def as3(self, layer, code, frame=1):
        """在 layer 的 frame 帧注入 AS3 帧脚本（支持多段）"""
        idx = self._ensure_entry(layer, frame)
        self.frame_meta.setdefault((layer, idx), {})["as3"] = code

    def frame_label(self, layer, name, frame=1):
        """在 layer 的 frame 帧设置帧标签（章节标记）"""
        idx = self._ensure_entry(layer, frame)
        self.frame_meta.setdefault((layer, idx), {})["label"] = name

    # ---------------------------------------------------------------- 特殊层
    def mask(self, mask_layer, masked_layer):
        """声明遮罩关系（两图层须已创建且相邻）"""
        self.layer_props[mask_layer]["type"] = "mask"
        self.layer_props[masked_layer]["parent"] = self.layers.index(mask_layer)

    def guide(self, guide_layer, guided_layer):
        self.layer_props[guide_layer]["type"] = "guide"
        self.layer_props[guided_layer]["parent"] = self.layers.index(guide_layer)

    # ---------------------------------------------------------------- 输出
    def _frames_xml(self, name):
        fl = self.layer_frames.get(name, [])
        if not fl:
            return f'<DOMFrame index="0" keyMode="9728"><elements/></DOMFrame>'
        total = self.total_frames or 1
        out = []
        # 合并同帧元素；keyframe 边界列表
        from collections import OrderedDict
        buckets = OrderedDict()
        for idx, xml, tw in fl:
            buckets.setdefault(idx, []).append((xml, tw))
        keys = sorted(buckets.keys())
        # 真实 Animate 工程每个图层必须从 index=0 起帧（首帧前是空帧段），
        # 否则 Animate 会重排该图层帧序
        if keys and keys[0] > 0:
            buckets = OrderedDict([(0, [])] + list(buckets.items()))
            keys = [0] + keys
        for i, idx in enumerate(keys):
            dur = (keys[i + 1] - idx) if i + 1 < len(keys) else max(1, total - idx)
            meta = self.frame_meta.get((name, idx), {})
            as3_code = meta.get("as3")
            label = meta.get("label")
            tween_kind = "motion" if any(tw == "motion" for _, tw in buckets[idx]) else (
                "shape" if any(tw == "shape" for _, tw in buckets[idx]) else None)
            if tween_kind == "motion":
                attrs = (f'index="{idx}" duration="{dur}" keyMode="22017" '
                         f'tweenType="motion" motionTweenSnap="true"')
            elif tween_kind == "shape":
                attrs = f'index="{idx}" duration="{dur}" keyMode="22017" tweenType="shape"'
            else:
                attrs = f'index="{idx}" duration="{max(1, dur)}" keyMode="9728"'
            els = "".join(x for x, _ in buckets[idx] if x)
            lab = (f'<frameLabel><string value="{label}"/></frameLabel>' if label else "")
            if as3_code is not None:
                out.append(f'<DOMFrame {attrs}>{lab}<elements>{els}</elements>'
                           f'<Actionscript><script><![CDATA[{as3_code}]]></script></Actionscript>'
                           f'</DOMFrame>')
            else:
                out.append(f'<DOMFrame {attrs}>{lab}<elements>{els}</elements></DOMFrame>')
        return "".join(out)

    def add_sound(self, name, wav_path, linkage=None, attrs=None):
        """注册音频资产（wav），可选 AS3 导出类名（供 new Linkage() 播放）。
        attrs：可选的额外属性串（调试 XFL 兼容性用，默认自动生成）"""
        self.sounds[name] = (os.path.abspath(wav_path), linkage, attrs)
        return name

    def save(self, fla_path, total_frames=None):
        """打包 .fla（total_frames=动画总长，用于末帧 duration 计算）"""
        self.total_frames = total_frames or max(
            [(kf[0] + 1) for fl in self.layer_frames.values() for kf in fl] or [1])
        self.stage_dir = fla_path.replace(".fla", "") if fla_path.endswith(".fla") else fla_path
        stage = self.stage_dir
        os.makedirs(os.path.join(stage, "bin"), exist_ok=True)
        os.makedirs(os.path.join(stage, "LIBRARY"), exist_ok=True)
        os.makedirs(os.path.join(stage, "META-INF"), exist_ok=True)
        open(os.path.join(stage, "mimetype"), "w", encoding="utf-8").write("application/vnd.adobe.xfl")
        open(os.path.join(stage, os.path.basename(stage) + ".xfl"), "w", encoding="utf-8").write("PROXY-CS5")
        open(os.path.join(stage, "META-INF", "metadata.xml"), "w", encoding="utf-8").write('<metadata/>')

        # 元件
        includes = []
        for name, xml in self.symbols.items():
            open(os.path.join(stage, "LIBRARY", name + ".xml"), "w", encoding="utf-8").write(xml)
            includes.append(f'<Include href="{name}.xml" itemIcon="1" loadImmediate="false" '
                            f'itemID="{_iid()}" lastModified="{_now()}"/>')
        # 位图
        media_items = []
        for name, (png, bw, bh) in self.bitmaps.items():
            bin_path = os.path.join(stage, "bin", os.path.basename(png))
            if os.path.abspath(png) != bin_path:
                shutil.copy(png, bin_path)
            shutil.copy(png, os.path.join(stage, "LIBRARY", os.path.basename(png)))
            media_items.append(
                f'<DOMBitmapItem name="{name}" itemID="{_iid()}" '
                f'sourceExternalFilepath="{bin_path.replace(chr(92), "/")}" '
                f'sourceLastImported="{_now()}" externalFileSize="{os.path.getsize(bin_path)}" '
                f'allowSmoothing="true" originalCompressionType="lossless" quality="50" '
                f'href="{os.path.basename(png)}" '
                f'frameRight="{bw*20}" frameBottom="{bh*20}"/>')
        # 音频
        for name, (wav, linkage, snd_attrs) in self.sounds.items():
            lib_wav = os.path.join(stage, "LIBRARY", os.path.basename(wav))
            if os.path.abspath(wav) != lib_wav:
                shutil.copy(wav, lib_wav)
            if snd_attrs is not None:
                media_items.append(
                    f'<DOMSoundItem name="{name}" itemID="{_iid()}" {snd_attrs}/>')
                continue
            lk = (f' linkageClassName="{linkage}" linkageExportForAS="true" '
                  f'linkageExportInFirstFrame="true"') if linkage else ""
            media_items.append(
                f'<DOMSoundItem name="{name}" itemID="{_iid()}" '
                f'sourceLastImported="{_now()}" externalFileSize="{os.path.getsize(wav)}" '
                f'href="LIBRARY/{os.path.basename(wav)}"{lk}/>')

        # 图层
        layer_idx = {n: i for i, n in enumerate(self.layers)}
        xml_layers = []
        for name in self.layers:
            p = self.layer_props.get(name, {})
            xml_layers.append(layer_xml(
                name, self._frames_xml(name), color=p.get("color", "#5B00C7"),
                layer_type=p.get("type"), parent_index=p.get("parent")))

        xml = doc_xml(self.w, self.h, self.fps, self.bg, "\n".join(xml_layers))
        xml = xml.replace("<symbols/>", "<symbols>" + "".join(includes) + "</symbols>")
        if media_items:
            xml = xml.replace("<media/>",
                              "<media>\n          " + "".join(media_items) + "\n     </media>")
        open(os.path.join(stage, "DOMDocument.xml"), "w", encoding="utf-8").write(xml)
        pack_fla(stage, fla_path, os.path.basename(stage))
        return fla_path

    # ---------------------------------------------------------------- 验证
    def publish_and_render(self, frames=None, timeout=60, render_dir=None):
        """编译 swf 并导出帧 PNG（render_dir 指定渲染帧输出目录）"""
        import bridge
        fla = self.stage_dir + ".fla"
        png = os.path.join(render_dir or os.path.dirname(self.stage_dir) or ".",
                           "render_out.png")
        bridge.write_task(fla, render_png=png, publish=True)
        result = bridge.run_bridge(timeout)
        return result

    def verify_swf(self, swf_path=None):
        from swfparse import parse
        swf = swf_path or (self.stage_dir + ".swf")
        return parse(swf)


import re
