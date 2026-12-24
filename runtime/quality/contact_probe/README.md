# Surface and grasp regression checks

This probe can reject a rendered pose. A clear result alone cannot authorize release. Missing, malformed or non-finite evidence and invalid thresholds raise ValueError and must be recorded as UNVERIFIED, never treated as clearance. Required hand masks must be nonempty Boolean vectors matching the finite gaps. Contact axes must be orthonormal (absolute tolerance 1e-6) and box half-extents strictly positive.

Build and run in this directory with a C++17 compiler and Python 3 with NumPy. The filename of the shared library is fixed for reproducibility.

```sh
c++ -std=c++17 -O3 -fPIC -shared surface.cpp -o surface.dylib
python3 controls.py
```

Use final posed world vertices including the actual skin and garments. Keep index offsets distinct across surfaces. Feed scan a contiguous float32 array shaped (frames, vertices, 3) and two triangle index arrays. A bounding volume hierarchy is refitted each frame. The result per frame has three rows (skin self, skin vs garment, garment self), each storing a count and the first pair of triangle ordinals. Ignore those ordinals when the count is zero. Shared-index neighbors are skipped. Crossings at seams and intended overlaps need part attribution and inspection from another angle. The float segment test drops near-edge, coplanar and degenerate cases. Preserve rest pose evidence before attributing an overlap to animation.

For each rigid box, transform actual surface triangles to its local space and call box.overlaps with positive half-extents. Include raised and attached parts separately. This separating-axis test catches edges crossing a thin object even when all vertices are outside. Pure boundary contact is excluded. Check support footprints against the actual finite support faces. The support function handles a horizontal plane only.

Record one signed gap per hand per component. Take the minimum across components for each hand separately. Declare the required hands and contact phases before applying reject_grip. An idle hand near an unsupported prop cannot satisfy a two-hand grip. Vertex gaps alone do not establish contact stability or finger opposition. Verify transitions between frames with swept geometry or keep them unverified. Synthetic midpoint sampling only demonstrates an endpoint blind spot.

## Aggregate regression evidence

A private pre-fix run used five independent meshes over 816 poses each. A room-versus-body probe reported zero hits. The additional rigid-object check found a static support conflict throughout one track. Two held items registered negative vertex gaps on 2 and 75 frames, while the full triangle-versus-solid test flagged 16 and 182 frames respectively. With two hands required, a separate pickup exceeded 20 mm on one side. Every track also generated skin and garment crossing candidates. Counts cover poses, not unique defects. No claim of visual or physics clearance follows from these numbers.

The five original test groups cover skin and garment crossings, hand-specific separation or intrusion, missing support and penetration, between-sample tunneling, and a triangle crossing a thin box. A sixth group rejects malformed/empty geometry, invalid hand evidence and thresholds. Surface-only crossing tests cannot establish containment clearance. Missing full continuous sweeps, unresolved self-intersections or uncertain visibility keep a production review open.
