# Godot rig-surface collision screening

A geometry diagnostic, not an animation solver or a renderer release certificate. It distinguishes an overlap in the camera image from a centerline crossing through actual world geometry.

## Reproduce the synthetic controls

Use Godot 4.8:

```sh
godot --headless --path . --script res://synthetic_controls.gd
```

The controls build simple geometry from scratch. They cover a camera-occluded but spatially clear limb, allowed contact at an endpoint, an actual penetration, a path crossing between consecutive samples, a point inside closed convex collision, a clear point, collision-mask separation, and the three release statuses. A control failure is a nonzero exit. There are no downloads, private inputs, or network calls.

## Applying the check

- Replay the actual captured frame states with the production rig, asset transforms and room collision geometry. Use world-space bone endpoints, not projected pixels. Wait for the physics space to initialize, and update skeleton transforms after loading each captured frame. Include frame numbers, phase, source transform version and what surfaces are real mesh vs proxy. A passing root capsule says nothing about arms.
- Call `crossings` on each skeletal segment for every recorded pose. The default endpoint deadband is 4 mm at both ends; it prevents an intentional endpoint touch alone from being a failed crossing. Review object IDs, world point, and penetration evidence. Visual occlusion alone is not a collision. Do not treat a broad-phase support proxy hit as proof of a visible geometry hit.
- A segment between corresponding points in consecutive samples can find potential tunneling. It is **linear between samples**, not a proof about an unknown actual subframe path. Label it separately. `convex_point_overlaps` helps catch samples completely embedded in closed convex proxies; it does not establish that the interior of a concave render mesh is clear.
- A skeleton ray is a centerline only. Geometry outside the ray can still sink into a prop or the floor. It does not measure all skin, clothing, self-intersection or held-prop contact. Verify those separately on the final rendered animation, including full-body side/oblique views and actual skin and prop clearances. Use authored contact surfaces and action-specific tolerances when judging grasp, foot plant and sliding contacts. Until those checks are run, report **UNVERIFIED**; a confirmed violation may fail the candidate outright.
- The release summary only adopts explicitly recorded results for separately checked categories. A missing result stays **UNVERIFIED**. Do not set `PASS` based on this screen alone, hide defects by cropping or relabel an occluded result as visually clear. Only held props may be `NOT_APPLICABLE` if there genuinely are none. It takes evidence for all other categories to return `PASS`.

This directory intentionally contains synthetic fixtures and code only. Character models, recordings, scenes, full audit logs and user video do not belong in the public fixture.
