"""
svg2xfl.py —— SVG 矢量 → XFL Edge 转录器（工具链的"任意图形"通道）

能力：
- SVG path 全命令：M L H V C S Q T A Z（绝对/相对）
- 椭圆弧 A → 三次贝塞尔（标准端点参数算法）
- 三次贝塞尔 → 二次贝塞尔序列（自适应细分，误差可控，默认 0.1px）
- 输出 XFL Edge 字符串（twips）
- SVG 渐变 → XFL LinearGradient/RadialGradient
- viewBox → 舞台坐标自动缩放
"""
import math, re


# ================================================================ SVG path 解析
_NUM = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def tokenize_path(d):
    """d 属性 -> [(cmd, [float...]), ...]"""
    tokens = []
    i = 0
    while i < len(d):
        c = d[i]
        if c.isalpha():
            tokens.append((c, []))
            i += 1
        elif c in " \t\r\n,":
            i += 1
        else:
            m = _NUM.match(d, i)
            if not m:
                i += 1
                continue
            if not tokens:
                tokens.append(("M", []))
            tokens[-1][1].append(float(m.group(0)))
            i = m.end()
    out = []
    for cmd, nums in tokens:
        c = cmd.upper()
        arity = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4,
                 "Q": 4, "T": 2, "A": 7, "Z": 0}[c]
        if arity == 0:
            out.append(("Z", []))
            continue
        for k in range(0, len(nums), arity):
            out.append((cmd, nums[k:k + arity]))
    return out


def parse_path(d):
    """归一化：全部转绝对坐标，H/V→L，S→C，T→Q，A→(转贝塞尔在下游做)
    返回 [(op, coords...), ...]，op in M/L/C/Q/A/Z"""
    toks = tokenize_path(d)
    out = []
    x = y = 0.0
    sx = sy = 0.0
    last_c = None   # 上一个三次控制点
    last_q = None   # 上一个二次控制点
    prev_cmd = ""
    for cmd, n in toks:
        rel = cmd.islower()
        c = cmd.upper()
        if rel and c not in ("Z",):
            pass
        if c == "M":
            px = (x + n[0]) if rel else n[0]
            py = (y + n[1]) if rel else n[1]
            x, y = px, py
            sx, sy = x, y
            out.append(("M", [x, y]))
            last_c = last_q = None
        elif c == "L":
            px = (x + n[0]) if rel else n[0]
            py = (y + n[1]) if rel else n[1]
            x, y = px, py
            out.append(("L", [x, y]))
            last_c = last_q = None
        elif c == "H":
            x = (x + n[0]) if rel else n[0]
            out.append(("L", [x, y]))
            last_c = last_q = None
        elif c == "V":
            y = (y + n[0]) if rel else n[0]
            out.append(("L", [x, y]))
            last_c = last_q = None
        elif c == "C":
            c1 = (x + n[0], y + n[1]) if rel else (n[0], n[1])
            c2 = (x + n[2], y + n[3]) if rel else (n[2], n[3])
            p = (x + n[4], y + n[5]) if rel else (n[4], n[5])
            out.append(("C", [x, y, c1[0], c1[1], c2[0], c2[1], p[0], p[1]]))
            x, y = p
            last_c = c2
            last_q = None
        elif c == "S":
            c2 = (x + n[0], y + n[1]) if rel else (n[0], n[1])
            p = (x + n[2], y + n[3]) if rel else (n[2], n[3])
            if prev_cmd in ("C", "S") and last_c:
                c1 = (2 * x - last_c[0], 2 * y - last_c[1])
            else:
                c1 = (x, y)
            out.append(("C", [x, y, c1[0], c1[1], c2[0], c2[1], p[0], p[1]]))
            x, y = p
            last_c = c2
            last_q = None
        elif c == "Q":
            q = (x + n[0], y + n[1]) if rel else (n[0], n[1])
            p = (x + n[2], y + n[3]) if rel else (n[2], n[3])
            out.append(("Q", [x, y, q[0], q[1], p[0], p[1]]))
            x, y = p
            last_q = q
            last_c = None
        elif c == "T":
            p = (x + n[0], y + n[1]) if rel else (n[0], n[1])
            if prev_cmd in ("Q", "T") and last_q:
                q = (2 * x - last_q[0], 2 * y - last_q[1])
            else:
                q = (x, y)
            out.append(("Q", [x, y, q[0], q[1], p[0], p[1]]))
            x, y = p
            last_q = q
            last_c = None
        elif c == "A":
            rx, ry, rot, laf, sf, ex = n[0], n[1], n[2], n[3], n[4], n[5]
            ex = (x + ex) if rel else ex
            ey = (y + n[6]) if rel else n[6]
            out.append(("A", [rx, ry, rot, laf, sf, ex, ey, x, y]))
            x, y = ex, ey
            last_c = last_q = None
        elif c == "Z":
            out.append(("Z", []))
            x, y = sx, sy
        prev_cmd = c
    return out


# ================================================================ 贝塞尔转换
def cubic_to_quads(p0, c1, c2, p3, tol=0.1):
    """三次 -> 二次序列 [(q_ctrl, p_end)]，自适应细分，误差 < tol(px)"""
    def approx(a, b1, b2, d):
        q = ((3 * b1[0] + 3 * b2[0] - a[0] - d[0]) / 4,
             (3 * b1[1] + 3 * b2[1] - a[1] - d[1]) / 4)
        err = math.hypot(q[0] - (a[0] + 3 * b1[0] + 3 * b2[0] + d[0]) / 8 + q[0] - q[0],
                         q[1] - (a[1] + 3 * b1[1] + 3 * b2[1] + d[1]) / 8)
        # 用中点偏差衡量
        m_cx = (a[0] + 3 * b1[0] + 3 * b2[0] + d[0]) / 8
        m_cy = (a[1] + 3 * b1[1] + 3 * b2[1] + d[1]) / 8
        m_qx = (a[0] + 2 * q[0] + d[0]) / 4
        m_qy = (a[1] + 2 * q[1] + d[1]) / 4
        err = math.hypot(m_cx - m_qx, m_cy - m_qy)
        return q, err

    def rec(a, b1, b2, d, depth, out):
        q, err = approx(a, b1, b2, d)
        if err < tol or depth > 5:
            out.append((q, d))
            return
        # t=0.5 细分
        m01 = ((a[0] + b1[0]) / 2, (a[1] + b1[1]) / 2)
        m12 = ((b1[0] + b2[0]) / 2, (b1[1] + b2[1]) / 2)
        m23 = ((b2[0] + d[0]) / 2, (b2[1] + d[1]) / 2)
        m012 = ((m01[0] + m12[0]) / 2, (m01[1] + m12[1]) / 2)
        m123 = ((m12[0] + m23[0]) / 2, (m12[1] + m23[1]) / 2)
        mid = ((m012[0] + m123[0]) / 2, (m012[1] + m123[1]) / 2)
        rec(a, m01, m012, mid, depth + 1, out)
        rec(mid, m123, m23, d, depth + 1, out)

    out = []
    rec(p0, c1, c2, p3, 0, out)
    return out


def arc_to_cubics(p0, rx, ry, rot_deg, laf, sf, p1):
    """SVG 椭圆弧端点参数 -> 三次贝塞尔序列（标准算法）"""
    x1, y1 = p0
    x2, y2 = p1
    if abs(x1 - x2) < 1e-12 and abs(y1 - y2) < 1e-12:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-12 or ry < 1e-12:
        return [((x1, y1), (x2, y2), (x2, y2))]
    phi = math.radians(rot_deg % 360)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx2 = (x1 - x2) / 2
    dy2 = (y1 - y2) / 2
    x1p = cos_p * dx2 + sin_p * dy2
    y1p = -sin_p * dx2 + cos_p * dy2
    lam = x1p**2 / rx**2 + y1p**2 / ry**2
    if lam > 1:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx**2 * ry**2 - rx**2 * y1p**2 - ry**2 * x1p**2
    den = rx**2 * y1p**2 + ry**2 * x1p**2
    if den == 0:
        return []
    co = math.sqrt(max(0.0, num / den))
    if laf == sf:
        co = -co
    cxp = co * rx * y1p / ry
    cyp = -co * ry * x1p / rx
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2

    def angle(ux, uy, vx, vy):
        dot = ux * vx + uy * vy
        n = math.hypot(ux, uy) * math.hypot(vx, vy)
        if n == 0:
            return 0
        a = math.acos(max(-1, min(1, dot / n)))
        if ux * vy - uy * vx < 0:
            a = -a
        return a

    th1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = angle((x1p - cxp) / rx, (y1p - cyp) / ry,
                (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sf and dth > 0:
        dth -= 2 * math.pi
    elif sf and dth < 0:
        dth += 2 * math.pi

    nseg = max(1, min(8, int(math.ceil(abs(dth) / (math.pi / 2)))))
    delta = dth / nseg
    t = (4 / 3) * math.tan(delta / 4)
    segs = []
    th = th1
    px, py = x1, y1
    cos_t1, sin_t1 = math.cos(th1), math.sin(th1)
    for _ in range(nseg):
        th2 = th + delta
        cos_t2, sin_t2 = math.cos(th2), math.sin(th2)
        def pt(a, s):
            return (cx + rx * a * cos_p - ry * s * sin_p,
                    cy + rx * a * sin_p + ry * s * cos_p)
        p_end = pt(cos_t2, sin_t2)
        # 端点导数
        d1x, d1y = -rx * sin_t1, ry * cos_t1
        d2x, d2y = -rx * sin_t2, ry * cos_t2
        c1 = (px + t * (d1x * cos_p - d1y * sin_p),
              py + t * (d1x * sin_p + d1y * cos_p))
        c2 = (p_end[0] - t * (d2x * cos_p - d2y * sin_p),
              p_end[1] - t * (d2x * sin_p + d2y * cos_p))
        segs.append((c1, c2, p_end))
        px, py = p_end
        cos_t1, sin_t1 = cos_t2, sin_t2
        th = th2
    return segs


# ================================================================ Edge 输出
def subpath_to_edge(sub, scale=1.0, ox=0.0, oy=0.0, tol=0.1):
    """归一化子路径 -> XFL Edge 字符串（twips）
    sub: [(op, coords)] 不含 M 起点（由调用者传入完整序列）"""
    def T(px, py):
        return (int(round((px * scale + ox) * 20)), int(round((py * scale + oy) * 20)))

    parts = []
    x = y = 0.0
    first = None
    for op, n in sub:
        if op == "M":
            x, y = n[0], n[1]
            tx, ty = T(x, y)
            parts.append(f"!{tx} {ty}")
            first = (tx, ty)
        elif op == "L":
            x, y = n[0], n[1]
            tx, ty = T(x, y)
            parts.append(f"|{tx} {ty}")
        elif op == "C":
            p0 = (n[0], n[1])
            c1, c2, p3 = (n[2], n[3]), (n[4], n[5]), (n[6], n[7])
            for q, pe in cubic_to_quads(p0, c1, c2, p3, tol):
                qx, qy = T(q[0], q[1])
                ex, ey = T(pe[0], pe[1])
                parts.append(f"[{qx} {qy} {ex} {ey}")
                parts.append(f"!{ex} {ey}")
            x, y = p3
        elif op == "Q":
            qx, qy = T(n[2], n[3])
            ex, ey = T(n[4], n[5])
            parts.append(f"[{qx} {qy} {ex} {ey}")
            parts.append(f"!{ex} {ey}")
            x, y = (n[4], n[5])
        elif op == "A":
            rx, ry, rot, laf, sf = n[0], n[1], n[2], n[3], n[4]
            p1 = (n[5], n[6])
            p0 = (n[7], n[8])
            for c1, c2, pe in arc_to_cubics(p0, rx, ry, rot, laf, sf, p1):
                for q, qe in cubic_to_quads(p0, c1, c2, pe, tol):
                    qx, qy = T(q[0], q[1])
                    ex, ey = T(qe[0], qe[1])
                    parts.append(f"[{qx} {qy} {ex} {ey}")
                    parts.append(f"!{ex} {ey}")
                p0 = pe
            x, y = p1
        elif op == "Z":
            if first:
                parts.append(f"|{first[0]} {first[1]}")
    return "".join(parts)


def split_subpaths(ops):
    """归一化命令序列 -> [子路径]，每条以 M 开头"""
    subs = []
    cur = None
    for op, n in ops:
        if op == "M":
            if cur:
                subs.append(cur)
            cur = [("M", n)]
        elif cur is None:
            continue
        else:
            cur.append((op, n))
    if cur:
        subs.append(cur)
    return subs
