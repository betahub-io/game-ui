extends SceneTree
## Renders one generated widget offscreen at the design size; saves a PNG and every named node's rect.
##   Godot --path godot-harness -s render.gd -- --scene=BH_ReportScreen --out=DIR [--size=1920x1080]
##       [--theme=Light] [--states=TypeRowBox:row--focused,TypeBug:switch-option--on] [--name=suffix]

const SCENES := "res://addons/betahub/ui/generated/%s.tscn"
const BHStyler := preload("res://addons/betahub/ui/runtime/bh_styler.gd")
const DEFAULT_SIZE := Vector2i(1920, 1080)
const SETTLE_FRAMES := 5
const RELAYOUT_PASSES := 3
## Stands in for the game behind the form.
const GROUND := Color(0.23, 0.29, 0.35)


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var args := {}
	for arg in OS.get_cmdline_user_args():
		var pair := arg.trim_prefix("--").split("=", true, 1)
		if pair.size() == 2:
			args[pair[0]] = pair[1]
	var size := DEFAULT_SIZE
	if args.has("size"):
		var wh: PackedStringArray = args["size"].split("x")
		size = Vector2i(int(wh[0]), int(wh[1]))
	var viewport := SubViewport.new()
	viewport.size = size
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(viewport)
	var ground := ColorRect.new()
	ground.color = GROUND
	ground.size = size
	viewport.add_child(ground)
	var scene: PackedScene = load(SCENES % args["scene"])
	var widget: Control = scene.instantiate()
	viewport.add_child(widget)
	widget.position = Vector2.ZERO
	widget.size = size
	if args.has("theme"):
		BHStyler.set_theme(widget, args["theme"])
	if args.has("states"):
		for pair in args["states"].split(","):
			var node_class: PackedStringArray = pair.split(":")
			BHStyler.set_class(widget.get_node("%" + node_class[0]), node_class[1], true)
	for i in SETTLE_FRAMES:
		await process_frame
	widget.relayout(RELAYOUT_PASSES)
	await RenderingServer.frame_post_draw
	var out: String = args["out"]
	var stem: String = args["scene"] + ("-" + args["name"] if args.has("name") else "")
	DirAccess.make_dir_recursive_absolute(out)
	viewport.get_texture().get_image().save_png("%s/%s.png" % [out, stem])
	var file := FileAccess.open("%s/%s.geometry.json" % [out, stem], FileAccess.WRITE)
	file.store_string(JSON.stringify(widget.geometry(), " ", false))
	file.close()
	print("HARNESS rendered %s at %dx%d" % [args["scene"], size.x, size.y])
	quit()
