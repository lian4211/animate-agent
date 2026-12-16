# -*- coding: utf-8 -*-
"""
scripts/vectorize.py —— 立绘/位图 → 多分件 SVG（P2 可选数据通道）

流程：位图 RGBA →（可选 rembg 抠背景）→ 分件（alpha 连通域 / 颜色聚类）
      → 轮廓矢量化（cv2 / 内置 marching-squares 纯 Python 兜底；vtracer 可选）
      → 输出含 <g id="part_xxx"> 的 SVG（可直接被 svg_doc / doc.symbol_svg 导入）
      → 可选输出 rig 初始件建议 JSON（关节位置需人工确认，半自动）

依赖：
  必需：Pillow
  可选：numpy / opencv-python（更快轮廓）、rembg（抠背景）、vtracer（曲线拟合）

用法：
  python scripts/vectorize.py portrait.png -o portrait_parts.svg
  python scripts/vectorize.py portrait.png -o out.svg --parts colors --k 5 --rembg
  python scripts/vectorize.py portrait.png -o out.svg --parts alpha --min-area 200
  python scripts/vectorize.py portrait.png -o out.svg --rig-stub rig_parts.json
  python scripts/vectorize.py portrait.png -o out.svg --check   # 用 svg_doc 回读校验
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

__all__ = ["vectorize", "trace_mask_builtin", "trace_mask_cv2", "simplify_closed",
           "connected_components", "mask_to_svg_path", "rgb_to_hex"]


# ================================================================ 图像基础
def _require_pil():
    try:
        from PIL import Image  # noqa: F401
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("vectorize 需要 Pillow：pip install pillow") from e


def load_rgba(path, rembg=False):
    """读取图片为 RGBA；rembg=True 时先做背景移除（缺依赖则告警并继续）"""
    _require_pil()
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    if rembg:
        try:
            from rembg import remove
            import io
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            im = Image.open(io.BytesIO(remove(buf.getvalue()))).convert("RGBA")
        except Exception as e:
            print(f"[warn] rembg 不可用（{type(e).__name__}: {e}），沿用原图 alpha",
                  file=sys.stderr)
    return im


def _pixels(im):
    """Pillow 13+ 用 get_flattened_data（getdata 已弃用）"""
    fn = getattr(im, "get_flattened_data", None)
    return list(fn()) if fn else list(im.getdata())


def rgb_to_hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(c)))) for c in rgb[:3])


# ================================================================ 连通域 / 分件
def connected_components(mask, w, h, min_area=1):
    """二值掩码 4 连通域（纯 Python BFS）。返回 [{"mask": [0/1]*w*h, "area", "bbox"}]"""
    seen = [0] * (w * h)
    out = []
    for start in range(w * h):
        if not mask[start] or seen[start]:
            continue
        stack = [start]
        seen[start] = 1
        comp = []
        while stack:
            i = stack.pop()
            comp.append(i)
            x, y = i % w, i // w
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < w and 0 <= ny < h:
                    ni = ny * w + nx
                    if mask[ni] and not seen[ni]:
                        seen[ni] = 1
                        stack.append(ni)
        if len(comp) < min_area:
            continue
        cm = [0] * (w * h)
        xs = [i % w for i in comp]
        ys = [i // w for i in comp]
        for i in comp:
            cm[i] = 1
        out.append({"mask": cm, "area": len(comp),
                    "bbox": [min(xs), min(ys), max(xs) + 1, max(ys) + 1]})
    out.sort(key=lambda c: -c["area"])
    return out


def _color_parts(rgb, alpha, w, h, k, min_area):
    """颜色聚类分件：PIL MEDIANCUT 量化到 k 色，每色取最大连通块合并为一件"""
    _require_pil()
    from PIL import Image
    rgb_img = Image.new("RGB", (w, h))
    rgb_img.putdata([tuple(px) for px in rgb])
    q = rgb_img.quantize(colors=max(2, int(k)), method=Image.MEDIANCUT)
    pal = q.getpalette()
    idxs = _pixels(q)
    parts = []
    for ci in range(max(2, int(k))):
        mask = [1 if (alpha[i] and idxs[i] == ci) else 0 for i in range(w * h)]
        area = sum(mask)
        if area < min_area:
            continue
        # 该颜色块的平均色（用原图 RGB 求均值，避免调色板偏差）
        rs = gs = bs = 0.0
        n = 0
        for i, v in enumerate(mask):
            if v:
                rs += rgb[i][0]
                gs += rgb[i][1]
                bs += rgb[i][2]
                n += 1
        color = (rs / n, gs / n, bs / n)
        parts.append({"mask": mask, "area": area, "color": color, "bbox": _bbox(mask, w, h)})
    parts.sort(key=lambda c: -c["area"])
    return parts


def _bbox(mask, w, h):
    x0, y0, x1, y1 = w, h, -1, -1
    for i, v in enumerate(mask):
        if v:
            x, y = i % w, i // w
            if x < x0:
                x0 = x
            if x > x1:
                x1 = x
            if y < y0:
                y0 = y
            if y > y1:
                y1 = y
    return [x0, y0, x1 + 1, y1 + 1] if x1 >= 0 else None


# ================================================================ 轮廓追踪
def simplify_closed(pts, tol=1.0):
    """闭合多边形 Douglas-Peucker 简化（tol 像素）"""
    n = len(pts)
    if n <= 4 or tol <= 0:
        return pts

    def dp(points, eps):
        if len(points) <= 2:
            return points
        ax, ay = points[0]
        bx, by = points[-1]
        dx, dy = bx - ax, by - ay
        den = math.hypot(dx, dy) or 1e-9
        best, bi = -1.0, 0
        for i in range(1, len(points) - 1):
            px, py = points[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / den
            if d > best:
                best, bi = d, i
        if best > eps:
            return dp(points[:bi + 1], eps)[:-1] + dp(points[bi:], eps)
        return [points[0], points[-1]]

    # 以距起点最远点切成两段分别简化
    far = max(range(n), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
    a = dp(pts[:far + 1], tol)
    b = dp(pts[far:] + [pts[0]], tol)
    out = a[:-1] + b[:-1]
    return out if len(out) >= 3 else pts


def trace_mask_builtin(mask, w, h, simplify=1.0):
    """内置轮廓追踪（纯 Python，零第三方依赖）：
    沿前景像素边缘收集有向边并串成闭环；外轮廓/孔洞都成为独立环，
    配合 fill-rule="evenodd" 表达孔洞。返回 [[(x,y), ...], ...]"""
    adj = {}

    def add(a, b):
        adj.setdefault(a, []).append(b)

    for y in range(h):
        row = y * w
        for x in range(w):
            if not mask[row + x]:
                continue
            if y == 0 or not mask[row - w + x]:
                add((x, y), (x + 1, y))
            if x == w - 1 or not mask[row + x + 1]:
                add((x + 1, y), (x + 1, y + 1))
            if y == h - 1 or not mask[row + w + x]:
                add((x + 1, y + 1), (x, y + 1))
            if x == 0 or not mask[row + x - 1]:
                add((x, y + 1), (x, y))
    loops = []
    while adj:
        start = next(iter(adj))
        cur = start
        loop = [cur]
        guard = 0
        while True:
            nxts = adj.get(cur)
            if not nxts:
                break
            nxt = nxts.pop()
            if not nxts:
                del adj[cur]
            cur = nxt
            if cur == start:
                break
            loop.append(cur)
            guard += 1
            if guard > 4 * w * h + 16:
                break
        if len(loop) >= 3:
            loops.append(simplify_closed(loop, simplify))
    return loops


def trace_mask_cv2(mask, w, h, simplify=1.0):
    """OpenCV 轮廓追踪（可选依赖，大图更快）。返回与 builtin 同结构的环列表"""
    import numpy as np
    import cv2
    arr = np.array(mask, dtype="uint8").reshape(h, w)
    contours, _ = cv2.findContours(arr, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    loops = []
    for c in contours:
        eps = max(0.0, float(simplify))
        approx = cv2.approxPolyDP(c, eps, True) if eps > 0 else c
        pts = [(float(p[0][0]) + 0.5, float(p[0][1]) + 0.5) for p in approx]
        if len(pts) >= 3:
            loops.append(pts)
    return loops


def mask_to_svg_path(loops):
    """把环列表拼成 SVG path d 字符串（M/L/Z）"""
    segs = []
    for loop in loops:
        if len(loop) < 3:
            continue
        d = "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in loop) + " Z"
        segs.append(d)
    return " ".join(segs)


def _trace(mask, w, h, simplify, engine):
    if engine == "cv2":
        return trace_mask_cv2(mask, w, h, simplify)
    if engine == "builtin":
        return trace_mask_builtin(mask, w, h, simplify)
    # auto
    try:
        return trace_mask_cv2(mask, w, h, simplify)
    except Exception:
        return trace_mask_builtin(mask, w, h, simplify)


# ================================================================ 主流程
def vectorize(image_path, out_svg, parts="auto", k=4, rembg=False, min_area=64,
              simplify=1.0, engine="auto", names=None, rig_stub=None,
              threshold=8):
    """立绘 → 多分件 SVG。返回统计 dict：{ok, svg, parts:[{id, area, bbox, color}]}"""
    _require_pil()
    im = load_rgba(image_path, rembg=rembg)
    w, h = im.size
    px = _pixels(im)
    alpha = [1 if p[3] > threshold else 0 for p in px]
    rgb = [(p[0], p[1], p[2]) for p in px]

    mode = parts
    if mode == "auto":
        mode = "colors" if k and int(k) > 1 else "alpha"
    raw_parts = []
    if mode == "colors":
        raw_parts = _color_parts(rgb, alpha, w, h, k, min_area)
        if not raw_parts:
            raw_parts = [{"mask": alpha, "area": sum(alpha), "bbox": _bbox(alpha, w, h),
                          "color": (128, 128, 128)}]
    else:
        comps = connected_components(alpha, w, h, min_area=min_area)
        if not comps:
            raise ValueError("图像 alpha 掩码为空（没有不透明像素）")
        for comp in comps:
            m = comp["mask"]
            rs = gs = bs = 0.0
            for i, v in enumerate(m):
                if v:
                    rs += rgb[i][0]
                    gs += rgb[i][1]
                    bs += rgb[i][2]
            n = max(1, comp["area"])
            raw_parts.append({"mask": m, "area": comp["area"], "bbox": comp["bbox"],
                              "color": (rs / n, gs / n, bs / n)})

    svg_parts = []
    group_xml = []
    for i, part in enumerate(raw_parts, start=1):
        pid = f"part_{i}"
        if names and i - 1 < len(names) and names[i - 1].strip():
            pid = names[i - 1].strip()
        loops = _trace(part["mask"], w, h, simplify, engine)
        d = mask_to_svg_path(loops)
        color = rgb_to_hex(part["color"])
        group_xml.append(
            f'  <g id="{pid}" data-part="{pid}">\n'
            f'    <path d="{d}" fill="{color}" fill-rule="evenodd"/>\n'
            f'  </g>')
        svg_parts.append({"id": pid, "area": part["area"], "bbox": part["bbox"],
                          "color": color, "loops": len(loops)})

    svg = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
           f'viewBox="0 0 {w} {h}">\n'
           + "\n".join(group_xml) + "\n</svg>\n")
    out_dir = os.path.dirname(os.path.abspath(out_svg))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_svg, "w", encoding="utf-8") as f:
        f.write(svg)

    stub = None
    if rig_stub:
        stub = make_rig_stub(svg_parts)
        with open(rig_stub, "w", encoding="utf-8") as f:
            json.dump(stub, f, ensure_ascii=False, indent=2)

    return {"ok": True, "svg": os.path.abspath(out_svg), "size": [w, h],
            "mode": mode, "parts": svg_parts, "rig_stub": stub}


def make_rig_stub(parts):
    """由分件 bbox 生成 rig 初始件建议（关节位置需人工确认）"""
    out = {"note": "自动生成的分件建议；关节枢轴位置需人工确认后在 rig.joint/part 中使用",
           "parts": []}
    for p in parts:
        x0, y0, x1, y1 = p["bbox"]
        out["parts"].append({
            "name": p["id"], "lib_name": "sym_" + p["id"],
            "bbox": p["bbox"],
            "suggested_joint_at": [round((x0 + x1) / 2.0, 1), round((y0 + y1) / 2.0, 1)],
            "top_center": [round((x0 + x1) / 2.0, 1), y0],
            "bottom_center": [round((x0 + x1) / 2.0, 1), y1],
        })
    return out


def _check_svg(svg_path):
    """用 svg_doc 回读校验：分件数与图元数"""
    try:
        import svg_doc
        doc = svg_doc.load_svg(svg_path)
        return {"ok": True, "parts": {p.name: len(p.items) for p in doc.parts}}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="立绘 → 多分件 SVG（可选依赖）")
    ap.add_argument("image", help="输入位图（PNG/JPG）")
    ap.add_argument("-o", "--out", required=True, help="输出 SVG 路径")
    ap.add_argument("--parts", choices=["auto", "alpha", "colors"], default="auto",
                    help="分件策略：alpha 连通域 / colors 颜色聚类 / auto（k>1 用 colors）")
    ap.add_argument("--k", type=int, default=4, help="颜色聚类数（parts=colors 时生效）")
    ap.add_argument("--rembg", action="store_true", help="先用 rembg 抠背景（可选依赖）")
    ap.add_argument("--min-area", type=int, default=64, help="最小分件像素面积")
    ap.add_argument("--simplify", type=float, default=1.0, help="轮廓简化容差 px")
    ap.add_argument("--engine", choices=["auto", "cv2", "builtin"], default="auto")
    ap.add_argument("--names", default="", help="逗号分隔分件名（可选）")
    ap.add_argument("--rig-stub", default=None, help="输出 rig 初始件建议 JSON 路径")
    ap.add_argument("--check", action="store_true", help="生成后用 svg_doc 回读校验")
    a = ap.parse_args(argv)
    names = [s for s in a.names.split(",") if s.strip()] if a.names else None
    res = vectorize(a.image, a.out, parts=a.parts, k=a.k, rembg=a.rembg,
                    min_area=a.min_area, simplify=a.simplify, engine=a.engine,
                    names=names, rig_stub=a.rig_stub)
    if a.check:
        res["check"] = _check_svg(a.out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
