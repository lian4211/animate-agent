"""
mcp_server.py —— animate-agent MCP 服务
暴露 8 个工具：
  build_fla       执行 anbuild 构建脚本（含 rig 烘焙/角色构建脚本），产出 .fla
  analyze_fla     审计 .fla/.xfl 结构（图层/元件/关键帧/补间/AS3）
  render_frames   用 Animate 打开 .fla，编译发布 SWF 并导出帧 PNG
  verify_swf      解析 SWF 标签，验证元件/补间/AS3 是否编译成功
  visreg_baseline 建立视觉回归基线（逐帧 PNG + SHA1 manifest）
  visreg_check    重新渲染并与基线逐帧像素比对 + 轮廓 IoU
  metrics_iou     两组渲染帧的逐帧轮廓 IoU（语义相似度）
  metrics_keypoints 关键点平均像素误差（姿态重定向/动作还原评估）
传输：stdio
"""
import json
import os
import sys
import glob

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("animate-agent")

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


@mcp.tool()
def metrics_iou(frames_a: str, frames_b: str = None) -> str:
    """轮廓 IoU 对比：frames_a / frames_b 为渲染帧目录或 PNG 路径。
    给一个目录时按帧序与自身首帧比（衡量动作幅度），给两个目录/文件时逐帧配对比较
    （渲染帧 vs 参考帧）。返回逐帧 IoU、均值/最小/最大与剪影面积。"""
    import glob
    import metrics

    def _frames(p):
        p = os.path.abspath(p)
        if os.path.isdir(p):
            return sorted(glob.glob(os.path.join(p, "*.png")))
        return [p]

    fa = _frames(frames_a)
    fb = _frames(frames_b) if frames_b else [fa[0]] * len(fa)
    if not fa or not fb:
        return json.dumps({"ok": False, "error": "no frames found"})
    if frames_b and len(fa) != len(fb):
        return json.dumps({"ok": False, "error": f"frame count mismatch: {len(fa)} vs {len(fb)}"})
    per = []
    for i, (a, b) in enumerate(zip(fa, fb), start=1):
        r = metrics.iou_png(a, b)
        per.append({"frame": i, "iou": r.get("iou"), "area_a": r.get("area_a"),
                    "area_b": r.get("area_b")})
    vals = [p["iou"] for p in per if p["iou"] is not None]
    return json.dumps({"ok": True, "frames": len(per),
                       "mean_iou": round(sum(vals) / len(vals), 6) if vals else None,
                       "min_iou": min(vals) if vals else None,
                       "max_iou": max(vals) if vals else None,
                       "per_frame": per}, ensure_ascii=False)


@mcp.tool()
def metrics_keypoints(pred_json: str, ref_json: str) -> str:
    """关键点误差：两个 JSON 文件，格式 {name: [x, y]}（或点列表），
    按共同键计算平均/中位/最大/RMSE 像素误差与逐点误差。"""
    import metrics
    pa = os.path.abspath(pred_json)
    pb = os.path.abspath(ref_json)
    for p in (pa, pb):
        if not os.path.isfile(p):
            return json.dumps({"ok": False, "error": f"not found: {p}"})
    try:
        pred = json.load(open(pa, encoding="utf-8"))
        ref = json.load(open(pb, encoding="utf-8"))
        out = metrics.keypoint_errors(pred, ref)
    except Exception as e:
        return json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"},
                          ensure_ascii=False)
    return json.dumps({"ok": True, **out}, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
