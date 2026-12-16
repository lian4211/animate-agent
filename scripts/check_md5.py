"""scripts/check_md5.py —— 基线源码 MD5 核对

用法：
    python scripts/check_md5.py                 # 核对 docs/baseline.md5
    python scripts/check_md5.py --write         # 重新生成 docs/baseline.md5
    python scripts/check_md5.py --root <dir>    # 指定项目根（默认本脚本上一级）

清单范围：项目根下的源码/配置/文档文件（递归），排除 .git / probe / backup /
__pycache__ / docs/baseline.md5 本身。退出码 0 = 全部一致，1 = 有差异/缺失/新增。
"""
import hashlib
import os
import sys

EXCLUDE_DIRS = {".git", "probe", "backup", "__pycache__", ".pytest_cache", "node_modules"}
EXCLUDE_FILES = {"docs/baseline.md5"}
EXTS = {".py", ".jsfl", ".xml", ".md", ".txt", ".json", ".svg", ".html"}


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def collect(root):
    out = {}
    for r, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for n in sorted(files):
            full = os.path.join(r, n)
            rel = os.path.relpath(full, root).replace("\\", "/")
            if rel in EXCLUDE_FILES:
                continue
            if os.path.splitext(n)[1].lower() not in EXTS:
                continue
            out[rel] = md5(full)
    return out


def main():
    args = sys.argv[1:]
    root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    if "--root" in args:
        root = os.path.abspath(args[args.index("--root") + 1])
    manifest = os.path.join(root, "docs", "baseline.md5")
    cur = collect(root)

    if "--write" in args:
        os.makedirs(os.path.dirname(manifest), exist_ok=True)
        with open(manifest, "w", encoding="utf-8") as f:
            for rel in sorted(cur):
                f.write(f"{cur[rel]}  {rel}\n")
        print(f"wrote {manifest} ({len(cur)} files)")
        return 0

    if not os.path.exists(manifest):
        print(f"manifest not found: {manifest} (run with --write first)")
        return 1
    base = {}
    for line in open(manifest, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line:
            continue
        digest, rel = line.split("  ", 1)
        base[rel] = digest

    changed = sorted(k for k in base if k in cur and base[k] != cur[k])
    missing = sorted(k for k in base if k not in cur)
    added = sorted(k for k in cur if k not in base)

    for k in changed:
        print(f"CHANGED  {k}")
    for k in missing:
        print(f"MISSING  {k}")
    for k in added:
        print(f"ADDED    {k}")
    if changed or missing or added:
        print(f"FAIL: {len(changed)} changed, {len(missing)} missing, {len(added)} added")
        return 1
    print(f"OK: {len(base)} files match baseline")
    return 0


if __name__ == "__main__":
    sys.exit(main())
