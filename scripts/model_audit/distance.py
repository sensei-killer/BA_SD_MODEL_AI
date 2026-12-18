"""World-space surface measurements using the NumPy bundled with Blender."""

import numpy as np


def dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def divide(numerator, denominator):
    return np.divide(numerator, denominator, out=np.zeros_like(numerator), where=denominator != 0)


def closest_pairs(left, right):
    """Test segment/face crossings, projected vertices and clamped segment pairs."""
    best = np.inf
    result = None

    def consider(a, b, valid=True, *, reverse=False):
        nonlocal best, result
        d = np.where(valid, dot(a - b, a - b), np.inf)
        i = int(np.argmin(d))
        if d[i] < best:
            best = d[i]
            result = (b[i], a[i], i) if reverse else (a[i], b[i], i)

    for source, target, reverse in ((left, right, False), (right, left, True)):
        base, u, v = target.transpose(1, 0, 2)
        normal = np.cross(u - base, v - base)
        norm2 = dot(normal, normal)

        def inside(p, target=target, normal=normal):
            return np.logical_and.reduce([
                dot(np.cross(target[:, k] - target[:, k - 1], p - target[:, k - 1]), normal) >= 0
                for k in range(3)
            ])

        for k in range(3):
            a, b = source[:, k - 1], source[:, k]
            height = dot(a - base, normal)
            foot = a - divide(height, norm2)[:, None] * normal
            consider(a, foot, (norm2 > 0) & inside(foot), reverse=reverse)
            den = dot(b - a, normal)
            t = divide(-height, den)
            hit = a + t[:, None] * (b - a)
            passed = (den != 0) & (t >= 0) & (t <= 1) & inside(hit)
            if passed.any():
                i = int(np.argmax(passed))
                return hit[i], hit[i], i

    for k in range(3):
        a = left[:, k - 1]
        u = left[:, k] - a
        uu = dot(u, u)
        for j in range(3):
            b = right[:, j - 1]
            v = right[:, j] - b
            vv = dot(v, v)
            w = b - a
            wu, wv = dot(w, u), dot(w, v)
            consider(a, b + np.clip(divide(-wv, vv), 0, 1)[:, None] * v)
            consider(a + np.clip(divide(wu, uu), 0, 1)[:, None] * u, b)
            normal = np.cross(u, v)
            den = dot(normal, normal)
            s = divide(dot(np.cross(w, v), normal), den)
            t = divide(dot(np.cross(w, u), normal), den)
            valid = (den > 0) & (s > 0) & (s < 1) & (t > 0) & (t < 1)
            consider(a + s[:, None] * u, b + t[:, None] * v, valid)
    return result


def nearest(left, right):
    """Bound each search with a real point pair. Process neighboring boxes in small batches."""
    if not len(left) or not len(right):
        raise ValueError("Distance needs two nonempty sets of triangles")
    if len(left) > len(right):
        b, a, j, i = nearest(right, left)
        return a, b, i, j
    lo, hi = right.min(axis=1), right.max(axis=1)
    low, high = left.min(axis=1), left.max(axis=1)
    # The nearest vertex of a few distributed samples supplies an upper bound.
    values = right.reshape(-1, 3)
    best = np.inf
    for i in np.linspace(0, len(left) - 1, min(len(left), 32), dtype=int):
        p = left[i, 0]
        d = dot(values - p, values - p)
        j = int(np.argmin(d))
        if d[j] < best:
            best = d[j]
            result = (p, values[j], int(i), j // 3)
    batch = max(1, 65000 // len(right))
    for start in range(0, len(left), batch):
        rows = slice(start, start + batch)
        delta = np.maximum(0, np.maximum(lo - high[rows, None], low[rows, None] - hi))
        i, j = np.nonzero(dot(delta, delta) <= best)
        for offset in range(0, len(i), 4096):
            ids = slice(offset, offset + 4096)
            a, b, k = closest_pairs(left[i[ids] + start], right[j[ids]])
            ds = dot(a - b, a - b)
            if ds < best:
                best = ds
                result = (a, b, int(i[offset + k] + start), int(j[offset + k]))
                if best == 0:
                    return result
    return result


def measure(left, right):
    a, b, i, j = nearest(left, right)
    return {"gap": float(np.linalg.norm(a - b)), "points": [a.tolist(), b.tolist()],
            "triangles": [i, j]}


def winding(point, triangles):
    """Signed solid angle in turns, meaningful for a closed, oriented surface."""
    a, b, c = (triangles - point).transpose(1, 0, 2)
    x, y, z = (np.linalg.norm(v, axis=1) for v in (a, b, c))
    numerator = dot(a, np.cross(b, c))
    denominator = x * y * z + x * dot(b, c) + y * dot(c, a) + z * dot(a, b)
    return float(np.arctan2(numerator, denominator).sum() / (2 * np.pi))


def root_measure(lock, support, axis, depth, epsilon):
    """Measure a specified end separately from any contact along the rest of the strand."""
    projection = lock.points @ axis
    tip = projection.max()
    cap = [i for i, value in zip(lock.indices, projection) if value >= tip - epsilon]
    mask = lock.triangles.mean(axis=1) @ axis >= tip - depth
    if not mask.any():
        raise ValueError("No triangle centroids in the anchor region. Check depth and axis")
    region = measure(lock.triangles[mask], support.triangles)
    region["triangles"][0] = int(np.flatnonzero(mask)[region["triangles"][0]])
    topology = support.topology()
    closed = topology["position_islands"] == 1 and not any(
        topology[key] for key in ("position_boundary_edges", "overused_edges", "inconsistent_winding",
                                  "collapsed_edges", "zero_area_triangles"))
    count = 0
    if closed:
        for i in cap:
            if abs(winding(lock.mesh.points[i], support.triangles)) > .5:
                count += 1
    return {"cap_vertices": cap, "cap_center": lock.mesh.points[cap].mean(axis=0).tolist(),
            "support_closed_oriented": closed, "inside": count if closed else None,
            "region": region, "region_triangles": int(mask.sum())}
