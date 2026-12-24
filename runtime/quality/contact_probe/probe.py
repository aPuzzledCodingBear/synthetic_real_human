"""Run the surface rejector on actual posed geometry in a shared index space."""
from pathlib import Path
import ctypes as ct
import numpy as np

lib = ct.CDLL(str(Path(__file__).resolve().with_name('surface.dylib')))
lib.scan.restype = None
lib.scan.argtypes = [ct.c_void_p, ct.c_int, ct.c_int, ct.c_void_p,
                     ct.c_int, ct.c_void_p, ct.c_int, ct.c_void_p]

def scan(v, s, c):
    if (not isinstance(v, np.ndarray) or v.ndim != 3 or v.shape[2] != 3 or not v.size or not v.flags.c_contiguous
            or v.dtype != np.float32 or not np.isfinite(v).all()
            or v.size >= 2**31):
        raise ValueError("Expected finite contiguous float32 F x V x 3")
    faces = []
    for x in (s, c):
        x = np.asarray(x)
        if (x.ndim != 2 or x.shape[1] != 3 or x.dtype.kind not in "iu"
                or not x.size or x.size >= 2**31
                or x.min() < 0 or x.max() >= v.shape[1]):
            raise ValueError("Invalid triangle indices")
        faces.append(np.ascontiguousarray(x, 'i').reshape(-1, 3))
    s, c = faces
    out = np.zeros((len(v), 3, 3), 'i')
    lib.scan(v.ctypes.data, v.shape[1], len(v), s.ctypes.data, len(s),
             c.ctypes.data, len(c), out.ctypes.data)
    return out

def gap(z,p,h):
 q=abs(z-p)-h
 return np.linalg.norm(np.maximum(q,0),axis=1)+np.minimum(0,q.max(1))

def _real_array(value):
    x = np.asarray(value)
    if x.dtype.kind not in "fiu":
        raise ValueError("Expected real numeric evidence")
    return x.astype(float, copy=False)

def _threshold(value, name):
    x = _real_array(value)
    if x.shape != () or not np.isfinite(x) or x < 0:
        raise ValueError(f"Invalid {name}")
    return float(x)

def _points(values):
    x = _real_array(values)
    if x.ndim != 2 or x.shape[1] != 3 or not x.size or not np.isfinite(x).all():
        raise ValueError("Expected nonempty finite N x 3 points")
    return x

def contact(points, center, axes, half):
    """Minimum vertex SDF in the supplied oriented box's coordinates."""
    points = _points(points)
    center, axes, half = (_real_array(x) for x in (center, axes, half))
    if (center.shape != (3,) or axes.shape != (3, 3) or half.shape != (3,)
            or not all(np.isfinite(x).all() for x in (center, axes, half))
            or not (half > 0).all()
            or not np.allclose(axes.T @ axes, np.eye(3), atol=1e-6, rtol=0)):
        raise ValueError("Invalid oriented box")
    local = (points-center) @ axes
    values = gap(local, 0, half)
    if not np.isfinite(values).all():
        raise ValueError("Invalid contact gap")
    return float(values.min())

def reject_grip(gaps,required,max_gap,allowed_depth):
    """Every required hand must hold. Non-holders may not penetrate either."""
    g = _real_array(gaps)
    r = np.asarray(required)
    max_gap = _threshold(max_gap, "maximum gap")
    allowed_depth = _threshold(allowed_depth, "allowed depth")
    if (g.ndim != 1 or not g.size or r.shape != g.shape or r.dtype.kind != "b"
            or not np.isfinite(g).all()):
        raise ValueError("Invalid hand evidence")
    return bool(np.any(g < -allowed_depth) or np.any(g[r] > max_gap))

def support(corners,plane_y,required,limit):
    """Horizontal support only. Caller must verify the actual footprint."""
    corners = _points(corners)
    plane = _real_array(plane_y)
    limit = _threshold(limit, "support limit")
    if plane.shape != () or not np.isfinite(plane) or not isinstance(required, (bool, np.bool_)):
        raise ValueError("Invalid support plane or requirement")
    low = float(corners[:, 1].min() - plane)
    if not np.isfinite(low):
        raise ValueError("Invalid support gap")
    return low < -limit or (required and low > limit)
