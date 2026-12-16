"""
geom.py —— 2×3 仿射矩阵与缓动工具（零第三方依赖）

矩阵约定（XFL / Flash 标准，与 spike S1 一致）：
    [a b c d tx ty]
    x' = a·x + c·y + tx
    y' = b·x + d·y + ty
屏幕坐标系 y 向下，正角度为顺时针。

所有运算返回新的 Mat（不可变，内部是 6 元 tuple）。
"""
import math

__all__ = ["Mat", "ease", "fit_acceleration", "EASINGS"]


class Mat:
    """不可变 2×3 仿射矩阵。字段：a b c d tx ty"""

    __slots__ = ("a", "b", "c", "d", "tx", "ty")

    def __init__(self, a=1.0, b=0.0, c=0.0, d=1.0, tx=0.0, ty=0.0):
        object.__setattr__(self, "a", float(a))
        object.__setattr__(self, "b", float(b))
        object.__setattr__(self, "c", float(c))
        object.__setattr__(self, "d", float(d))
        object.__setattr__(self, "tx", float(tx))
        object.__setattr__(self, "ty", float(ty))

    # ------------------------------------------------------------ 构造
    @staticmethod
    def identity():
        return Mat()

    @staticmethod
    def translate(tx, ty=0.0):
        return Mat(1, 0, 0, 1, tx, ty)

    @staticmethod
    def scale(sx, sy=None):
        if sy is None:
            sy = sx
        return Mat(sx, 0, 0, sy, 0, 0)

    @staticmethod
    def rotate(deg):
        r = math.radians(deg)
        cs, sn = math.cos(r), math.sin(r)
        return Mat(cs, sn, -sn, cs, 0, 0)

    @staticmethod
    def skew(kx_deg=0.0, ky_deg=0.0):
        return Mat(1, math.tan(math.radians(ky_deg)), math.tan(math.radians(kx_deg)), 1, 0, 0)

    @staticmethod
    def from_tuple(t):
        return Mat(*t)

    def to_tuple(self):
        return (self.a, self.b, self.c, self.d, self.tx, self.ty)

    # ------------------------------------------------------------ 运算
    def mul(self, other):
        """self · other（先应用 other，再应用 self）"""
        a1, b1, c1, d1, tx1, ty1 = self.to_tuple()
        a2, b2, c2, d2, tx2, ty2 = other.to_tuple()
        return Mat(
            a1 * a2 + c1 * b2,
            b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2,
            b1 * c2 + d1 * d2,
            a1 * tx2 + c1 * ty2 + tx1,
            b1 * tx2 + d1 * ty2 + ty1,
        )

    def __matmul__(self, other):
        return self.mul(other)

    def apply(self, p):
        x, y = p
        return (self.a * x + self.c * y + self.tx, self.b * x + self.d * y + self.ty)

    def apply_vec(self, v):
        """只应用线性部分（忽略平移），用于方向/向量"""
        x, y = v
        return (self.a * x + self.c * y, self.b * x + self.d * y)

    def invert(self):
        det = self.a * self.d - self.b * self.c
        if abs(det) < 1e-12:
            raise ValueError("singular matrix (det≈0), cannot invert")
        ia, ib, ic, id_ = self.d / det, -self.b / det, -self.c / det, self.a / det
        return Mat(ia, ib, ic, id_,
                   -(ia * self.tx + ic * self.ty),
                   -(ib * self.tx + id_ * self.ty))

    def det(self):
        return self.a * self.d - self.b * self.c

    def scale_factor(self):
        """线性部分的面积缩放因子平方根（描边宽度按此缩放）"""
        return math.sqrt(abs(self.det()))

    def decompose(self):
        """分解为 (tx, ty, rotation_deg, sx, sy, skew_x_deg)（QR 近似，用于调试/校验）"""
        sx = math.hypot(self.a, self.b)
        rot = math.degrees(math.atan2(self.b, self.a))
        # 去除旋转后的 c,d
        cs, sn = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        # R^-1 · M 的 d 分量
        sy = -sn * self.c + cs * self.d
        skew = 0.0
        if abs(sx) > 1e-12:
            skew = math.degrees(math.atan2(cs * self.c + sn * self.d, sy if abs(sy) > 1e-12 else 1e-12))
        return (self.tx, self.ty, rot, sx, sy, skew)

    # ------------------------------------------------------------ 输出
    def to_xfl(self):
        """XFL <Matrix> 属性串（实例矩阵的 tx/ty 为像素，实测 Animate 2020 约定）"""
        return (f'a="{self.a:.6f}" b="{self.b:.6f}" c="{self.c:.6f}" d="{self.d:.6f}" '
                f'tx="{self.tx:.4f}" ty="{self.ty:.4f}"')

    def __repr__(self):
        return (f"Mat(a={self.a:.4f}, b={self.b:.4f}, c={self.c:.4f}, d={self.d:.4f}, "
                f"tx={self.tx:.2f}, ty={self.ty:.2f})")

    def approx_eq(self, other, eps=1e-6):
        return all(abs(x - y) <= eps for x, y in zip(self.to_tuple(), other.to_tuple()))


# ================================================================ 缓动
def _linear(t):
    return t


def _ease_in(t):
    return t * t


def _ease_out(t):
    return 1 - (1 - t) * (1 - t)


def _ease_in_out(t):
    return 2 * t * t if t < 0.5 else 1 - 2 * (1 - t) * (1 - t)


EASINGS = {
    "linear": _linear,
    "in": _ease_in,
    "out": _ease_out,
    "inout": _ease_in_out,
    "smooth": _ease_in_out,
    "ease_in": _ease_in,
    "ease_out": _ease_out,
    "ease_in_out": _ease_in_out,
}


def ease(kind, t):
    """按名称或可调用对象求缓动值。t∈[0,1] → 返回进度（允许超出 0..1 的回弹类曲线）"""
    if callable(kind):
        return kind(t)
    fn = EASINGS.get(str(kind).lower())
    if fn is None:
        raise ValueError(f"unknown easing: {kind!r} (available: {sorted(EASINGS)})")
    return fn(t)


def acceleration_curve(accel, t):
    """Animate 2020 传统补间 acceleration 的进度曲线（由 spike S2 实测拟合）：
    accel>0 前慢后快：p=(1-k)t + k t²；accel<0 前快后慢：p=(1-|k|)t + |k|(1-(1-t)²)"""
    k = max(-100.0, min(100.0, float(accel))) / 100.0
    if k >= 0:
        return (1 - k) * t + k * t * t
    kk = -k
    return (1 - kk) * t + kk * (1 - (1 - t) * (1 - t))


def easing_to_acceleration(easing):
    """把命名缓动映射为 XFL acceleration（-100..100）。
    返回 None 表示该缓动无法用单段 acceleration 精确表达（应走逐帧烘焙）。"""
    if easing is None:
        return 0
    if isinstance(easing, (int, float)):
        return int(max(-100, min(100, easing)))
    name = str(easing).lower()
    if name == "linear":
        return 0
    if name in ("in", "ease_in"):
        return 100
    if name in ("out", "ease_out"):
        return -100
    if name in ("inout", "smooth", "ease_in_out"):
        return 0        # 单段 acceleration 无法表达 S 形，退化为线性；复杂缓动请烘焙
    raise ValueError(f"unknown easing: {easing!r}")


def fit_acceleration(fn, samples=41):
    """给自定义缓动函数拟合最接近的整数 acceleration（-100..100）"""
    ts = [i / (samples - 1) for i in range(samples)]
    targets = [fn(t) for t in ts]
    best, best_err = 0, float("inf")
    for acc in range(-100, 101):
        err = sum((acceleration_curve(acc, t) - y) ** 2 for t, y in zip(ts, targets))
        if err < best_err:
            best, best_err = acc, err
    return best
