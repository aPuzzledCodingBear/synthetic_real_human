extends SceneTree

const AUDIT := preload("res://RigSurfaceAudit.gd")
var errors := 0

func _initialize() -> void:
	run.call_deferred()

func check(name: String, result: bool) -> void:
	print(name, ": ", "PASS" if result else "FAIL")
	if not result:
		errors += 1

func run() -> void:
	var body := StaticBody3D.new()
	body.name = "TestFurniture"
	body.collision_layer = 2
	root.add_child(body)
	var c := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.8, 0.1, 0.8)
	c.shape = box
	c.position.y = 0.75
	body.add_child(c)
	await physics_frame
	await physics_frame
	var space := root.world_3d.direct_space_state
	var a := Vector3(0, 0.80, 0)
	# The clear and bad centerlines overlap from overhead; y decides.
	check("occluded-but-clear", AUDIT.crossings(space, Vector3(0,0.88,-0.14),Vector3(0,0.86,0.14),2).is_empty())
	check("intended-end-contact", AUDIT.crossings(space,Vector3(0,0.89,-0.12),a,2).is_empty())
	var h := AUDIT.crossings(space, Vector3(0,0.89,-0.12),Vector3(0,0.73,0.14),2)
	check("obvious-penetration", not h.is_empty() and h.collider == body and absf(h.point.y - 0.8)<0.002 and h.tail_normal_m > 0.05)
	var swipe := AUDIT.crossings(space,Vector3(-0.55,0.75,0),Vector3(0.55,0.75,0),2)
	check("cross-between-frames", not swipe.is_empty() and swipe.collider == body)
	check("fully-embedded-convex", AUDIT.convex_point_overlaps(space,Vector3(0.1,0.75,0.1),2).size()==1)
	check("clear-point-overlap", AUDIT.convex_point_overlaps(space,Vector3(0.1,0.82,0.1),2).is_empty())
	check("collision-layer-isolation", AUDIT.crossings(space, Vector3(0,0.89,-0.12),Vector3(0,0.73,0.14),4).is_empty())
	check("unmeasured-is-not-pass", AUDIT.release_status({"bone_environment":"PASS"}) == "UNVERIFIED")
	check("known-bad-is-fail", AUDIT.release_status({"bone_environment":"FAIL"}) == "FAIL")
	var reviewed := {
		"production_render":"PASS", "bone_environment":"PASS", "body_mesh_environment":"PASS",
		"skin_clothing_and_self":"PASS", "held_props":"NOT_APPLICABLE", "continuous_contact_motion":"PASS",
	}
	check("only-all-applicable-evidence-passes", AUDIT.release_status(reviewed) == "PASS")
	quit(1 if errors else 0)
