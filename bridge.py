"""
bridge.py —— 编译/渲染桥（Python 侧驱动）
写 task.json -> 调 Animate 跑 run.jsfl -> 读 result.json

部署说明：
- Animate 可执行文件路径通过环境变量 ANIMATE_EXE 指定（默认指向 Animate 2020 常见安装位置）
- run.jsfl 中的 ROOT 行由 write_task 自动改写为 bridge 目录实际位置，克隆到任意路径均可运行
"""
import json, os, re, subprocess, time, sys

BRIDGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bridge")
ANIMATE = os.environ.get(
    "ANIMATE_EXE", r"C:\Program Files\Adobe\Adobe Animate 2020\Animate.exe")


def write_task(fla, render_png=None, publish=True, swf=None):
    task = {"fla": fla, "publish": publish}
    if render_png:
        task["render_png"] = render_png
    if swf:
        task["swf"] = swf
    with open(os.path.join(BRIDGE, "task.json"), "w", encoding="utf-8") as f:
        json.dump(task, f, ensure_ascii=False)
    _sync_runjsfl_root()


def _sync_runjsfl_root():
    """把 bridge/*.jsfl 顶部 ROOT 行改写为本机 bridge 目录（URI 形式），免手工部署。"""
    uri = "file:///" + BRIDGE.replace("\\", "/")
    if not uri.startswith("file:///"):
        uri = "file://" + uri
    import glob as _glob
    for p in _glob.glob(os.path.join(BRIDGE, "*.jsfl")):
        try:
            src = open(p, "r", encoding="utf-8").read()
            patched = re.sub(r'var ROOT = "[^"]*";',
                             'var ROOT = "%s";' % uri, src, count=1)
            if patched != src:
                open(p, "w", encoding="utf-8").write(patched)
        except OSError:
            pass


def kill_animate():
    subprocess.run(["taskkill", "/F", "/IM", "Animate.exe"],
                   capture_output=True)


def run_bridge(timeout=45):
    for f in ("result.json", "bridge.log"):
        p = os.path.join(BRIDGE, f)
        if os.path.exists(p):
            os.remove(p)
    subprocess.Popen([ANIMATE, "-AlwaysRunJSFL",
                      os.path.join(BRIDGE, "run.jsfl")],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    rp = os.path.join(BRIDGE, "result.json")
    while time.time() - t0 < timeout:
        if os.path.exists(rp):
            try:
                return json.load(open(rp, encoding="utf-8"))
            except Exception:
                time.sleep(0.5)
        time.sleep(1)
    return {"ok": False, "error": "timeout"}


if __name__ == "__main__":
    kill_animate()
    time.sleep(2)
    fla = sys.argv[1] if len(sys.argv) > 1 else "probe/min.fla"
    png = sys.argv[2] if len(sys.argv) > 2 else os.path.join(BRIDGE, "render.png")
    write_task(fla, render_png=png)
    r = run_bridge()
    print(json.dumps(r, ensure_ascii=False, indent=2))
