# Evidence-only Godot 4 geometry diagnostic. Distances are meters.
extends RefCounted

static func crossings(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, mask: int, margin_m: float = 0.004) -> Dictionary:
	# Ignore endpoint touches. A support contact is not a proof of penetration.
	# Crossings wholly inside a concave shell are not detected by this ray test.
	var length := from.distance_to(to)
	if length <= 2.0 * margin_m:
		return {}
	var axis := (to - from) / length
	var ray := PhysicsRayQueryParameters3D.create(from + axis * margin_m, to - axis * margin_m, mask)
	ray.hit_back_faces = true
	var hit := space.intersect_ray(ray)
	if hit.is_empty():
		return {}
	var position: Vector3 = hit.position
	var normal: Vector3 = hit.normal
	return {
		"point": position, "normal": normal,
		"collider": hit.collider,
		"from_m": from, "to_m": to,
		"before_m": from.distance_to(position), "after_m": to.distance_to(position),
		"line_fraction": from.distance_to(position) / length,
		"tail_normal_m": absf((to - position).dot(normal))
	}

static func convex_point_overlaps(space: PhysicsDirectSpaceState3D, point: Vector3, mask: int) -> Array:
	# An extra control for proxies composed of closed convex shapes, off
	# by default for floors or ray-only concave room triangles.
	var query := PhysicsPointQueryParameters3D.new()
	query.position = point
	query.collision_mask = mask
	return space.intersect_point(query)

static func release_status(evidence: Dictionary) -> String:
	# Inputs are verdicts of independently run checks, not inferred from no hits.
	# This function intentionally cannot promote an unmeasured video to PASS.
	var fields := [
		"production_render", "bone_environment", "body_mesh_environment",
		"skin_clothing_and_self", "held_props", "continuous_contact_motion"
	]
	for key in fields:
		if evidence.get(key, "UNVERIFIED") == "FAIL":
			return "FAIL"
	var allow_not_applicable := ["held_props"]
	for key in fields:
		var value: String = evidence.get(key, "UNVERIFIED")
		if value == "PASS":
			continue
		if value == "NOT_APPLICABLE" and key in allow_not_applicable:
			continue
		return "UNVERIFIED"
	return "PASS"
