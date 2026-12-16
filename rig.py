"""
rig.py —— 关节树 / FK / 2-bone 解析 IK / 逐帧烘焙（零第三方依赖）

约定（与 geom.Mat / XFL 一致）：
- 屏幕坐标系 y 向下，正角度为顺时针。
- 关节局部变换：world(j) = world(parent) · Translate(offset) · Rotate(rest_angle + angle)
  · offset 在父关节坐标系中（随父关节旋转）；
  · angle 为相对静止姿态的角度差（度），可被 limits 限位。
- Part：把元件（注册点 = 关节，由 symbol_svg(origin=...) 保证）绑到关节；
  origin 为元件内需要对齐到关节的局部点（默认 (0,0)）。

主路径是逐帧烘焙：每帧把解算出的矩阵直接写成 DOMSymbolInstance 关键帧，
不依赖 Animate 补间语义；静止段自动折叠，step>1 可降采样。
"""
import math

from geom import Mat, ease

__all__ = ["Joint", "Part", "Rig", "mirror_pose", "solve_two_bone"]


def _wrap180(a):
    while a > 180:
        a -= 360
    while a < -180:
        a += 360
    return a


class Joint:
    __slots__ = ("name", "parent", "offset", "rest_angle", "angle", "limits")

    def __init__(self, name, parent=None, offset=(0.0, 0.0), rest_angle=0.0, limits=None):
        self.name = name
        self.parent = parent          # 父关节名（None = 根）
        self.offset = (float(offset[0]), float(offset[1]))
        self.rest_angle = float(rest_angle)
        self.angle = 0.0
        self.limits = limits          # (min_deg, max_deg) 或 None

    def set_angle(self, deg):
        a = float(deg)
        if self.limits is not None:
            lo, hi = self.limits
            a = max(lo, min(hi, a))
        self.angle = a
        return self.angle


class Part:
    __slots__ = ("name", "lib_name", "joint", "layer", "origin", "z")

    def __init__(self, name, lib_name, joint, layer=None, origin=(0.0, 0.0), z=None):
        self.name = name
        self.lib_name = lib_name
        self.joint = joint
        self.layer = layer or name
        self.origin = (float(origin[0]), float(origin[1]))
        self.z = z


def mirror_pose(pose, suffix=("_L", "_R")):
    """左右镜像姿势：_L <-> _R 互换，角度取反（x -> -x 的屏幕坐标系镜像）"""
    out = {}
    for k, v in pose.items():
        if k.endswith(suffix[0]):
            nk = k[: -len(suffix[0])] + suffix[1]
        elif k.endswith(suffix[1]):
            nk = k[: -len(suffix[1])] + suffix[0]
        else:
            nk = k
        out[nk] = -v if isinstance(v, (int, float)) else v
    return out


def solve_two_bone(p_root, o_mid, o_end, target, bend=1,
                   rest_root=0.0, rest_mid=0.0):
    """2-bone 解析 IK（在根关节父坐标系中求解）。

    参数：
      p_root : 根关节枢轴在父坐标系中的位置
      o_mid  : 中间关节相对根的偏移（根局部坐标）
      o_end  : 末端关节相对中间的偏移（中间局部坐标）
      target : 目标点（根关节父坐标系）
      bend   : +1 / -1 控制肘/膝弯曲朝向
    返回 (root_frame_deg, mid_frame_deg, reachable)：根/中间关节的"绝对朝向角"
    （即 rest_angle + angle 应取的值）。目标超距时自然伸直。
    """
    L1 = math.hypot(*o_mid)
    L2 = math.hypot(*o_end)
    if L1 < 1e-9 or L2 < 1e-9:
        raise ValueError("zero-length bone")
    dx = target[0] - p_root[0]
    dy = target[1] - p_root[1]
    raw_dist = math.hypot(dx, dy)
    dist = raw_dist
    max_reach = L1 + L2 - 1e-9
    min_reach = abs(L1 - L2) + 1e-9
    reachable = True
    straight = False
    if dist > max_reach:
        dist = max_reach
        reachable = False
        straight = True
    elif dist < min_reach:
        dist = min_reach
        reachable = False
    theta_d = math.atan2(dy, dx)
    cos_a = (L1 * L1 + dist * dist - L2 * L2) / (2.0 * L1 * dist)
    cos_a = max(-1.0, min(1.0, cos_a))
    alpha = math.acos(cos_a)
    theta1 = theta_d if straight else theta_d - bend * alpha
    # 中间关节位置
    mx = p_root[0] + L1 * math.cos(theta1)
    my = p_root[1] + L1 * math.sin(theta1)
    theta2 = math.atan2(target[1] - my, target[0] - mx)
    # 骨骼偏移方向在各自局部坐标中的角度
    phi1 = math.atan2(o_mid[1], o_mid[0])
    phi2 = math.atan2(o_end[1], o_end[0])
    root_frame = math.degrees(theta1 - phi1)
    # 注意：world(mid) 的旋转是 R(root_frame) 之后叠加 R(mid_frame)，
    # 第二段骨在父坐标系中的方向 = phi2 + root_frame + mid_frame = theta2
    mid_frame = math.degrees(theta2 - phi2) - root_frame
    return root_frame, mid_frame, reachable


class Rig:
    def __init__(self):
        self.joints = {}          # name -> Joint（插入顺序 = 层级安全顺序）
        self.parts = []           # [Part]（顺序 = 图层 z 序，先添加的在上）
        self.keys = {}            # frame -> {"angles": {...}, "ik": {...}, "easing": ...}
        self._ik_state = {}       # joint -> (target, bend) 当前 IK 状态（key 时快照）
        self._root_delta = (0.0, 0.0)   # 根关节整体平移（走路起伏/位移）
        self._frame_mats = {}     # frame -> {joint: Mat}（bake 后填充，供验证）
        self.exposes = []         # [(layer, mapping, follow_joint)]

    # ------------------------------------------------------------ 建模
    def joint(self, name, parent=None, at=(0.0, 0.0), rest_angle=0.0, limits=None):
        if name in self.joints:
            raise ValueError(f"duplicate joint: {name}")
        if parent is not None and parent not in self.joints:
            raise KeyError(f"parent joint not found: {parent}")
        self.joints[name] = Joint(name, parent, at, rest_angle, limits)
        return self

    def part(self, name, lib_name, joint, layer=None, origin=(0.0, 0.0), z=None):
        if joint not in self.joints:
            raise KeyError(f"joint not found: {joint}")
        self.parts.append(Part(name, lib_name, joint, layer, origin, z))
        return self

    def expose(self, layer, mapping, follow=None):
        """登记曝光表图层（口型/眨眼/表情切换）。follow 为关节名时，烘焙期让
        该图层每帧复用该关节矩阵（口型跟随头部运动）。"""
        self.exposes.append((layer, mapping, follow))
        return self

    # ------------------------------------------------------------ 姿势
    def reset(self):
        for j in self.joints.values():
            j.angle = 0.0
        self._ik_state.clear()
        self._root_delta = (0.0, 0.0)
        return self

    def translate(self, dx=0.0, dy=0.0):
        """根关节整体平移增量（世界坐标 px），用于走路起伏/位移"""
        self._root_delta = (float(dx), float(dy))
        return self

    def pose(self, angles=None, **kw):
        """设置关节角度差（度）。angles 为 dict，或直接传关键字参数。"""
        data = dict(angles or {})
        data.update(kw)
        for k, v in data.items():
            if k not in self.joints:
                raise KeyError(f"joint not found: {k}")
            self.joints[k].set_angle(v)
            self._ik_state.pop(k, None)     # 显式给角度即退出该关节的 IK 状态
        return self

    def _ordered(self):
        """按层级安全顺序（父先于子）返回关节列表"""
        out, seen = [], set()

        def visit(name):
            if name in seen:
                return
            j = self.joints[name]
            if j.parent is not None:
                visit(j.parent)
            seen.add(name)
            out.append(j)

        for n in self.joints:
            visit(n)
        return out

    def local_matrix(self, name):
        j = self.joints[name]
        return Mat.translate(*j.offset) @ Mat.rotate(j.rest_angle + j.angle)

    def world_matrices(self):
        """当前姿势下全部关节的世界矩阵"""
        out = {}
        dx, dy = self._root_delta
        for j in self._ordered():
            local = self.local_matrix(j.name)
            if j.parent is None:
                if dx or dy:
                    local = Mat.translate(dx, dy) @ local
                out[j.name] = local
            else:
                out[j.name] = out[j.parent] @ local
        return out

    def world(self, name):
        return self.world_matrices()[name]

    def _parent_world(self, name, mats=None):
        j = self.joints[name]
        if j.parent is None:
            return Mat.identity()
        return (mats or self.world_matrices())[j.parent]

    # ------------------------------------------------------------ IK
    def ik(self, joint_name, target, bend=1):
        """2-bone 解析 IK：让 joint_name（末端）到达世界坐标 target。
        自动取末端 -> 父 -> 祖父 作为两段骨；bend=±1 控制弯曲方向。返回可达性。"""
        if joint_name not in self.joints:
            raise KeyError(f"joint not found: {joint_name}")
        end = self.joints[joint_name]
        if end.parent is None:
            raise ValueError(f"joint {joint_name} has no parent for IK")
        mid = self.joints[end.parent]
        if mid.parent is None:
            raise ValueError(f"joint {joint_name} needs two ancestors for 2-bone IK")
        root = self.joints[mid.parent]
        mats = self.world_matrices()
        # 根关节枢轴在父坐标系中的位置
        if root.parent is None:
            p_root = root.offset
        else:
            p_root = root.offset   # root.offset 本身就在其父坐标系中
        # 目标变换到根的父坐标系
        parent_w = mats[root.parent] if root.parent is not None else Mat.identity()
        t_local = parent_w.invert().apply(target)
        root_frame, mid_frame, reachable = solve_two_bone(
            p_root, mid.offset, end.offset, t_local, bend=bend,
            rest_root=root.rest_angle, rest_mid=mid.rest_angle)
        root.set_angle(_wrap180(root_frame - root.rest_angle))
        mid.set_angle(_wrap180(mid_frame - mid.rest_angle))
        self._ik_state[joint_name] = ((float(target[0]), float(target[1])), int(bend))
        return reachable

    # ------------------------------------------------------------ 关键姿势
    def key(self, frame, angles=None, easing=None, ik=None, root=None):
        """在 frame（1 起）记录当前姿势为关键姿势。
        angles 可覆盖部分关节角度；ik={joint: (target, bend)} 可现场解 IK；
        root=(dx, dy) 设置根平移；easing 为该关键姿势到下一关键姿势这一段的缓动。"""
        frame = int(frame)
        if angles:
            self.pose(angles)
        if root is not None:
            self.translate(*root)
        if ik:
            for jn, spec in ik.items():
                if isinstance(spec, dict):
                    self.ik(jn, spec["target"], spec.get("bend", 1))
                else:
                    self.ik(jn, spec[0], spec[1] if len(spec) > 1 else 1)
        self.keys[frame] = {
            "angles": {n: j.angle for n, j in self.joints.items()},
            "ik": dict(self._ik_state),
            "root": tuple(self._root_delta),
            "easing": easing,
        }
        return self

    def _sorted_keys(self):
        if not self.keys:
            self.key(1)
        return sorted(self.keys)

    def _angles_at(self, frame):
        """插值出 frame 时刻的关节角 + 待重解的 IK 目标，返回 (angles, ik_now)"""
        ks = self._sorted_keys()
        if frame <= ks[0]:
            k = self.keys[ks[0]]
            return dict(k["angles"]), dict(k["ik"]), tuple(k.get("root", (0.0, 0.0)))
        if frame >= ks[-1]:
            k = self.keys[ks[-1]]
            return dict(k["angles"]), dict(k["ik"]), tuple(k.get("root", (0.0, 0.0)))
        lo = max(k for k in ks if k <= frame)
        hi = min(k for k in ks if k > frame)
        k0, k1 = self.keys[lo], self.keys[hi]
        t = (frame - lo) / float(hi - lo)
        kind = k0.get("easing") or "smooth"
        p = ease(kind, t)
        angles = {}
        for n in self.joints:
            a0 = k0["angles"].get(n, 0.0)
            a1 = k1["angles"].get(n, 0.0)
            angles[n] = a0 + (a1 - a0) * p
        # IK 目标插值：两关键帧都有同一 IK 目标时逐帧重解
        ik_now = {}
        for jn in set(k0["ik"]) & set(k1["ik"]):
            (t0, b0) = k0["ik"][jn]
            (t1, b1) = k1["ik"][jn]
            ik_now[jn] = ((t0[0] + (t1[0] - t0[0]) * p, t0[1] + (t1[1] - t0[1]) * p), b0)
        r0 = k0.get("root", (0.0, 0.0))
        r1 = k1.get("root", (0.0, 0.0))
        root_d = (r0[0] + (r1[0] - r0[0]) * p, r0[1] + (r1[1] - r0[1]) * p)
        return angles, ik_now, root_d

    def matrices_at(self, frame):
        """任意帧（可为小数帧）的世界矩阵字典（不修改当前姿势）"""
        saved = {n: j.angle for n, j in self.joints.items()}
        saved_ik = dict(self._ik_state)
        saved_root = self._root_delta
        try:
            angles, ik_now, root_d = self._angles_at(frame)
            for n, a in angles.items():
                self.joints[n].angle = a
            self._root_delta = root_d
            for jn in sorted(ik_now, key=lambda n: len(self._chain(n))):
                target, bend = ik_now[jn]
                self._ik_state = {}
                self.ik(jn, target, bend)
            return self.world_matrices()
        finally:
            for n, a in saved.items():
                self.joints[n].angle = a
            self._ik_state = saved_ik
            self._root_delta = saved_root

    def _chain(self, name):
        chain = []
        cur = name
        while cur is not None:
            chain.append(cur)
            cur = self.joints[cur].parent
        return chain

    def world_at(self, frame, joint):
        return self.matrices_at(frame)[joint]

    # ------------------------------------------------------------ 烘焙
    def bake(self, doc, total_frames=None, step=1, easing="smooth",
             eps=0.5, angle_eps=0.15, create_layers=True, inst_prefix=""):
        """解算并逐帧写入 XFL 关键帧（不依赖 Animate 补间）。

        - step：降采样步长（1 = 逐帧）；末帧始终写入。
        - eps：平移/缩放差阈值（px），小于则视为相同。
        - angle_eps：旋转角差阈值（度），小于则视为相同。
        - easing：关键姿势间默认缓动（关键帧自身 easing 优先）。
        - 返回统计 dict：{frames, keyframes_written, folded, layers}
        """
        step = max(1, int(step))
        ks = self._sorted_keys()
        total = int(total_frames or ks[-1])
        if total < ks[-1]:
            total = ks[-1]

        # 图层：按 Part 顺序（先添加 = 顶层）
        if create_layers:
            for p in self.parts:
                if p.layer not in doc.layer_frames:
                    doc.layer(p.layer, color="#5B00C7")

        frames = list(range(1, total + 1, step))
        if frames[-1] != total:
            frames.append(total)

        last_mats = {}
        written = 0
        folded = 0
        lin_tol = 2.0 * math.sin(math.radians(max(1e-6, angle_eps)) / 2.0)
        self._frame_mats = {}

        for f in frames:
            mats = self.matrices_at(f)
            self._frame_mats[f] = mats
            for p in self.parts:
                m = mats[p.joint] @ Mat.translate(-p.origin[0], -p.origin[1])
                prev = last_mats.get(p.name)
                if prev is not None and self._same_matrix(prev, m, eps, lin_tol):
                    folded += 1
                    continue
                doc.place_matrix(p.layer, p.lib_name, m, frame=f,
                                 name=(inst_prefix + p.name) if p.name else None,
                                 new_keyframe=False)
                last_mats[p.name] = m
                written += 1

        # 曝光表（跟随关节矩阵）
        for layer, mapping, follow in self.exposes:
            if follow is not None:
                def _follow(frame, _j=follow):
                    return self.world_at(frame, _j)
                doc.expose(layer, mapping, follow=_follow)
            else:
                doc.expose(layer, mapping)

        return {"frames": len(frames), "total_frames": total,
                "keyframes_written": written, "folded": folded,
                "layers": [p.layer for p in self.parts]}

    @staticmethod
    def _same_matrix(a, b, eps, lin_tol):
        ta, tb = a.to_tuple(), b.to_tuple()
        # 线性分量（旋转/缩放）用角度容差，平移/缩放用 px 容差
        if any(abs(ta[i] - tb[i]) > lin_tol for i in range(4)):
            return False
        return abs(ta[4] - tb[4]) <= eps and abs(ta[5] - tb[5]) <= eps
