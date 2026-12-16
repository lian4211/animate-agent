# -*- coding: utf-8 -*-
"""vtrace.py —— 位图临摹闭环：抠背景 → 放大预处理 → 描摹 → 渲染 → 指标评审 → 参数搜索

定位：临摹（位图 → 矢量）不是"生成"，而是"估计 + 验证"。agent 不直接手写 path，
而是调度描摹器（vtracer，可选 potrace 线稿层）、用渲染图与原图做像素/结构比对，
再按指标定向修正参数，直到保真度达标。

用法（命令行）：
    python vtrace.py trace  ref.png  out_dir  [--scale 2] [--strategy coord|grid|none] [--passes 2]
    python vtrace.py eval   ref.png  candidate.svg  out_dir

作为库使用：
    from vtrace import cut_background, prepare, trace_svg, render_svg, evaluate, search
    rgba = prepare("ref.png", scale=3)          # PIL RGBA，已去背景并放大
    svg  = trace_svg(rgba, simplify=1.5, ...)   # vtracer 描摹，返回 SVG 文本（含 viewBox）
    rep  = search("ref.png", "out", scale=3)    # 闭环参数搜索：渲染-比对-修正

依赖：vtracer（`pip install vtracer`）、Pillow、numpy；指标用 scikit-image（缺失时退回
内置简化 SSIM）；渲染用 svgshot（无头 Chrome/Edge）；potrace 线稿层可选（potracer 或 CLI）。
"""
import json
import os
import sys
import time

import numpy as np

# ------------------------------------------------------------------ 背景分离

def _to_pil(img):
    from PIL import Image
    if isinstance(img, Image.Image):
        return img
    if isinstance(img, str):
        return Image.open(img)
    return Image.fromarray(np.asarray(img))


def _flood_bg(rgb_u8, tol=3):
    """从四边泛洪填充背景：比较相邻像素（平滑后）的颜色差，容差 tol 逐像素收紧，
    平滑的渐变背景能被整体吃掉，而角色描边会截断填充，不会像大容差那样漏进角色。"""
    import cv2
    from collections import deque
    h, w = rgb_u8.shape[:2]
    sm = cv2.GaussianBlur(rgb_u8, (3, 3), 0).astype(np.int16)
    vis = np.zeros((h, w), bool)
    dq = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not vis[y, x]:
                vis[y, x] = True
                dq.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not vis[y, x]:
                vis[y, x] = True
                dq.append((x, y))
    while dq:
        x, y = dq.popleft()
        c = sm[y, x]
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not vis[ny, nx]:
                if int(np.abs(sm[ny, nx] - c).max()) <= tol:
                    vis[ny, nx] = True
                    dq.append((nx, ny))
    return vis


def cut_background(img, tol=3, feather=0.6, keep="largest", min_area=200, fill_holes=400):
    """把纯色/渐变背景的位图变成透明底 RGBA（PIL Image）。

    tol：泛洪容差（默认 3，越小越保守、越不容易漏进角色）。
    feather：alpha 羽化高斯 sigma（像素），0 表示硬边。
    keep："largest" 只保留最大连通域（角色主体）；"all" 保留所有面积 ≥ min_area 的连通域
    （例如角色 + 漂浮气泡）。
    fill_holes：面积小于该值的内部孔洞回填为前景（避免角色内部被误判为背景）。
    """
    import cv2
    from PIL import Image
    pil = _to_pil(img).convert("RGB")
    rgb = np.array(pil)
    h, w = rgb.shape[:2]
    bg = _flood_bg(rgb, tol=tol)
    fg = ~bg
    n, lab, st, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), 8)
    if n <= 1:
        mask = fg.astype(np.uint8)
    elif keep == "largest":
        main = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        mask = (lab == main).astype(np.uint8)
    else:
        keep_ids = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= min_area]
        mask = np.isin(lab, keep_ids).astype(np.uint8)
    if fill_holes:
        inv = (1 - mask).astype(np.uint8)
        n2, lab2, st2, _ = cv2.connectedComponentsWithStats(inv, 4)
        for i in range(1, n2):
            if st2[i, cv2.CC_STAT_AREA] < fill_holes:
                mask[lab2 == i] = 1
    alpha = mask.astype(np.float32)
    if feather:
        alpha = cv2.GaussianBlur(alpha, (0, 0), float(feather))
    rgba = np.dstack([rgb, np.clip(alpha * 255.0 + 0.5, 0, 255).astype(np.uint8)])
    return Image.fromarray(rgba, "RGBA")


def prepare(img, scale=2, crop=None, tol=3, feather=0.6, keep="largest", min_area=200,
            fill_holes=400, denoise=0):
    """抠背景 + 裁剪 + 放大（LANCZOS）。返回放大后的 RGBA PIL Image。

    scale：描摹前放大倍数。每条边缘上的像素越多，描摹器能依循的信息越多，
    小尺寸参考图（如 500px 级）放大 2~3 倍后描摹，五官/发梢明显更干净。
    crop：(left, top, right, bottom) 原图像素坐标，先裁剪再抠图（局部重描时用）。
    denoise：>0 时在放大前做双边滤波去噪（保边，抑制 JPEG 噪点变成碎路径）。
    """
    import cv2
    from PIL import Image
    pil = _to_pil(img).convert("RGB")
    if crop:
        pil = pil.crop(tuple(int(v) for v in crop))
    rgba = cut_background(pil, tol=tol, feather=feather, keep=keep, min_area=min_area,
                          fill_holes=fill_holes)
    arr = np.array(rgba)
    if denoise:
        rgb = cv2.bilateralFilter(arr[:, :, :3], 5, float(denoise), 3.0)
        arr = np.dstack([rgb, arr[:, :, 3]])
    if scale and scale != 1:
        w, h = rgba.size
        arr = np.array(Image.fromarray(arr, "RGBA").resize((int(round(w * scale)), int(round(h * scale))),
                                                           Image.LANCZOS))
    return Image.fromarray(arr, "RGBA")


# ------------------------------------------------------------------ 描摹

DEFAULT_CONFIG = {
    "mode": "spline",            # 曲线拟合（不要用 pixel/polygon）
    "hierarchical": "cutout",    # cutout：输出互不重叠的色块，Animate 合成快且稳
    "clustering": "color-cluster",
    "filter_speckle": 8,         # 去掉小于 N 像素的碎斑
    "color_precision": 6,        # 颜色位数精度：低=抽象可控，高=接近原图但碎块多
    "layer_difference": 16,      # 层间颜色差阈值：小=保留更多渐变色阶
    "corner_threshold": 60,      # 拐角阈值（度）：保留五官/发梢的锐利转折
    "length_threshold": 4.0,
    "max_iterations": 10,
    "splice_threshold": 45,
    "simplify": 1.5,             # 简化：真正左右保真度与体积的参数，人物 1.0~1.5 起步
    "path_precision": 2,
}


def trace_svg(rgba_img, **cfg):
    """用 vtracer 描摹 RGBA 图，返回带 viewBox 的 SVG 文本（坐标 = 输入图像像素）。"""
    import vtracer
    from PIL import Image
    pil = _to_pil(rgba_img).convert("RGBA")
    w, h = pil.size
    conf = dict(DEFAULT_CONFIG)
    conf.update({k: v for k, v in cfg.items() if v is not None})
    c = vtracer.Config(**conf)
    svg = vtracer.convert_pixels(pil.tobytes(), w, h, c)
    # 补 viewBox，浏览器/矢量工具按原图尺寸缩放
    head = '<svg version="1.1" xmlns="http://www.w3.org/2000/svg"'
    if "viewBox" not in svg:
        svg = svg.replace(head, head + ' viewBox="0 0 %d %d"' % (w, h), 1)
    return svg


def wrap_svg(svg_text, out_w, out_h, scale=1.0, group_id="art"):
    """把描摹 SVG 包进指定 viewBox/坐标系的 <g id=group_id>，便于按原图坐标系排版。

    scale：描摹坐标 → 输出坐标的缩放（如放大 3 倍描摹后缩回原图尺寸传 1/3）。
    """
    body = svg_text
    if "<path" in body:
        body = body[body.index("<path"):body.rindex("</svg>")]
    g = '<g id="%s"%s>%s</g>' % (
        group_id, (' transform="scale(%s)"' % ("%.6f" % scale).rstrip("0").rstrip(".")) if scale != 1 else "",
        body)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %g %g" width="%g" height="%g">\n%s\n</svg>\n'
            % (out_w, out_h, out_w, out_h, g))


# ------------------------------------------------------------------ 渲染与评审

def render_svg(svg_text, out_png, w, h, bg="#FFFFFF"):
    """用无头浏览器把 SVG 渲染为 PNG（透明底时 bg=None）。"""
    import svgshot
    return svgshot.shot_svg(svg_text, out_png, w, h, scale=1, bg=bg)


def composite_on_bg(rgba_img, bg=(255, 255, 255)):
    """把 RGBA 合成到纯色底上，返回 RGB PIL Image（用于与描摹渲染图同底比对）。"""
    from PIL import Image
    pil = _to_pil(rgba_img).convert("RGBA")
    back = Image.new("RGBA", pil.size, tuple(bg) + (255,))
    return Image.alpha_composite(back, pil).convert("RGB")


def _ssim(a, b):
    try:
        from skimage.metrics import structural_similarity
        return float(structural_similarity(a, b, channel_axis=2, data_range=255))
    except Exception:
        # 简化 SSIM：全局均值/方差/协方差，8x8 网格均值
        a = a.astype(np.float64)
        b = b.astype(np.float64)
        vals = []
        h, w = a.shape[:2]
        for y in range(0, h - 7, 8):
            for x in range(0, w - 7, 8):
                pa, pb = a[y:y + 8, x:x + 8], b[y:y + 8, x:x + 8]
                mu_a, mu_b = pa.mean(), pb.mean()
                va, vb = pa.var(), pb.var()
                cov = ((pa - mu_a) * (pb - mu_b)).mean()
                c1, c2 = 6.5025, 58.5225
                vals.append(((2 * mu_a * mu_b + c1) * (2 * cov + c2)) /
                            ((mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2)))
        return float(np.mean(vals)) if vals else 1.0


def evaluate(target_rgb, cand_rgb):
    """比较两张同尺寸 RGB 图，返回 {"ssim", "mae", "psnr", "edge_mae"} 与差异热图数组。

    ssim：结构保真度（轮廓/比例）；mae：平均绝对色差；edge_mae：只在目标图边缘带
    （梯度大的像素）统计色差，更敏感地反映线条/轮廓偏差；diff：0~255 热图。
    """
    a = np.array(_to_pil(target_rgb).convert("RGB")).astype(np.float64)
    b = np.array(_to_pil(cand_rgb).convert("RGB")).astype(np.float64)
    if a.shape != b.shape:
        from PIL import Image
        b = np.array(Image.fromarray(b.astype(np.uint8)).resize((a.shape[1], a.shape[0]), Image.LANCZOS)).astype(np.float64)
    d = np.abs(a - b).mean(axis=2)
    mae = float(d.mean())
    mse = float(((a - b) ** 2).mean())
    psnr = float(10 * np.log10(255.0 * 255.0 / mse)) if mse > 1e-9 else 99.0
    # 边缘带：目标图梯度 > 40 的像素膨胀 1px
    g = np.abs(np.diff(a.mean(axis=2), axis=0, prepend=a[:1].mean(axis=2)))
    g += np.abs(np.diff(a.mean(axis=2), axis=1, prepend=a[:, :1].mean(axis=2)))
    edge = g > 40
    try:
        import cv2
        edge = cv2.dilate(edge.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    except Exception:
        pass
    edge_mae = float(d[edge].mean()) if edge.any() else 0.0
    diff = np.clip(d * 3.0, 0, 255).astype(np.uint8)
    return {"ssim": _ssim(a.astype(np.uint8), b.astype(np.uint8)), "mae": mae, "psnr": psnr,
            "edge_mae": edge_mae, "diff": diff, "d": d}


def error_regions(d, block=48, top=5):
    """按块统计差异，返回误差最大的若干块 [(mean_err, (x0,y0,x1,y1)), ...]，用于定位重描区域。"""
    h, w = d.shape[:2]
    out = []
    for y in range(0, h, block):
        for x in range(0, w, block):
            blk = d[y:min(y + block, h), x:min(x + block, w)]
            out.append((float(blk.mean()), (x, y, min(x + block, w), min(y + block, h))))
    out.sort(key=lambda t: -t[0])
    return out[:top]


def _save_side(target, cand, path, diff=None):
    from PIL import Image
    w, h = target.size
    side = Image.new("RGB", (w * 2, h), (255, 255, 255))
    side.paste(target, (0, 0))
    side.paste(cand, (w, 0))
    side.save(path)


# ------------------------------------------------------------------ 闭环搜索

# 坐标下降的参数候选（人物临摹起始配置，见模块文档）
# 注意：实测 vtracer 1.0.0 的 color_precision 取值 4/5 会把整图塌成几十条路径（色阶被并掉），
# 可用区间从 6 起；filter_speckle 是路径数的主要闸门；simplify 只影响体积与曲线细节。
SEARCH_SPACE = [
    ("color_precision", [6, 7, 8]),
    ("filter_speckle", [4, 6, 8, 10, 12, 14, 16]),
    ("layer_difference", [8, 12, 16, 20]),
    ("simplify", [1.0, 1.5, 2.0]),
    ("corner_threshold", [45, 60, 75]),
]


def _safe_tag(tag):
    """把候选标签转成合法文件名（Windows 文件名不能含 : = 等字符）。"""
    out = []
    for ch in str(tag):
        out.append(ch if (ch.isalnum() or ch in "-_.") else "_")
    return "".join(out)


def _eval_candidate(target_rgb, rgba, cfg, out_dir, tag, bg="#FFFFFF"):
    """描摹 → 包装 → 渲染 → 指标。返回 (metrics, svg_text, cand_rgb, diff_array)。"""
    from PIL import Image
    w, h = rgba.size
    svg = trace_svg(rgba, **cfg)
    png = os.path.join(out_dir, "_cand_%s.png" % _safe_tag(tag))
    render_svg(svg, png, w, h, bg=bg)
    cand = Image.open(png).convert("RGB")
    if cand.size != target_rgb.size:
        cand = cand.resize(target_rgb.size, Image.LANCZOS)
    m = evaluate(target_rgb, cand)
    return m, svg, cand, m["diff"]


def search(img, out_dir, scale=3, crop=None, strategy="coord", passes=2, base_config=None,
           space=None, tol=3, feather=0.6, denoise=0, bg="#FFFFFF", verbose=True,
           keep="largest", max_paths=None):
    """闭环参数搜索：同一张参考图跑多组描摹参数，按 SSIM 选最优并落盘报告。

    img：参考位图路径/PIL Image。
    scale：描摹前放大倍数。
    strategy："coord" 坐标下降（快，默认）；"grid" 全组合网格（慢而全）；"none" 只跑基准配置。
    passes：坐标下降轮数。
    max_paths：路径数上限（None=不限）。超过上限的候选标记 rejected，不参与最优评选——
    用于在保真度与 Animate 可导入性/文件体积之间取平衡。
    返回 report dict，并写出：report.json、best.svg、best.png、best_diff.png、best_side.png。
    """
    from PIL import Image
    os.makedirs(out_dir, exist_ok=True)
    orig = _to_pil(img).convert("RGB")
    if crop:
        orig = orig.crop(tuple(int(v) for v in crop))
    ow, oh = orig.size
    rgba = prepare(orig, scale=scale, tol=tol, feather=feather, denoise=denoise, keep=keep)
    # 目标图：原尺寸透明角色合成到 bg 上
    small_rgba = prepare(orig, scale=1, tol=tol, feather=feather, denoise=denoise, keep=keep)
    target_rgb = composite_on_bg(small_rgba, bg=tuple(int(bg[i:i + 2], 16) for i in (1, 3, 5)))
    target_rgb.save(os.path.join(out_dir, "target.png"))
    cfg = dict(DEFAULT_CONFIG)
    if base_config:
        cfg.update(base_config)
    results = []
    t_start = time.time()

    def better(r, b):
        return (not r.get("rejected")) and r["ssim"] > b["ssim"] + 1e-4

    def run(c, tag):
        t0 = time.time()
        m, svg, cand, diff = _eval_candidate(target_rgb, rgba, c, out_dir, tag, bg=bg)
        rec = {"tag": tag, "ssim": round(m["ssim"], 5), "mae": round(m["mae"], 3),
               "edge_mae": round(m["edge_mae"], 3), "psnr": round(m["psnr"], 3),
               "paths": svg.count("<path"), "bytes": len(svg), "cfg": dict(c),
               "sec": round(time.time() - t0, 2)}
        if max_paths is not None and rec["paths"] > max_paths:
            rec["rejected"] = True
        results.append(rec)
        if verbose:
            print("[%2d] %-28s ssim=%.4f mae=%.2f edge=%.2f paths=%d%s (%.1fs)" % (
                len(results), tag, rec["ssim"], rec["mae"], rec["edge_mae"], rec["paths"],
                " REJECT" if rec.get("rejected") else "", rec["sec"]))
        return rec, svg, cand, diff

    rec, best_svg, best_cand, best_diff = run(cfg, "base")
    best = rec if not rec.get("rejected") else None
    if best is None:
        # 基准配置路径数超限：先跑一个更"省路径"的兜底配置，避免搜索从被拒候选起步
        fb = dict(cfg)
        fb.update({"simplify": 2.4, "filter_speckle": 12, "color_precision": 6, "layer_difference": 20})
        r, svg, cand, diff = run(fb, "fallback_compact")
        if not r.get("rejected"):
            best, best_svg, best_cand, best_diff = r, svg, cand, diff
        else:
            best, best_svg, best_cand, best_diff = r, svg, cand, diff  # 仍然超限则接受最省的
    if strategy == "grid":
        sp = space if space is not None else SEARCH_SPACE
        import itertools
        keys = [k for k, _ in sp]
        for combo in itertools.product(*[v for _, v in sp]):
            c = dict(best["cfg"])
            c.update(dict(zip(keys, combo)))
            r, svg, cand, diff = run(c, "+".join("%s=%s" % (k, v) for k, v in zip(keys, combo)))
            if better(r, best):
                best, best_svg, best_cand, best_diff = r, svg, cand, diff
    elif strategy == "coord":
        sp = space if space is not None else SEARCH_SPACE
        for p in range(passes):
            improved = False
            for key, vals in sp:
                for v in vals:
                    if v == best["cfg"].get(key):
                        continue
                    c = dict(best["cfg"])
                    c[key] = v
                    r, svg, cand, diff = run(c, "p%d_%s=%s" % (p + 1, key, v))
                    if better(r, best):
                        best, best_svg, best_cand, best_diff = r, svg, cand, diff
                        improved = True
            if verbose:
                print("pass %d done, best ssim=%.4f (%s)" % (p + 1, best["ssim"],
                      "improved" if improved else "stable"))
            if not improved:
                break

    # 落盘最优结果（包回原图坐标系）
    wrapped = wrap_svg(best_svg, ow, oh, scale=1.0 / scale, group_id="art")
    open(os.path.join(out_dir, "best.svg"), "w", encoding="utf-8").write(wrapped)
    open(os.path.join(out_dir, "best_raw.svg"), "w", encoding="utf-8").write(best_svg)
    best_cand.save(os.path.join(out_dir, "best.png"))
    from PIL import Image as _I
    _I.fromarray(best_diff).save(os.path.join(out_dir, "best_diff.png"))
    _save_side(target_rgb, best_cand, os.path.join(out_dir, "best_side.png"))
    for f in os.listdir(out_dir):
        if f.startswith("_cand_"):
            try:
                os.remove(os.path.join(out_dir, f))
            except OSError:
                pass
    regions = error_regions(np.abs(np.array(target_rgb).astype(float) - np.array(best_cand).astype(float)).mean(axis=2))
    report = {
        "image": img if isinstance(img, str) else "<image>",
        "size": [ow, oh], "scale": scale, "strategy": strategy,
        "elapsed_sec": round(time.time() - t_start, 1),
        "best": best,
        "best_metrics": {"ssim": best["ssim"], "mae": best["mae"], "edge_mae": best["edge_mae"],
                         "psnr": best["psnr"]},
        "top_error_regions": [{"mean_err": round(e, 2), "box": list(b)} for e, b in regions],
        "candidates": sorted(results, key=lambda r: -r["ssim"]),
    }
    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    if verbose:
        print("best:", best["tag"], "ssim=%.4f mae=%.2f paths=%d -> %s" % (
            best["ssim"], best["mae"], best["paths"], os.path.join(out_dir, "best.svg")))
    return report


def evaluate_file(ref_img, svg_path, out_dir, bg="#FFFFFF", tol=3, feather=0.6):
    """独立评审：参考位图 vs 任意 SVG（如已有素材/合成结果），输出指标与差异图。"""
    from PIL import Image
    os.makedirs(out_dir, exist_ok=True)
    orig = _to_pil(ref_img).convert("RGB")
    ow, oh = orig.size
    small = prepare(orig, scale=1, tol=tol, feather=feather)
    target = composite_on_bg(small, bg=tuple(int(bg[i:i + 2], 16) for i in (1, 3, 5)))
    svg_text = open(svg_path, encoding="utf-8").read()
    png = os.path.join(out_dir, "cand.png")
    render_svg(svg_text, png, ow, oh, bg=bg)
    cand = Image.open(png).convert("RGB")
    m = evaluate(target, cand)
    Image.fromarray(m["diff"]).save(os.path.join(out_dir, "diff.png"))
    _save_side(target, cand, os.path.join(out_dir, "side.png"))
    out = {k: round(m[k], 5) for k in ("ssim", "mae", "edge_mae", "psnr")}
    with open(os.path.join(out_dir, "eval.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    return out


def main(argv):
    if len(argv) < 2 or argv[1] not in ("trace", "eval"):
        print(__doc__)
        return 1
    cmd = argv[1]
    args = argv[2:]
    if cmd == "trace":
        src, out_dir = args[0], args[1]
        scale, strategy, passes = 2, "coord", 2
        i = 2
        while i < len(args):
            if args[i] == "--scale":
                scale = float(args[i + 1]); i += 2
            elif args[i] == "--strategy":
                strategy = args[i + 1]; i += 2
            elif args[i] == "--passes":
                passes = int(args[i + 1]); i += 2
            else:
                i += 1
        rep = search(src, out_dir, scale=scale, strategy=strategy, passes=passes)
        print(json.dumps({"best": rep["best"], "top_error_regions": rep["top_error_regions"]},
                         ensure_ascii=False))
    elif cmd == "eval":
        src, svg_path, out_dir = args[0], args[1], args[2]
        print(json.dumps(evaluate_file(src, svg_path, out_dir), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
