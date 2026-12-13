"""
mcp_server.py —— an-agent-toolkit MCP 服务
暴露 4 个工具：
  build_fla     执行 anbuild 构建脚本，产出 .fla
  analyze_fla   审计 .fla/.xfl 结构（图层/元件/关键帧/补间/AS3）
  render_frames 用 Animate 打开 .fla，编译发布 SWF 并导出帧 PNG
  verify_swf    解析 SWF 标签，验证元件/补间/AS3 是否编译成功
传输：stdio
"""
import json
import os
import sys
import glob

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("an-toolkit")

PY = sys.executable


@mcp.tool()
def build_fla(script_path: str) -> str:
    """执行一个使用 anbuild.Doc 的 Python 构建脚本，产出 .fla 工程。
    脚本需自行调用 doc.save(路径) 并 print 输出 .fla 路径。
    返回：脚本 stdout（含产物路径与桥验证结果）。"""
    script_path = os.path.abspath(script_path)
    if not os.path.isfile(script_path):
        return json.dumps({"ok": False, "error": f"script not found: {script_path}"})
    import subprocess
    r = subprocess.run([PY, script_path], capture_output=True, text=True,
                       cwd=os.path.dirname(script_path), timeout=600,
                       encoding="utf-8", errors="replace")
    return json.dumps({
        "ok": r.returncode == 0,
        "stdout": r.stdout[-4000:],
        "stderr": r.stderr[-4000:],
    }, ensure_ascii=False)


@mcp.tool()
def analyze_fla(fla_path: str) -> str:
    """审计 .fla / .xfl 目录：文档设置、图层树（类型/父层）、元件列表、
    每层关键帧与补间统计、AS3 脚本行数。"""
    import xfl_analyze
    import io
    from contextlib import redirect_stdout
    fla_path = os.path.abspath(fla_path)
    if not os.path.exists(fla_path):
        return json.dumps({"ok": False, "error": f"not found: {fla_path}"})
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            xfl_analyze.analyze(fla_path, verbose=True)
    except Exception as e:
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
    return json.dumps({"ok": True, "report": buf.getvalue()}, ensure_ascii=False)


@mcp.tool()
def render_frames(fla_path: str, publish: bool = False, timeout: int = 180) -> str:
    """用 Animate 打开 .fla 并导出全部帧 PNG（默认只渲染不发布，避免触发编译面板；
    需要重新编译 SWF 时传 publish=true）。返回桥结果与导出的 PNG 路径列表。"""
    import bridge
    fla_path = os.path.abspath(fla_path)
    if not os.path.isfile(fla_path):
        return json.dumps({"ok": False, "error": f"not found: {fla_path}"})
    stage = fla_path[:-4] if fla_path.lower().endswith(".fla") else fla_path
    png = os.path.join(os.path.dirname(stage), "render_out.png")
    bridge.write_task(fla_path, render_png=png, publish=publish)
    r = bridge.run_bridge(timeout)
    frames = sorted(glob.glob(png.replace(".png", "????.png")))
    return json.dumps({"bridge": r, "frames": frames[:5],
                       "frame_count": len(frames)}, ensure_ascii=False)


@mcp.tool()
def verify_swf(swf_path: str) -> str:
    """解析 SWF：舞台/fps/帧数/标签统计（DefineSprite=元件、
    PlaceObject2=补间插值、DoABC=AS3、DefineTextEdit=文本）。"""
    import swfparse
    swf_path = os.path.abspath(swf_path)
    if not os.path.isfile(swf_path):
        return json.dumps({"ok": False, "error": f"not found: {swf_path}"})
    info = swfparse.parse(swf_path)
    return json.dumps({"ok": True, "swf": info}, ensure_ascii=False, default=str)


@mcp.tool()
def visreg_baseline(fla_path: str) -> str:
    """建立视觉回归基线：用 Animate 渲染整段帧序列并存为基线（存放于
    <fla 所在目录>/../visreg_baseline）。工程改版前先建基线，改版后跑 visreg_check。"""
    import visreg
    fla_path = os.path.abspath(fla_path)
    if not os.path.isfile(fla_path):
        return json.dumps({"ok": False, "error": f"not found: {fla_path}"})
    bdir = visreg.default_baseline_dir(fla_path)
    out = visreg.save_baseline(fla_path, bdir)
    return json.dumps(out, ensure_ascii=False)


@mcp.tool()
def visreg_check(fla_path: str, baseline_dir: str = None,
                 threshold: float = 0.0005) -> str:
    """视觉回归检查：重新渲染并与基线逐帧像素比对（tol=8 灰度差），
    返回 PASS/FAIL、每帧变化占比清单与红色高亮差异图（visreg_report/）。
    verdict=PASS 表示画面与基线零差异；FAIL 时 changed_frames 列出受影响帧。"""
    import visreg
    fla_path = os.path.abspath(fla_path)
    if not os.path.isfile(fla_path):
        return json.dumps({"ok": False, "error": f"not found: {fla_path}"})
    bdir = (os.path.abspath(baseline_dir) if baseline_dir
            else visreg.default_baseline_dir(fla_path))
    ddir = os.path.join(os.path.dirname(bdir), "visreg_report")
    out = visreg.check(fla_path, bdir, threshold=threshold, diff_dir=ddir)
    return json.dumps(out, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
