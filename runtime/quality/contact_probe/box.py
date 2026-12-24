"""Open oriented box versus nondegenerate triangle surfaces, in box space."""
import numpy as np

def overlaps(triangles, half):
    t=np.asarray(triangles,dtype=float)
    h=np.asarray(half,dtype=float)
    if t.shape[1:]!=(3,3) or not np.isfinite(t).all() or not np.isfinite(h).all() or not (h>0).all():
        raise ValueError("Invalid geometry")
    ids=np.flatnonzero(((t.max(1)>-h)&(t.min(1)<h)).all(1))
    if not len(ids):
        return ids
    a=t[ids]
    e=np.roll(a,-1,axis=1)-a
    normals=np.cross(e[:,0],e[:,1])
    axes=np.concatenate((normals[:,None,:],np.cross(e[:,:,None,:],np.eye(3)).reshape(-1,9,3)),1)
    r=np.einsum('nai,i->na',abs(axes),h)
    dots=np.einsum('nai,nvi->nav',axes,a)
    valid=np.linalg.norm(normals,axis=1)>1e-12
    inside=((dots.min(2)<r)&(dots.max(2)>-r))|(r<1e-15)
    return ids[valid&inside.all(1)]
