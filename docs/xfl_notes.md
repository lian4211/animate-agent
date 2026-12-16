# XFL 语法实验台账（Animate 2020 / XFL 2.971）

> 所有结论均在 **本机 Animate 2020** 上用 `spikes/spike_xfl.py` 实跑得出：
> 生成最小 FLA → JSFL 桥发布并逐帧导出 PNG → 用 Pillow 读像素判定。
> 复跑：`set ANIMATE_EXE=<Animate.exe>` 然后 `python spikes/spike_xfl.py [S1 S2 S3 S4 S5]`
> 量化结果：`spikes/out/spike_results.json`

## 结论速查

| 编号 | 主题 | 结论 | 关键写法 |
| --- | --- | --- | --- |
| S1 | 实例矩阵 | ✅ 6 值矩阵 `a b c d tx ty` 被正确编译，`b/c` 生效 | `<Matrix a="0" b="1" c="-1" d="0" tx="320" ty="240"/>` |
| S2 | 补间缓动 | ✅ 属性名是 **`acceleration`**（不是 `tweenEasing`）；`+100` 前慢后快（ease-in），`-100` 前快后慢（ease-out），`0` 线性 | `<DOMFrame ... tweenType="motion" motionTweenSnap="true" acceleration="100">` |
| S3 | 描边端点/连接 | ✅ `caps` / `joins` 生效（round 端点外扩、none 端点平切） | `<SolidStroke scaleMode="normal" weight="20" caps="round" joins="round">` |
| S4 | 填充透明度 | ✅ `SolidColor alpha` 取 0~1，`0.5` 渲染为 alpha=128 | `<FillStyle index="1"><SolidColor color="#FF0000" alpha="0.5"/></FillStyle>` |
| S5 | even-odd 孔洞 | ✅ 同一 `fillStyle` 的多个子路径**一律 even-odd**（嵌套/重叠、同向/反向、单 Edge/多 Edge 均打洞） | 同 fill 索引下写多条子路径即可成孔 |

## S1 旋转矩阵

样本文本：

```xml
<DOMSymbolInstance libraryItemName="sym_bar" symbolType="movie clip"
                   centerPoint3DX="320" centerPoint3DY="240">
  <matrix><Matrix a="0" b="1" c="-1" d="0" tx="320" ty="240"/></matrix>
</DOMSymbolInstance>
```

观测（640×480 舞台，`sym_bar` 为局部坐标 x∈[-40,40], y∈[-10,10] 的橙色矩形）：

| 采样点 | 像素 | 含义 |
| --- | --- | --- |
| (320, 270) | (255,159,10,255) | 竖条下半：局部 (30,0) → 世界 (320,270) ✅ |
| (320, 210) | (255,159,10,255) | 竖条上半：局部 (-30,0) → 世界 (320,210) ✅ |
| (360, 240) | (0,0,0,0) | 未旋转时的水平区域已空 ✅ |
| (280, 240) | (0,0,0,0) | 同上 ✅ |

要点：

- 映射约定 `x' = a·x + c·y + tx`，`y' = b·x + d·y + ty`；屏幕坐标系 y 向下，正角度顺时针。
- `centerPoint3DX/Y` 继续写 `tx/ty` 即可（变换中心显示正常）。
- `exportPNG` 输出的背景是**透明**（alpha=0），不是舞台底色；像素断言要把透明当作背景。

## S2 补间缓动

`DOMFrame` 的缓动属性是 **`acceleration`**（整数 -100~100），不是 `tweenEasing`。
`tweenEasing` 写在 DOMFrame 上会被 Animate 静默忽略（实测与线性补间完全一致，无报错）。

该属性名通过 **让 Animate 自己生成** 的方式逆向确认：用 JSFL `timeline.setFrameProperty("tweenEasing", -100, 0, 0)` 后保存，Animate 写出的 XFL 为 `acceleration="100"`；`tweenEasing=+100` 写出 `acceleration="-100"`。

样本文本：

```xml
<DOMFrame index="0" duration="20" keyMode="22017" tweenType="motion"
          motionTweenSnap="true" acceleration="100">
```

实测（小球 100px → 500px，20 帧补间，第 1/6/11/16/21 帧质心 x）：

| 写法 | f1 | f6 | f11 | f16 | f21 |
| --- | --- | --- | --- | --- | --- |
| 无 `acceleration`（线性） | 99.2 | 199.2 | 299.2 | 399.2 | 499.2 |
| `acceleration="100"`（ease-in，前慢后快） | 99.2 | 124.8 | 199.2 | 324.8 | 499.2 |
| `acceleration="-100"`（ease-out，前快后慢） | 99.2 | 274.8 | 399.2 | 474.8 | 499.2 |
| `acceleration="50"` | 99.2 | 162.0 | 249.2 | 362.0 | 499.2 |

要点：

- JSFL `frame.tweenEasing` 与 XFL `acceleration` **符号相反**（`acceleration = -tweenEasing`）。
- 由于 Animate 只支持 -100~100 的加速度近似，复杂缓动曲线（如 cubic-bezier）仍应走逐帧烘焙主路径；`tween(easing=...)` 只把命名缓动映射为整数 acceleration。

## S3 描边端点与连接

样本文本：

```xml
<StrokeStyle index="1">
  <SolidStroke scaleMode="normal" weight="20" caps="round" joins="round">
    <fill><SolidColor color="#FF0000"/></fill>
  </SolidStroke>
</StrokeStyle>
<StrokeStyle index="2">
  <SolidStroke scaleMode="normal" weight="20" caps="none" joins="miter">
    <fill><SolidColor color="#0000FF"/></fill>
  </SolidStroke>
</StrokeStyle>
```

实测（线 (100,100)-(300,100) 红色 round；线 (100,200)-(300,200) 蓝色 none）：

| 采样点 | 像素 | 含义 |
| --- | --- | --- |
| (92, 100) | (255,0,0,255) | round 端点外扩到 x=90 ✅ |
| (100, 100) | (255,0,0,255) | 线身 ✅ |
| (92, 200) | (0,0,0,0) | none 端点不越界 ✅ |
| (100, 200) | (0,0,255,255) | 线身 ✅ |

- `caps` 取值：`none`（平切）/ `round` / `square`；`joins` 取值：`miter` / `round` / `bevel`。
- 未显式给出时 Animate 默认平切端点。

## S4 填充透明度

样本文本：

```xml
<FillStyle index="1"><SolidColor color="#FF0000" alpha="0.5"/></FillStyle>
```

实测：矩形内部像素 `(255, 0, 0, 128)` —— RGB 不变，alpha=128（0.5×255）。
合成到白底约为 (255,127,127)，与 SVG `fill-opacity=0.5` 语义一致。
描边透明度同理写在 `<SolidStroke><fill><SolidColor color="..." alpha="..."/></fill></SolidStroke>`。

## S5 even-odd 孔洞

6 个变体（外框 100..400px，内框 150..250px 或重叠框 250..400px）的实测：

| 变体 | 重叠区像素 | 外框像素 | 是否成孔 |
| --- | --- | --- | --- |
| 单 Edge，嵌套，同向 | (0,0,0,0) | 红 | ✅ |
| 单 Edge，嵌套，反向 | (0,0,0,0) | 红 | ✅ |
| 双 Edge，嵌套，同向 | (0,0,0,0) | 红 | ✅ |
| 双 Edge，嵌套，反向 | (0,0,0,0) | 红 | ✅ |
| 双 Edge，重叠，同向 | (0,0,0,0) | 红 | ✅ |
| 双 Edge，重叠，反向 | (0,0,0,0) | 红 | ✅ |

样本文本：

```xml
<Edge fillStyle1="1" fillStyle0="0" edges="!2000 2000|8000 2000|8000 8000|2000 8000|2000 2000!3000 3000|5000 3000|5000 5000|3000 5000|3000 3000"/>
```

要点：

- Animate 对**同一 fillStyle** 的子路径按 even-odd 填充，**与绕向无关**：只要两个子路径重叠，重叠区就会被挖空。
- 这意味着 SVG 的 `fill-rule="nonzero"` 同色重叠图形不能直接塞进同一个 fillStyle——需要拆成不同 fillStyle 索引（同色也各占一个索引），或改色/拆层。
- 反过来，SVG 的 `fill-rule="evenodd"` 孔洞可以直接用同一 fillStyle 输出，无需额外处理。
- 孔洞若跨越不同颜色（如外红内蓝）不受影响：不同 fillStyle 各自成区域，内层直接覆盖。

## 对工具链的落地方式

| 结论 | 落地位置 |
| --- | --- |
| S1 | `xflgen.symbol_instance_xml` / `anbuild.Doc._instance_xml` 支持 6 值矩阵；`geom.Mat.to_xfl()` |
| S2 | `anbuild.Doc.tween(..., easing=...)` 写入 `acceleration`（命名缓动 → 整数），复杂缓动走 `rig.bake` 逐帧 |
| S3 | `xflgen.ShapeBuilder.stroke_index(color, weight, caps, joins, alpha)`；`svg_doc` 解析 `stroke-linecap/linejoin` |
| S4 | `ShapeBuilder.fill_index(color, alpha)`；`svg_doc` 解析 `fill-opacity`（写进颜色 alpha 或合成到颜色） |
| S5 | `svg_doc` 按 `fill-rule` 处理：`evenodd` → 同 fillStyle 多子路径；`nonzero` → 每个子路径独立 fillStyle 索引 |
