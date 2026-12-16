# -*- coding: utf-8 -*-
"""svgshot.py —— SVG 快速预览 / 多状态拼图 / 参考图并排对比（无头浏览器截图，零 Python 依赖）

用法（命令行）：
    python svgshot.py shot  in.svg  out.png  [--scale 2]
    python svgshot.py compare  reference.png  render.png  out.png  [--labels 参考,绘制]

作为库使用：
    from svgshot import shot, shot_svg, sheet_html, compare
    shot("a.svg", "a.png", scale=2)
    shot_svg(svg_text, "a.png", w=360, h=470, scale=2)
    compare("ref.png", "a.png", "cmp.png", labels=("参考图", "当前绘制"))
    sheet_html([("idle", svg1), ("happy", svg2)], "sheet.png", cols=3, cell=(360, 470))

浏览器查找顺序：环境变量 SVG_BROWSER -> Chrome -> Edge -> Chromium（Windows / macOS / Linux）。
截图通过 --headless=new --screenshot 完成，适合“画一笔看一眼”的快速迭代。
"""
import base64
import html
import os
import shutil
import subprocess
import sys
import tempfile

_CANDIDATES = [
    r"C:/Program Files/Google/Chrome/Application/chrome.exe",
    r"C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
    r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    r"C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
]


def find_browser():
    env = os.environ.get("SVG_BROWSER")
    if env and os.path.exists(env):
        return env
    for c in _CANDIDATES:
        if os.path.exists(c):
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge", "chrome"):
        p = shutil.which(name)
        if p:
            return p
    raise RuntimeError("未找到 Chrome/Edge，可通过环境变量 SVG_BROWSER 指定浏览器可执行文件路径")


def _file_url(path):
    return "file:///" + os.path.abspath(path).replace("\\", "/").replace(" ", "%20")


def _capture(target, png_path, width, height):
    """target 为 html/svg 文件路径；截图为精确 width x height 像素。"""
    browser = find_browser()
    png_path = os.path.abspath(png_path)
    os.makedirs(os.path.dirname(png_path), exist_ok=True)
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           "--force-device-scale-factor=1", "--default-background-color=00000000",
           "--screenshot=" + png_path, "--window-size=%d,%d" % (int(width), int(height)),
           _file_url(target)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=120)
    return png_path


def shot(svg_path, png_path, scale=2, w=None, h=None):
    """对 SVG 文件截图。w/h 缺省时读取 svg 根节点的 width/height（缺省 360x470）。"""
    txt = open(svg_path, encoding="utf-8").read()
    if w is None or h is None:
        w, h = _svg_size(txt)
    return shot_svg(txt, png_path, w, h, scale)


def _svg_size(txt):
    import re
    m = re.search(r'viewBox="\s*0\s+0\s+([\d.]+)\s+([\d.]+)"', txt)
    if m:
        return float(m.group(1)), float(m.group(2))
    return 360.0, 470.0


def shot_svg(svg_text, png_path, w=None, h=None, scale=1, bg=None):
    """直接对 SVG 文本截图（自动放大 scale 倍）。"""
    if w is None or h is None:
        w, h = _svg_size(svg_text)
    svg_text = svg_text.replace('width="%s" height="%s"' % (("%.2f" % w).rstrip("0").rstrip("."),
                                                             ("%.2f" % h).rstrip("0").rstrip(".")),
                                'width="%s" height="%s"' % (w * scale, h * scale), 1)
    tmpdir = tempfile.mkdtemp(prefix="svgshot_")
    try:
        p = os.path.join(tmpdir, "in.svg")
        page = p + ".html"
        style = "html,body{margin:0;padding:0;background:%s;}svg{display:block;}" % (bg or "transparent")
        with open(p, "w", encoding="utf-8") as f:
            f.write(svg_text)
        with open(page, "w", encoding="utf-8") as f:
            f.write("<!doctype html><meta charset='utf-8'><style>%s</style>%s" % (style, svg_text))
        return _capture(page, png_path, w * scale, h * scale)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _b64(path):
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "png"
    mime = "jpeg" if ext in ("jpg", "jpeg") else ext
    with open(path, "rb") as f:
        return "data:image/%s;base64,%s" % (mime, base64.b64encode(f.read()).decode("ascii"))


def compare(ref_png, render_png, out_png, labels=("参考图", "当前绘制"), pad=24, gap=16,
            caption_h=44, bg="#F2F6FB", max_h=760, max_w=1100):
    """参考图与渲染图并排对比（等高缩放，带标题）。依赖浏览器截图，无需 Pillow。"""
    w1, h1 = _img_size(ref_png)
    w2, h2 = _img_size(render_png)
    # 统一缩放系数：既不超过 max_h，也不让整图宽度超过 max_w（无头浏览器窗口会被屏幕限制裁切）
    s = min(max_h / float(max(h1, h2)), (max_w - pad * 2 - gap) / float(w1 + w2))
    dw1, dh1, dw2, dh2 = int(round(w1 * s)), int(round(h1 * s)), int(round(w2 * s)), int(round(h2 * s))
    items = []
    for lab, p, dw, dh in ((labels[0], ref_png, dw1, dh1), (labels[1], render_png, dw2, dh2)):
        items.append("<div class='cell'><div class='cap'>%s</div><img style='width:%dpx;height:%dpx' src='%s'/></div>"
                     % (html.escape(lab), dw, dh, _b64(p)))
    page = """<!doctype html><meta charset='utf-8'><style>
html,body{margin:0;padding:%dpx;background:%s;font-family:"Microsoft YaHei",sans-serif;}
.row{display:flex;gap:%dpx;align-items:flex-end;}
.cell{display:flex;flex-direction:column;align-items:center;}
.cap{font-size:16px;color:#223;margin-bottom:8px;height:%dpx;line-height:%dpx;}
.cell img{display:block;border-radius:8px;box-shadow:0 2px 10px rgba(0,0,0,.12);background:#fff;}
</style><div class='row'>%s</div>""" % (pad, bg, gap, caption_h, caption_h, "".join(items))
    tmpdir = tempfile.mkdtemp(prefix="svgshot_")
    try:
        p = os.path.join(tmpdir, "cmp.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(page)
        width = int(pad * 2 + gap + dw1 + dw2)
        height = int(pad * 2 + caption_h + 8 + max(dh1, dh2))
        return _capture(p, out_png, width, height)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _img_size(path):
    """读取 PNG/JPEG 像素尺寸（纯 Python，不依赖 Pillow）。"""
    with open(path, "rb") as f:
        head = f.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            import struct
            w, h = struct.unpack(">II", head[16:24])
            return w, h
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                b = f.read(1)
                if not b:
                    break
                if b != b"\xff":
                    continue
                marker = f.read(1)
                while marker == b"\xff":
                    marker = f.read(1)
                if marker in (b"\xc0", b"\xc1", b"\xc2"):
                    f.read(3)
                    import struct
                    h, w = struct.unpack(">HH", f.read(4))
                    return w, h
                ln = f.read(2)
                if len(ln) < 2:
                    break
                import struct
                f.seek(struct.unpack(">H", ln)[0] - 2, 1)
    raise ValueError("unsupported image: %s" % path)


def _estimate_compare_size(ref_png, render_png, pad, gap, caption_h, max_h):
    w1, h1 = _img_size(ref_png)
    w2, h2 = _img_size(render_png)
    s1, s2 = min(1.0, max_h / float(h1)), min(1.0, max_h / float(h2))
    total_w = int(pad * 2 + gap + w1 * s1 + w2 * s2)
    total_h = int(pad * 2 + caption_h + 8 + max(h1 * s1, h2 * s2))
    return total_w, total_h


def sheet_html(cells, out_png, cols=3, cell=(360, 470), scale=1, bg="#E8F4FF", label=True):
    """多状态拼图：cells = [(标题, svg_text_or_path), ...]"""
    cw, ch = cell
    rows = (len(cells) + cols - 1) // cols
    parts = []
    for i, (name, svg) in enumerate(cells):
        if os.path.exists(str(svg)):
            svg = open(svg, encoding="utf-8").read()
        # 去掉外层 svg 标签，保留内部内容，通过 viewBox 平移摆放
        inner = svg
        vb = _svg_size(svg)
        if "<svg" in svg:
            inner = svg[svg.index(">", svg.index("<svg")) + 1: svg.rindex("</svg>")]
        x, y = (i % cols) * cw, (i // cols) * ch
        lab = ('<text x="%d" y="%d" font-size="18" fill="#334">%s</text>' % (x + 8, y + 24, html.escape(name))) if label else ""
        parts.append('<g transform="translate(%d,%d)">%s</g>%s' % (x, y, inner, lab))
    page = ("<!doctype html><meta charset='utf-8'><style>html,body{margin:0;background:%s;}"
            "svg{display:block;}</style>"
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 %d %d' width='%d' height='%d'>"
            "<rect width='%d' height='%d' fill='%s'/>%s</svg>"
            % (bg, cols * cw, rows * ch, cols * cw * scale, rows * ch * scale,
               cols * cw, rows * ch, bg, "".join(parts)))
    tmpdir = tempfile.mkdtemp(prefix="svgshot_")
    try:
        p = os.path.join(tmpdir, "sheet.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(page)
        return _capture(p, out_png, cols * cw * scale, rows * ch * scale)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "shot":
        src, dst = sys.argv[2], sys.argv[3]
        scale = 2
        if "--scale" in sys.argv:
            scale = float(sys.argv[sys.argv.index("--scale") + 1])
        shot(src, dst, scale=scale)
        print("wrote", dst)
    elif cmd == "compare":
        ref, ren, dst = sys.argv[2], sys.argv[3], sys.argv[4]
        labels = ("参考图", "当前绘制")
        if "--labels" in sys.argv:
            labels = tuple(sys.argv[sys.argv.index("--labels") + 1].split(","))
        compare(ref, ren, dst, labels=labels)
        print("wrote", dst)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
