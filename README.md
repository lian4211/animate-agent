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
| `anbuild.py` | 核心 DSL：`Doc` / `Draw` 对象——图层、元件（矢量/位图/文本）、关键帧、传统与形状补间、遮罩（一遮多）、引导层、帧脚本、帧标签 |
| `xflgen.py` | XFL 目录生成与 `.fla` ZIP 打包（mimetype 首 STORED），内置标准发布设置模板 |
| `bridge.py` | Python 侧桥驱动：写 task.json → 启动 Animate 跑 `run.jsfl` → 收 result.json；自动适配安装路径 |
| `bridge/run.jsfl` | 通用编译/渲染桥：打开 FLA → `publish()` → `exportPNG` 逐帧导出 |
| `bridge/sound_import.jsfl` | 音频导入桥：让 Animate 原生导入 WAV 并设 AS 链接类（手写 DOMSoundItem 会被 Animate 静默拒解析） |
| `swfparse.py` | SWF 解析审计：标签清单 / 数量 / 帧数，验证元件、补间、文本、脚本、音频是否正确编译 |
| `visreg.py` | 视觉回归：管理 1440 帧基线 + FLA SHA1，改版后逐帧对比 |
| `svg2xfl.py` / `svg_doc.py` | SVG path → Animate Edge 转录（贝塞尔细分），矢量造型进库后仍是原生可编辑图形 |
| `mcp_server.py` | MCP 服务：对外暴露 `build_fla` / `analyze_fla` / `render_frames` / `verify_swf` 四个工具（stdio） |
| `xfl_min.py` / `xfl_analyze.py` | 最小可行生成器原型与 XFL 结构分析器（逆向语法的起点） |
| `smoke_test.py` | 统一 API 冒烟测试：一次覆盖元件/位图/文本/补间/遮罩/引导/AS3 全链路 |
| `build_*.py` / `gradtest*.py` / `test_*.jsfl` / `gen_*.jsfl` | 开发期实验脚本：渐变/形状语法逆向、位图与补间验证（留作语法参考） |

## 快速开始

**环境要求**：Windows、Adobe Animate 2020（需自行安装正版授权，本工具不分发也不修改 Animate）、Python 3.8+。
核心模块零第三方依赖；`smoke_test.py` 需要 Pillow；`mcp_server.py` 需要 `mcp` 包。

```bash
# 1. 指定 Animate 安装路径（默认找 C:\Program Files\Adobe\Adobe Animate 2020\Animate.exe）
set ANIMATE_EXE=D:\your\path\Animate.exe

# 2. 跑通全链路冒烟测试（构建 → 发布 → 渲染 → SWF 审计）
python smoke_test.py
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

对外暴露 `build_fla`（执行构建脚本）、`analyze_fla`（审计工程结构）、
`render_frames`（发布渲染）、`verify_swf`（SWF 标签验证）四个工具。

## 实战中的坑（都已在工具链内解决）

- **帧标签不进 SWF**：两种写法的 `<frameLabel>` 都会被 Animate 静默丢弃——SWF 内导航请用帧号
- **同色形状重叠 = even-odd 打洞**：Animate 按 even-odd 编译同色路径，重叠区全被挖空；同色形状必须互不重叠或改色
- **同帧多个裸形状会被导入合并**：Animate 对同一关键帧上的多个裸形状做导入合并，可能丢弃其中的大矩形——场景级形状建议包成元件再用实例放置
- **动态文本宽度**：AS3 运行时改写 `.text` 的字段必须显式给足宽度，否则按初始文本裁切
- **音频**：走 `sound_import.jsfl`（见上），不要手写 DOMSoundItem

## 相关说明

- 本项目是独立工具，与 Adobe 无任何隶属或合作关系；使用本工具需要您自行安装并持有合法授权的 Adobe Animate
- 仓库不包含、也不分发 Adobe Animate 或 Flash Player 的任何二进制文件；`assets/PublishSettings.xml` 是 Animate 自动生成的标准发布配置文件（XML 文本），仅作 FLA 打包时的初始发布设置
- JSFL 桥仅通过 Animate 官方脚本接口（`-AlwaysRunJSFL` / `fl.*` API）驱动本机的 Animate 完成编译与导出
- 请勿使用本工具处理未经授权的第三方素材

## License

[MIT](LICENSE)
