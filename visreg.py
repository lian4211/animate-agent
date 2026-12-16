# -*- coding: utf-8 -*-
"""
visreg.py —— 视觉回归（Visual Regression）
基线保存 + 逐帧像素比对：工程重建/改版后，验证画面是否只变了该变的地方。

用法：
  python visreg.py baseline <fla> [baseline_dir]   # 用当前渲染帧建立基线
  python visreg.py check    <fla> [baseline_dir]   # 重新渲染并与基线比对

原理：
  桥渲染整段帧序列 PNG -> 与基线逐帧 ImageChops.difference ->
  统计每帧"变化像素占比"（灰度差 > tol 计为变化）-> 超阈值帧列入报告
  并输出红色高亮差异图。同一工程确定性渲染下应 0 差异。
"""
import os
import sys
import glob
import json
import shutil
import hashlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge

from PIL import Image, ImageChops


def _render_frames(fla, out_dir, timeout=300):
    """桥渲染整段帧序列，返回 (桥结果, [帧 PNG 路径])"""
    out_dir = os.path.abspath(out_dir)      # Animate exportPNG 需要绝对路径
    os.makedirs(out_dir, exist_ok=True)
    png = os.path.join(out_dir, "frame.png")
    # 连续多次启动 Animate 时先清掉上一实例，避免实例冲突导致 bridge 超时
    bridge.kill_animate()
    import time
    time.sleep(1.5)
    bridge.write_task(fla, render_png=png, publish=False)
    r = bridge.run_bridge(timeout)
    frames = sorted(glob.glob(os.path.join(out_dir, "frame????.png")))
    return r, frames


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def save_baseline(fla, baseline_dir):
    """渲染当前工程并把帧序列存为基线（含每帧 SHA1 的 manifest 清单）"""
    fla = os.path.abspath(fla)
    tmp = baseline_dir + "_render_tmp"
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    r, frames = _render_frames(fla, tmp)
    if not r.get("ok") or not frames:
        return {"ok": False, "error": f"render failed: {r}", "frames": len(frames)}
    if os.path.isdir(baseline_dir):
        shutil.rmtree(baseline_dir)
    os.makedirs(baseline_dir, exist_ok=True)
    for f in frames:
        shutil.move(f, os.path.join(baseline_dir, os.path.basename(f)))
    shutil.rmtree(tmp, ignore_errors=True)
    saved = sorted(glob.glob(os.path.join(baseline_dir, "frame????.png")))
    entries = []
    for i, f in enumerate(saved, start=1):
        entries.append({"frame": i, "file": os.path.basename(f),
                        "sha1": _sha1(f), "bytes": os.path.getsize(f)})
    manifest = {"version": 1, "frame_count": len(entries), "files": entries}
    with open(os.path.join(baseline_dir, "manifest.json"), "w", encoding="utf-8") as fp:
        json.dump(manifest, fp, ensure_ascii=False, indent=2)
    meta = {"fla": fla, "fla_sha1": _sha1(fla), "frames": len(frames),
            "manifest": manifest}
    json.dump(meta, open(os.path.join(baseline_dir, "baseline.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return {"ok": True, "baseline_dir": baseline_dir, "meta": meta}


def check(fla, baseline_dir, threshold=0.0005, tol=8, diff_dir=None, max_diff_imgs=6):
    """重新渲染并与基线比对，返回报告"""
    fla = os.path.abspath(fla)
    meta_path = os.path.join(baseline_dir, "baseline.json")
    if not os.path.isfile(meta_path):
        return {"ok": False, "error": f"no baseline at {baseline_dir}"}
    meta = json.load(open(meta_path, encoding="utf-8"))

    tmp = baseline_dir + "_render_tmp"
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    r, frames = _render_frames(fla, tmp)
    if not r.get("ok") or not frames:
        return {"ok": False, "error": f"render failed: {r}", "frames": len(frames)}

    base_frames = sorted(glob.glob(os.path.join(baseline_dir, "frame????.png")))
    manifest = meta.get("manifest") or {}
    man_files = manifest.get("files") or []
    report = {"ok": True, "fla": fla, "fla_sha1": _sha1(fla),
              "baseline_fla_sha1": meta.get("fla_sha1"),
              "fla_changed": _sha1(fla) != meta.get("fla_sha1"),
              "baseline_frames": len(base_frames),
              "rendered_frames": len(frames),
              "threshold": threshold, "tol": tol,
              "manifest_checked": bool(man_files),
              "bit_exact_frames": 0,
              "manifest_mismatches": [],
              "baseline_mismatches": [],
              "changed_frames": [], "max_ratio_frame": None, "verdict": None,
              "iou_min": None, "iou_mean": None, "iou_worst_frame": None,
              "diff_dir": None}
    # 基线自检：manifest 中每帧文件存在且 SHA1 一致（防止基线被意外改动）
    for e in man_files:
        p = os.path.join(baseline_dir, e["file"])
        if not os.path.isfile(p) or _sha1(p) != e.get("sha1"):
            report["baseline_mismatches"].append(e.get("frame"))
    if len(base_frames) != len(frames):
        report["verdict"] = "STRUCTURE_CHANGED"
        report["note"] = f"帧数不一致：基线 {len(base_frames)} vs 渲染 {len(frames)}"
        shutil.rmtree(tmp, ignore_errors=True)
        return report

    worst = []
    ious = []
    for i, (b, c) in enumerate(zip(base_frames, frames), start=1):
        # manifest 逐帧 SHA1 校验：位级完全一致则直接跳过像素 diff
        man_sha = man_files[i - 1].get("sha1") if i - 1 < len(man_files) else None
        if man_sha is not None and _sha1(c) == man_sha:
            report["bit_exact_frames"] += 1
            continue
        if man_sha is not None:
            report["manifest_mismatches"].append(i)
        a_img = Image.open(b).convert("RGB")
        c_img = Image.open(c).convert("RGB")
        d = ImageChops.difference(a_img, c_img).convert("L")
        lo, hi = d.getextrema()
        if hi <= tol:
            continue
        hist = d.histogram()
        changed = sum(hist[tol + 1:])
        ratio = changed / (a_img.width * a_img.height)
        entry = {"frame": i, "ratio": round(ratio, 6), "max_delta": hi}
        # 语义指标：剪影 IoU（alpha 轮廓重合度），像素有差时形状是否仍一致
        try:
            import metrics
            m = metrics.iou_png(b, c)
            if m.get("ok"):
                entry["iou"] = m["iou"]
                ious.append((i, m["iou"]))
        except Exception:
            pass
        worst.append(entry)
        if ratio > threshold and diff_dir:
            os.makedirs(diff_dir, exist_ok=True)
            mask = d.point(lambda v: 255 if v > tol else 0)
            red = Image.new("RGB", a_img.size, (255, 0, 0))
            Image.composite(red, a_img, mask).save(
                os.path.join(diff_dir, f"diff_{i:04d}.png"))
    worst.sort(key=lambda x: -x["ratio"])
    report["changed_frames"] = worst
    if ious:
        report["iou_min"] = round(min(v for _, v in ious), 6)
        report["iou_mean"] = round(sum(v for _, v in ious) / len(ious), 6)
        report["iou_worst_frame"] = min(ious, key=lambda t: t[1])[0]
    if worst:
        report["max_ratio_frame"] = worst[0]
        report["verdict"] = "FAIL"
    else:
        report["verdict"] = "PASS"
    if diff_dir and os.path.isdir(diff_dir):
        report["diff_dir"] = diff_dir
    shutil.rmtree(tmp, ignore_errors=True)
    return report


def default_baseline_dir(fla):
    """基线目录默认定位：优先 fla 同级 visreg_baseline，其次上级目录（兼容 fla 在项目根或 build/ 内）"""
    fla_dir = os.path.dirname(os.path.abspath(fla))
    cands = [os.path.join(fla_dir, "visreg_baseline"),
             os.path.join(fla_dir, "..", "visreg_baseline")]
    for c in cands:
        if os.path.isdir(os.path.abspath(c)) or c == cands[0]:
            return os.path.abspath(c)
    return os.path.abspath(cands[0])


if __name__ == "__main__":
    cmd = sys.argv[1]
    fla = sys.argv[2]
    bdir = sys.argv[3] if len(sys.argv) > 3 else default_baseline_dir(fla)
    if cmd == "baseline":
        out = save_baseline(fla, bdir)
    elif cmd == "check":
        ddir = os.path.join(os.path.dirname(os.path.abspath(bdir)), "visreg_report")
        out = check(fla, bdir, diff_dir=ddir)
    else:
        out = {"ok": False, "error": f"unknown cmd {cmd}"}
    print(json.dumps(out, ensure_ascii=False))
