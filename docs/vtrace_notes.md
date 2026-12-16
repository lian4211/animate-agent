# 位图临摹闭环实验台账（vtrace / vtracer 1.0.0 / Animate 2020）

> 结论全部来自实跑：参考图 `506×551` 鲸鱼娘位图 → `vtrace.py` 闭环搜索 → `svgcomp` 合成 → Animate 渲染逐像素比对。
> 复跑：`python vtrace.py trace ref.png out_dir --scale 3 --strategy coord --passes 2`
> 工程侧脚本：`final_project/dfy/girl_trace.py`（6 状态变体），校验数据在 `out/_trace/search3/report.json`。

## 0. 一句话结论

临摹精度取决于「描摹 → 渲染 → 比对 → 修正」闭环，不取决于手写 path 的造型能力。
把 agent 从「画师」换成「描摹质检员 + 参数调度员」：预处理（抠背景 / 放大）→ vtracer 曲线拟合 →
无头浏览器渲染 → SSIM / MAE / 边缘误差 / 差异热图 → 参数坐标下降 → 最优结果经布尔合成入库 Animate。

## 1. 闭环流程与实测数据（参考图 506×551 → 矢量）

| 阶段 | 做法 | 实测结果 |
| --- | --- | --- |
| 背景分离 | 高斯平滑(3×3)后从四边泛洪，容差 `tol=3`，保留最大连通域 + 填洞(<400px) + alpha 羽化 σ=0.6 | 渐变蓝底整块去掉，尾巴/鞋/发丝完整；水印因不连主体被自动丢弃 |
| 预处理 | LANCZOS 放大 3 倍（1518×1653） | 3× 比 2× 的 SSIM 0.905 vs 0.886；4× 反而 0.901 且路径/体积更大 |
| 描摹 | vtracer `hierarchical="cutout"` + `mode="spline"` | 单次 1.5s，输出互不重叠色块（60 个随机采样点 0 重叠） |
| 评审 | 渲染 1× 图与原图透明角色（白底合成）比对：SSIM / MAE / edge_mae / PSNR + 差异热图 | 最优 SSIM 0.9047、MAE 6.52、edge_mae 21.2、1538 条路径、698KB |
| 参数搜索 | 坐标下降 2 轮，共 35 个候选（每次 ~5s） | 基线 0.8859/2245 条 → 最优 0.9047/1538 条（3 分钟） |
| 入库 Animate | `svgcomp.composite_svg(disjoint=True, gap=0.15)` → `symbol_svg(..., disjoint=True)` | 1538 条路径合成 1.7s；Animate 渲染 vs 浏览器参考 holes=62px(0.05%)，平均色差 1.05 |

## 2. vtracer 1.0.0 参数实测（3× 放大，其余取默认）

| 参数 | 取值 → (SSIM / 路径数 / 体积) | 结论 |
| --- | --- | --- |
| `color_precision` | 4 → 0.735 / 254；**5 → 0.530 / 28**；6 → 0.886 / 2245；7 → 0.909 / 3109；8 → 0.914 / 3600+ | **4/5 会把整图塌成几十条路径**（色阶被并掉），可用区间 6~8；7 是保真与体积的甜点 |
| `filter_speckle` | 2 → 0.891 / 7694；4 → 0.911 / 6573；8 → 0.906 / 2782；12 → 0.905 / 1538；14 → 0.893 / 1082；16 → 0.889 / 871 | **路径数的主闸门**；每翻一倍路径数约减半，SSIM 单调缓降；12 左右性价比最高 |
| `layer_difference` | 8 → 0.903 / 1700；12 → 0.902 / 1632；16 → 0.901 / 1538；20 → 0.898 / 1419；24 → 0.885 / 1984 | 小值保留更多渐变色阶但路径增多；16 为默认甜点 |
| `simplify` | 0.8 → 0.887 / 734KB；1.0 → 0.905 / 698KB；1.5 → 0.903 / 690KB；2.4 → 0.885 / 588KB | 只影响体积与曲线贴合度，几乎不改路径数；人物 1.0~1.5 起步 |
| `corner_threshold` | 45 → 0.9047；60 → 0.9042；75 → 0.9037 | 45 更贴合五官/发梢转折，略增体积 |
| `length_threshold` | 2.0 / 4.0 / 6.0 → 0.8860 / 0.8859 / 0.8859 | 影响可忽略 |
| `hierarchical` | `cutout` 1161 条互不重叠；`stacked` 1186 条（底层是整图剪影，层间嵌套） | **入库 Animate 选 cutout**：stacked 走覆盖并集 200 层就要 0.7s，1186 层会卡死 |

## 3. 指标与决策阈值（`vtrace.evaluate` / `search`）

- `ssim`：结构保真（轮廓/比例），选参主指标；`mae`：平均绝对色差；`edge_mae`：目标图边缘带（梯度>40 膨胀 1px）的色差，对线条/五官更敏感；`psnr` 参考。
- `max_paths`：路径数上限，超限候选标记 `rejected` 不参与最优评选——在保真与 Animate 可导入性/体积之间取平衡（本次设 1600，把 SSIM 0.914/1821 条的候选挡掉，选 0.905/1538 条）。
- `error_regions(d, block=48, top=5)`：误差最大的块，用于判断该不该局部重描。本次 Top5 全在轮廓边缘带（发梢、鞋边、耳朵），说明无需区域重描。
- 阈值建议：人物关键帧 SSIM < 0.85 回退重描；路径数 > 2000 时先提 `filter_speckle` 再考虑降 `color_precision`。

## 4. 状态变体：局部重绘 + 同参重描

全身只描一次，表情差异靠「改位图 → 用同一套参数重描」，保证 6 个状态造型 100% 一致：

1. 擦嘴：椭圆 `(307,248) r=(22,14)` + 右上嘴角小椭圆 `(322,239) r=(7,5)` 做掩膜，`cv2.inpaint(r=4)` 补肤色；
   - 椭圆不能压到下巴阴影（y≥262），否则 inpaint 会把领口深色拖上来形成「胡子」污渍；
   - 只用一个椭圆时嘴角（~325,238）残留成小勾，必须补第二个小椭圆。
2. 重绘：在 4× 超采样画布上画嘴（线宽 2.1px、描边色 `#68383C`、内色 `#FAA8A0`），缩回 1× 再放大 3× 描摹；
   - ω 咀嚼嘴（eat）、小圆嘴（think / puff）、闭嘴微笑弧线（proud）；puff 额外叠两片半透明腮红。
3. 用 `BEST` 参数重描每个变体：每个 1593~1602 条路径，全身其余部分与 idle 完全一致。

## 5. 入库 Animate 的链路（已集成进工具链）

- `svgcomp.composite_part(..., disjoint=True)`：输入图元已互不重叠时跳过 O(n²) 覆盖并集，只做 `_shrink(gap=0.15)` + 碎轮廓过滤；1500+ 条路径 1.7s（非 disjoint 会卡死）。
- `anbuild.symbol_svg(name, svg, part=..., origin=..., disjoint=True)`：合并进单个 `<DOMShape>`，纯填充、互不重叠、互不共边。
- 坐标包装：`vtrace.wrap_svg(svg, 506, 551, scale=1/3, group_id="girl_idle")` 把 3× 描摹坐标缩回原图坐标系，注册点取脚底 `(310,525)`，场景缩放 0.65。
- 代价：6 个状态使 `.fla` 688KB → 3.44MB、`.swf` 268KB → 1.07MB、构建+渲染 1 分 23 秒 → 2 分 48 秒；SWF 标签仍只有 `DefineShape/2/3`（6 个 `DefineShape2` 各约 15 万字节即角色状态），**无任何位图标签**。
- 观感提示：`gap=0.15` 的接缝在 1:1 正常观看尺寸不可见，2× 以上放大才看到细缝（属预期）；若必须放大展示，可提高 `filter_speckle` 减少色块数量。

## 6. 踩坑清单

- **rembg 不可靠**：`isnet-anime` 模型 176MB，下载极慢；渐变纯色底用「平滑 + 小容差泛洪」足够，容差放大到 7 会漏进深蓝尾巴。
- **大容差/固定阈值分割都不行**：多项式拟合背景模型被斜向光带干扰（前景比例 0.5+）；泛洪 `tol=3` 最稳。
- **Windows 文件名**：候选 tag 含 `:`/`=` 时 Chrome 截图路径非法会卡住，`_safe_tag` 统一替换。
- **不要用 `stacked` 描摹结果直接合成**：嵌套底层导致覆盖并集 O(n²)，`cutout` 才是入库首选。
- **变体数量与体量**：每多一个状态多约 0.5MB `.fla`；状态只改小区域时仍要整图重描（vtracer 不支持局部 patch）。

## 7. 复现命令

```bash
pip install vtracer                 # 描摹引擎（另有 Pillow/numpy；指标用 scikit-image，缺失时退回内置简化 SSIM）
python vtrace.py trace ref.png out_dir --scale 3 --strategy coord --passes 2
python vtrace.py eval  ref.png out_dir/best.svg eval_dir
# 工程侧：6 状态描摹素材 → 全片重建
python final_project/dfy/girl_trace.py --force --eval
ANIMATE_EXE="<Animate.exe>" python final_project/dfy/build_dafieyu.py --render
```
