# animate-agent —— 驱动 Adobe Animate 的 Agent 工具链

> 让 AI Agent（或任何脚本）通过 Python 声明式构建 + JSFL 桥，全自动驱动 Animate 完成动画工程构建、编译发布与机器验证。

用 Python **声明式描述** Adobe Animate 工程（图层 / 元件 / 关键帧 / 补间 / 遮罩 / 引导层 / AS3 脚本），
直接写出 XFL 结构并打包为 Animate 可打开的 `.fla`；再经 JSFL 桥驱动 Animate **编译发布 SWF 并逐帧导出 PNG**；
最后用 SWF 解析器审计标签、对渲染图做视觉回归，形成 **“生成 → 编译 → 渲染 → 机器验证”** 的完整闭环。

修改画面只需改构建脚本重跑，不手工描帧；每一次构建都附带机器验证结果，画面与代码可追溯。
已用它在 60 秒 1440 帧、18 图层、18 元件规模的真实短片项目上完成从零构建与多轮改版。

## 架构

```
构建脚本（Python 声明式描述）
        │
        ▼
anbuild.py ── Doc DSL：图层 / 元件 / 补间 / 文本 / AS3 ──▶ xflgen.py（XFL 生成 + FLA 打包）
        │                                                        │
        │                                              assets/PublishSettings.xml
        ▼                                                        ▼
bridge.py + bridge/run.jsfl ── JSFL 桥：Animate 打开 → 发布 SWF → exportPNG 逐帧渲染
        │                                                        │
        ▼                                                        ▼
swfparse.py（SWF 标签审计）                          render_out0001-1440.png
        │                                                        │
        └────────────▶ visreg.py（视觉回归：基线对比 + SHA1 基线管理）◀┘
```

## 模块一览

| 文件 | 职责 |
|---|---|
| `anbuild.py` | 核心 DSL：`Doc` / `Draw` 对象——图层、元件（矢量/位图/文本/`symbol_svg` 分件）、关键帧、传统与形状补间（含缓动）、遮罩（一遮多）、引导层、帧脚本、帧标签、`place/move` 旋转矩阵、`expose` 曝光表 |
| `xflgen.py` | XFL 目录生成与 `.fla` ZIP 打包（mimetype 首 STORED），内置标准发布设置模板；样式支持描边 cap/join 与颜色 alpha |
| `geom.py` | 零依赖仿射矩阵 `Mat`（平移/缩放/旋转/斜切/复合/求逆/分解/`to_xfl`）与缓动曲线（`ease`、`easing_to_acceleration`、`fit_acceleration`） |
| `rig.py` | 关节树 `Rig`：FK 世界矩阵、关节限位、2-bone 解析 IK、关键姿势 + 缓动插值、镜像、逐帧烘焙（静止段折叠、`step` 降采样）、曝光表跟随关节 |
| `morph.py` | 闭合轮廓等弧长重采样/绕向统一/起点对齐/逐帧插值 + `bake_morph` 烘焙接口 |
| `metrics.py` | 语义验证指标：轮廓 IoU / 边界 Chamfer / 关键点像素误差 / 关节角速度与抖动 / 逐帧差分闪烁检测 `flicker_scan`（核心零依赖，PNG 用 Pillow 懒加载） |
| `lint.py` | XFL 静态预检（纯 Python）：文本元素、补间跨度多实例 alpha 一致性、补间起止实例名匹配；`Doc.preflight()` 直接调用 |
| `vectext.py` | 文本转矢量字形：fontTools 取轮廓 + skia-pathops 布尔并集（可选）→ 写入普通填充边串，消除文本元件首帧闪烁与字体依赖 |
| `charart.py` | 二次元卡通角色矢量绘制库：Catmull-Rom 平滑曲线 `blob/curve`、变宽丝带 `ribbon`（发束/睫毛/尾巴）、多层大眼 `eye`、`mouth/blush/brow`、荷叶边 `scallop`、蝴蝶结 `bow`、`Art` 画板（part/group 语义分组 + 包围盒）+ 比例/遮挡/平衡/用色自检 `metrics()/check()` |
| `svgshot.py` | SVG 快速预览：无头 Chrome/Edge 截图 `shot/shot_svg`、多状态拼图 `sheet_html`、参考图并排对比 `compare`（零 Python 依赖，方便“画一笔看一眼”） |
| `docs/character_style_guide.md` | 二次元 Q 版角色构建指南：比例模板、分层顺序、生动感手法、审美偏差对照表、提示词模板与迭代工作流 |
| `docs/vtrace_notes.md` | 位图临摹闭环实验台账：vtracer 1.0.0 参数实测表（`color_precision` 4/5 塌陷、`filter_speckle` 路径数闸门等）、指标阈值、状态变体做法、Animate 入库数据与踩坑清单 |
| `bridge.py` | Python 侧桥驱动：写 task.json → 启动 Animate 跑 `run.jsfl` → 收 result.json；自动适配安装路径 |
| `bridge/run.jsfl` | 通用编译/渲染桥：打开 FLA → `publish()` → `exportPNG` 逐帧导出 |
| `bridge/sound_import.jsfl` | 音频导入桥：让 Animate 原生导入 WAV 并设 AS 链接类（手写 DOMSoundItem 会被 Animate 静默拒解析） |
| `swfparse.py` | SWF 解析审计：标签清单 / 数量 / 帧数，验证元件、补间、文本、脚本、音频是否正确编译 |
| `visreg.py` | 视觉回归：逐帧 PNG 基线 + 每帧 SHA1 manifest + FLA SHA1，改版后逐帧像素对比并附轮廓 IoU |
| `svg2xfl.py` / `svg_doc.py` | SVG 保真导入：CTM 变换累积、`<g id>` 分组、描边样式、透明度、evenodd 孔洞、渐变、`PathData` 保留原始三次曲线 |
| `svgcomp.py` | SVG 场景布尔合成（画家算法压平）：把每个分件的填充与描边（pathops 展开为填充轮廓）按 z 序压平成互不相交、互不共边、无重叠的纯填充区域；支持画布裁剪、半透明层与底色预混合、碎轮廓过滤、`disjoint=True` 快速通道（输入已互不重叠时跳过多边形覆盖并集，上千条路径也能秒级合成）。`anbuild.symbol_svg(composite=True)` 默认调用，解决 Animate XFL 导入器丢填充问题（依赖 skia-pathops，缺失时自动跳过） |
| `vtrace.py` | 位图临摹闭环：泛洪抠背景 `cut_background` → 放大/裁剪/去噪 `prepare` → vtracer 描摹 `trace_svg`（cutout 分层、曲线拟合）→ 无头浏览器渲染 → SSIM/MAE/边缘误差/差异热图 `evaluate` + 误差块定位 `error_regions` → 坐标下降/网格参数搜索 `search`（可选路径数上限，兼顾保真与可导入性）；`wrap_svg` 把描摹坐标包回原图坐标系供 `symbol_svg` 使用 |
| `mcp_server.py` | MCP 服务：对外暴露 8 个工具（构建/审计/渲染/校验/视觉回归/轮廓 IoU/关键点误差，stdio） |
| `scripts/vectorize.py` | P2 可选：立绘位图 → 多分件 SVG（rembg 抠图 / 颜色聚类分件 / 轮廓矢量化），可输出 rig 分件建议 JSON |
| `scripts/pose_drive.py` | P2 可选：视频（MediaPipe）或关键点 JSON → 关节角重定向 → rig 关键姿势 → 烘焙 FLA |
| `smoke_character.py` | 角色端到端验收样例：P0 分件保真 + 旋转缓动；P1 15 关节行走循环 + IK 挥手 + 口型曝光表 + visreg 基线 |
| `spikes/` + `docs/xfl_notes.md` | XFL 语法最小实验脚本与结论台账（矩阵/缓动/描边/alpha/evenodd） |
| `scripts/check_md5.py` + `docs/baseline.md5` | 基线源码 MD5 清单与核对脚本 |
| `tests/` | 纯 Python 单测（矩阵/SVG/构建/骨架/形变/指标/预检/矢量文本/矢量化/姿态驱动/角色绘制库/布尔合成/描摹闭环，133 项），秒级运行，不启动 Animate |
| `xfl_min.py` / `xfl_analyze.py` | 最小可行生成器原型与 XFL 结构分析器（逆向语法的起点） |
| `smoke_test.py` | 统一 API 冒烟测试：一次覆盖元件/位图/文本/补间/遮罩/引导/AS3 全链路 |
| `build_*.py` / `gradtest*.py` / `test_*.jsfl` / `gen_*.jsfl` | 开发期实验脚本：渐变/形状语法逆向、位图与补间验证（留作语法参考） |

## 角色绘制工具（charart + svgshot）

面向二次元 / 卡通角色的手写 SVG 矢量工作流，详见 [`docs/character_style_guide.md`](docs/character_style_guide.md)：

```python
import charart, svgshot
art = charart.Art(360, 470, mirror_axis=180)
art.part("girl_idle")
with art.group("head"):
    art.blob([(92,152),(96,100),(130,70),(180,70),(230,70),(264,100),(268,152),
              (264,194),(240,224),(180,234),(120,224),(96,194)], "#FFE8DA", "#1A2360", 2.6)
with art.group("eye_l"):
    art.eye(146, 172, 40, 45, side=-1)          # 多层虹膜 + 眼神光 + 外挑睫毛
with art.group("hair_bang"):
    art.ribbon([(120,70),(140,110),(156,146)], [26, 20, 0], "#3A5FE4", "#1A2360")  # 变宽发束
art.write("girl.svg")
print(art.metrics()["head_ratio"], art.check())   # 比例 / 遮挡 / 平衡 / 用色自检
svgshot.shot("girl.svg", "girl.png", scale=2)      # 2x 预览
svgshot.compare("reference.png", "girl.png", "cmp.png")  # 与参考图并排对比
```

## 位图临摹闭环（vtrace）

有高质量参考图时，临摹精度取决于「描摹 → 渲染 → 比对 → 修正」闭环，而不是手写 path 的造型能力。
`vtrace.py` 把这条链路做成可复用的工具（依赖 `pip install vtracer`，指标用 scikit-image，渲染用 svgshot）：

```python
import vtrace
# 1) 闭环参数搜索：同一张参考图跑多组描摹参数，按 SSIM 选最优（落盘 best.svg / report.json / 差异图）
rep = vtrace.search("ref.png", "trace_out", scale=3, strategy="coord", passes=2, max_paths=1600)
print(rep["best"]["ssim"], rep["best"]["cfg"], rep["top_error_regions"])
# 2) 或分步调用：抠背景/放大 → 描摹 → 包回原图坐标系
rgba = vtrace.prepare("ref.png", scale=3)               # 透明底 RGBA，已放大 3 倍
svg = vtrace.trace_svg(rgba, color_precision=7, filter_speckle=12, simplify=1.0)
wrapped = vtrace.wrap_svg(svg, 506, 551, scale=1/3, group_id="girl_idle")
# 3) 独立评审任意 SVG：SSIM / MAE / 边缘误差 + 并排图 + 差异热图
print(vtrace.evaluate_file("ref.png", "candidate.svg", "eval_out"))
```

实战要点（vtracer 1.0.0 实测）：

- **预处理先行**：渐变背景用「平滑后小容差泛洪填充」抠除（`tol=3`，容差大时会漏进深色尾巴）；先放大 2~3 倍再描摹，五官/发梢明显更干净；`denoise` 双边滤波可抑制 JPEG 噪点变碎路径。
- **参数不是越细越好**：`color_precision` 实测 **4/5 会把整图塌成几十条路径**（色阶被并掉），可用区间从 6 起；`filter_speckle` 是路径数的主要闸门（8→2782 条 / 12→1081 条 / 16→676 条，3 倍放大下）；`simplify` 只影响体积与曲线细节；`corner_threshold=45` 比 60 更贴合五官转折。
- **cutout 分层 + `disjoint=True`**：`hierarchical="cutout"` 输出互不重叠的色块，配合 `symbol_svg(..., disjoint=True)` 跳过 O(n²) 覆盖并集，1500+ 条路径合成 <2s、Animate 渲染与浏览器参考逐像素比对 holes≈0.05%。
- **状态变体**：在参考位图上局部重绘（如擦嘴 → inpaint 肤色 → 画新嘴）后用同一套参数重描，可得到全身一致、仅表情不同的多个分件；比手写参数化角色更贴近参考图质感。
- **指标驱动决策**：`search()` 记录每个候选的 SSIM / MAE / edge_mae / 路径数 / 字节数，超 `max_paths` 的候选标记 rejected；`error_regions()` 给出误差最大的块，用于定位需要重描的区域（如发梢、鞋边）。
- 完整实测数据、参数表与踩坑清单见 [`docs/vtrace_notes.md`](docs/vtrace_notes.md)。

## 快速开始

**环境要求**：Windows、Adobe Animate 2020（需自行安装正版授权，本工具不分发也不修改 Animate）、Python 3.8+。
核心模块零第三方依赖；`smoke_test.py` / `smoke_character.py` / `visreg.py` / `metrics.flicker_scan` 需要 Pillow；`vectext.py` 需要 `fonttools`（强烈建议同时装 `skia-pathops`，否则重叠字形会在 even-odd 下缺笔）；`vtrace.py` 需要 `vtracer`（`pip install vtracer`）、Pillow、numpy，指标用 scikit-image（缺失时退回内置简化 SSIM）；`mcp_server.py` 需要 `mcp` 包。

```bash
# 1. 指定 Animate 安装路径（默认找 C:\Program Files\Adobe\Adobe Animate 2020\Animate.exe）
set ANIMATE_EXE=D:\your\path\Animate.exe

# 2. 跑通全链路冒烟测试（构建 → 发布 → 渲染 → SWF 审计）
python smoke_test.py

# 3. 角色端到端验收样例（P0 分件保真 + P1 骨架烘焙，含 visreg）
python smoke_character.py --stage all

# 4. 单元测试（纯 Python，不启动 Animate，秒级）
python -m pytest tests -q
```

最小构建示例：

```python
from anbuild import Doc, Draw

doc = Doc(960, 540, 24, "#A9DCF5")                  # 画幅 / 帧率 / 底色
doc.symbol_shape("sym_ball",
                 lambda d: d.ellipse(0, 0, 40, 40, "#FF9F0A"))
doc.layer("char_球")
doc.place("char_球", "sym_ball", 480, 270, name="ball")
doc.keyframe("char_球", 60); doc.move("char_球", 60, 800, 270)
doc.tween("char_球", 1)                              # 1-60 帧传统补间
doc.as3("char_球", 'stop();')                        # 帧脚本
doc.save("demo.fla", total_frames=60)               # 打包 .fla
r = doc.publish_and_render()                         # 发布 SWF + 逐帧 PNG
print(r)
```

### 声音怎么进工程

XFL 的手写 `DOMSoundItem` 会被 Animate **静默拒解析**（文档打开但元素全空），
所以音频必须走 `bridge/sound_import.jsfl` 由 Animate 原生导入后再保存：

```python
import bridge as br, json, os, subprocess
br.write_task("demo.fla", publish=False)   # 同时同步各 jsfl 的 ROOT
json.dump({"fla": "demo.fla", "wav": "bgm.wav", "linkage": "MusicBg",
           "in_first_frame": True},
          open(os.path.join(br.BRIDGE, "task.json"), "w", encoding="utf-8"))
subprocess.Popen([br.ANIMATE, "-AlwaysRunJSFL",
                  os.path.join(br.BRIDGE, "sound_import.jsfl")])
```

### MCP 服务

```bash
pip install mcp
python mcp_server.py        # stdio 传输，可在 MCP 客户端中注册
```

对外暴露 8 个工具：`build_fla`（执行构建脚本，含 rig 烘焙脚本）、`analyze_fla`（审计工程结构）、
`render_frames`（发布渲染）、`verify_swf`（SWF 标签验证）、`visreg_baseline` / `visreg_check`
（视觉回归 + manifest 校验 + 轮廓 IoU）、`metrics_iou`（两组帧的逐帧轮廓 IoU）、
`metrics_keypoints`（关键点像素误差）。

## 角色动画能力（P0 / P1 / P2）

核心原则：**Python 侧是唯一真相源，XFL 只是编译目标**；动画主路径是逐帧烘焙，不依赖 Animate 补间/骨骼语义。
所有旧 API 签名保持不变，核心模块（`geom/rig/morph/anbuild/svg*/visreg`）零第三方依赖。

### P0 变换与造型保真

- **SVG 高保真导入**：`doc.symbol_svg(name, svg_path, part="arm", origin=(ox, oy), tol=0.02)`
  把 SVG 中 `<g id="arm">` 分件转录为元件，`origin` 是关节在 SVG 中的坐标（平移到元件原点 → 旋转天然绕关节）；
  支持 `transform` 嵌套、描边（`stroke-width/linecap/linejoin/opacity`）、填充透明度、渐变（linear/radial + href 继承）、
  evenodd 孔洞、`rx` 圆角。
- **完整 6 值矩阵**：`doc.place(..., rot=, sx=, sy=)`、`doc.place_matrix(layer, lib, mat, ...)`、
  `doc.move(..., rot=, sx=, sy=)`、`doc.shape_at(...)`；`Mat` 见 `geom.py`。
- **缓动**：`doc.tween(layer, frame, easing="inout")`，可用名称 `linear/in/out/inout/smooth` 或自定义曲线；
  写入 XFL 的 `acceleration`（spike 实测：`acceleration = -tweenEasing`，范围 -100..100）。
- 语法结论与样本见 `docs/xfl_notes.md`（含矩阵、缓动、caps/joins、alpha、evenodd 五条实测）。

### P1 绑定与形变烘焙

```python
from anbuild import Doc
from rig import Rig, mirror_pose
from geom import Mat

doc = Doc(640, 480, 24, "#101820")
doc.symbol_svg("sym_upper_arm_L", "assets/char_p1.svg", part="upper_arm_L", origin=(236, 190))
# ... 其余分件同理

rig = Rig()
rig.joint("pelvis", parent=None, at=(320, 300))
rig.joint("chest",  parent="pelvis", at=(0, -90))
rig.joint("shoulder_L", parent="chest", at=(-52, -30))
rig.joint("elbow_L",    parent="shoulder_L", at=(0, 72))
rig.joint("wrist_L",    parent="elbow_L", at=(0, 66))
rig.part("arm_L_up", "sym_upper_arm_L", joint="shoulder_L", layer="arm_L_up", origin=(0, 0))
# ...

rig.pose({"shoulder_L": 30, "elbow_L": -40})          # FK 角度差
rig.ik("wrist_R", target=(392, 132), bend=1)          # 2-bone 解析 IK（超距自然伸直）
rig.key(1, easing="inout")                            # 关键姿势 + 该段缓动
rig.key(13, angles={"hip_L": 24, "knee_L": 18, "hip_R": -24, "knee_R": 20})
rig.translate(dx, dy)                                 # 根平移（走路位移/起伏）
stats = rig.bake(doc, total_frames=72, step=1, easing="smooth")   # 逐帧烘焙，静止段自动折叠
```

- **曝光表**（口型/眨眼/表情）：`doc.expose(layer, {1: "sym_mouth_idle", 8: "sym_mouth_A", ...}, follow=mat_fn)`
  （`mapping` 值引用的是**元件名**，可为 `(lib, x, y)` 或 `(lib, x, y, rot)`）；
  在 rig 中写 `rig.expose("face_mouth", mapping, follow="head")`，烘焙时口型图层逐帧复用头部关节矩阵。
- **形状插值**：`morph.bake_morph(doc, layer, contour_a, contour_b, 1, 12, color="#E57373")`，
  或 `ContourMorph(a, b).at(t)` 取任意进度轮廓；拓扑差异过大时改用曝光表切换。
- 端到端样例：`python smoke_character.py --stage all`（P0 三件套挥手 + P1 15 关节行走循环 + IK 挥手 + 对白口型 + visreg）。

### P2 数据驱动与语义验证（可选）

- **语义指标 `metrics.py`**（核心零依赖）：`iou_png(a, b)` 剪影 IoU、`chamfer` 边界距离、
  `keypoint_errors(pred, ref)` 关键点误差、`rig_angular_stats(rig)` 角速度/抖动统计；
  `visreg.save_baseline` 现在写入每帧 SHA1 manifest（`manifest.json` + `baseline.json`），
  `visreg.check` 报告 `bit_exact_frames` / `manifest_mismatches` / `baseline_mismatches` 与变化帧的 `iou`。
- **立绘矢量化 `scripts/vectorize.py`**（Pillow 必需，rembg/vtracer/cv2 可选）：
  ```bash
  python scripts/vectorize.py portrait.png -o parts.svg --parts colors --k 4 --rembg
  python scripts/vectorize.py portrait.png -o parts.svg --parts alpha --rig-stub rig_parts.json --check
  ```
  输出含 `<g id="part_xxx">` 的分件 SVG（可被 `svg_doc` 直接导入），`--rig-stub` 给出分件建议与关节候选位置（需人工确认）。
- **视频姿态驱动 `scripts/pose_drive.py`**：
  ```bash
  # 关键点 JSON（零额外依赖，命名坐标或 MediaPipe 33 点归一化格式均可）
  python scripts/pose_drive.py --landmarks kp.json -o driven.fla --fps 24 --smooth 3 --mirror
  # 视频模式需 opencv-python + mediapipe（MediaPipe 暂不支持 Python 3.13，请用 Python 3.12 venv）
  python scripts/pose_drive.py --video ref.mp4 -o driven.fla --max-frames 120 --compile
  ```
  重定向规则：由关键点骨骼朝向求世界旋转 → 减祖先累积与静止角 → rig 角度差；根平移取两髋中点相对锚点帧位移；
  支持缩放、镜像、移动平均平滑与帧率重采样。

## 实战中的坑（都已在工具链内解决）

- **帧标签不进 SWF**：两种写法的 `<frameLabel>` 都会被 Animate 静默丢弃——SWF 内导航请用帧号
- **同色形状重叠 = even-odd 打洞**：Animate 按 even-odd 编译同色路径，重叠区全被挖空；同色形状必须互不重叠或改色
- **同帧多个裸形状会被导入合并**：Animate 对同一关键帧上的多个裸形状做导入合并，可能丢弃其中的大矩形——场景级形状建议包成元件再用实例放置
- **动态文本宽度**：AS3 运行时改写 `.text` 的字段必须显式给足宽度，否则按初始文本裁切
- **音频**：走 `sound_import.jsfl`（见上），不要手写 DOMSoundItem
- **同跨度多实例补间 alpha 只按首实例轨迹**：同图层同补间跨度内多个实例时，scale/位置各自插值，但 alpha 全按第一个实例的轨迹渲染，到关键帧才各用各的——关键帧处亮度跳变（闪烁）。不同 alpha 轨迹必须拆层，或同跨度内统一 alpha；`lint.py` 会报 `[ALPHA]` / `[TRACK]`
- **填充绕向**：`fillStyle1` 填充的是边行进方向左侧，反向绕行的多边形整块填充被静默丢弃；`xflgen.poly_edges` 已默认归一为正绕向
- **单 DOMShape 多填充互吞**：同色重叠（even-odd）、相邻填充共享共线边、小矩形压在同色大矩形内部，都会让整块填充消失；手绘剪影按「异色压叠 2~4px、同色不叠、不共线」写，复杂场景拆独立元件
- **SVG 场景导入丢填充的完整根因链**（`svgcomp.py` 已全部处理，`symbol_svg` 默认 `composite=True`）：
  1. 同 DOMShape 内轮廓**重叠 / 共线 / 包含** → 面重建失败整块丢色；用画家算法差集压平
  2. 同 DOMShape 内混有**描边**边 → 描边轮廓被当切分边界，被切开的填充整块丢色；描边用 pathops 展开成填充轮廓
  3. 相邻区域**共边（零间隙贴合）** → 丢面；每区域向内缩 `gap≈0.15px`（实测 0.12/0.14/0.25 会失败，0.15~0.22 稳定，默认 0.15）
  4. **半透明层（alpha<1）不参与遮挡** → 下层保留在它下面形成重叠而丢面；与正下方不透明底色按 alpha 预混合成不透明色，并先把所有层**裁剪到 viewBox**（否则一半在画布外的半透明形状覆盖率不足、漏混合）
  5. `pathops.Path.stroke()` 圆角/圆帽产生 **CONIC** 段，布尔运算抛 `UnsupportedVerbError`；布尔前先 `convertConicsToQuads(0.1)`
  6. 取整后零长度线段 / 取整重合的闭合边使轮廓不闭合 → 丢面；`to_edge` 跳过零长度线、闭合边强制输出
  7. 布尔内缩会留下 0.8×0.8px 的退化碎轮廓（面积约 0.02px²）→ 混在路径里会让 Animate 面重建崩掉；过滤 `|area| < 0.05` 的轮廓
  8. **不要用 `pathops.Path.draw(pen)` 序列化**：draw 对以 CUBIC 开头的轮廓不回调 `moveTo`，后续轮廓被拼进上一个轮廓（实测 68 个轮廓只写出 37 个 `M`，孔洞丢失、区域重叠）；`_path_to_d` 直接按 `verbs/points` 输出
  - 校验方式：`out/_t/check_parts.py` 把全部 39 个分件合成 → 浏览器参考 vs Animate 渲染逐像素比对，最终 holes 均 ≤0.5%（仅边缘抗锯齿，2 个极小图标 2~6px 误差），整库 100% 保真
  9. **描摹产物（上千条路径）不要走覆盖并集**：vtracer `stacked` 输出含整图剪影底层，逐层 UNION 累积到 200 层就需 0.7s、1186 层会卡死；改用 `hierarchical="cutout"`（互不重叠色块）+ `composite_svg(disjoint=True)` 只做内缩与碎轮廓过滤，1.5s 完成 1538 条路径合成
- **文本元件首帧闪烁**：`DOMDynamicText` / `DOMStaticText` 会让 SWF 带 `DefineTextEdit`/`DefineFont`，运行时字体栅格化首帧闪一下；改用 `vectext.emit_text` 转矢量字形（且**不要**做同形偏移叠影——even-odd 下会互相抵消，整段字消失）
- **闪烁自动检测**：`python metrics.py flicker <png_dir>` 找「跳出去又跳回来」的孤立单帧

## 相关说明

- 本项目是独立工具，与 Adobe 无任何隶属或合作关系；使用本工具需要您自行安装并持有合法授权的 Adobe Animate
- 仓库不包含、也不分发 Adobe Animate 或 Flash Player 的任何二进制文件；`assets/PublishSettings.xml` 是 Animate 自动生成的标准发布配置文件（XML 文本），仅作 FLA 打包时的初始发布设置
- JSFL 桥仅通过 Animate 官方脚本接口（`-AlwaysRunJSFL` / `fl.*` API）驱动本机的 Animate 完成编译与导出
- 请勿使用本工具处理未经授权的第三方素材

## License

[MIT](LICENSE)
