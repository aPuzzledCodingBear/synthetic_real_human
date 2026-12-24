"""Run the surface rejector on actual posed geometry in a shared index space."""
from pathlib import Path
import ctypes as ct
import numpy as np

lib = ct.CDLL(str(Path(__file__).resolve().with_name('surface.dylib')))
lib.scan.restype = None
lib.scan.argtypes = [ct.c_void_p, ct.c_int, ct.c_int, ct.c_void_p,
                     ct.c_int, ct.c_void_p, ct.c_int, ct.c_void_p]

def scan(v, s, c):
    if (v.ndim != 3 or v.shape[2] != 3 or not v.size or not v.flags.c_contiguous
            or v.dtype != np.float32 or not np.isfinite(v).all()
            or v.size >= 2**31):
        raise ValueError("Expected finite contiguous float32 F x V x 3")
    faces = []
    for x in (s, c):
        x = np.asarray(x)
        if (x.dtype.kind not in "iu" or not x.size or x.size >= 2**31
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

def contact(points, center, axes, half):
    """Minimum vertex SDF in the supplied oriented box's coordinates."""
    local=(np.asarray(points)-center)@axes
    if not len(local) or not np.isfinite(local).all():
        raise ValueError("Missing or invalid contact samples")
    return float(gap(local,0,half).min())

def reject_grip(gaps,required,max_gap,allowed_depth):
    """Every required hand must hold. Non-holders may not penetrate either."""
    g=np.asarray(gaps)
    return bool(np.any(~np.isfinite(g)) or np.any(g < -allowed_depth)
                or np.any(g[np.asarray(required,dtype=bool)]>max_gap))

def support(corners,plane_y,required,limit):
    """Horizontal support only. Caller must verify the actual footprint."""
    low=float(np.min(np.asarray(corners)[:,1])-plane_y)
    return not np.isfinite(low) or low < -limit or (required and low>limit)
