## The Godot half of AgentSuite's rounded-corner check (../../../rounded.md). A project's shots script
## (run by run.sh with the real renderer in a window nobody sees) loads this file, draws each of its
## scenes at every display scale, window size and theme, and calls shoot(): that saves the frame at true
## device pixels and the list of rounded boxes in it, for ../measure.mjs to judge.
##
## Where the boxes come from:
##   notes   what the project's own drawing layer recorded while it drew (custom _draw code): one
##           Dictionary per rounded shape, see note()
##   tree    every visible Control that draws a StyleBoxFlat from its theme (panels, buttons, fields)
## Nothing here is used by a shipped app: it is loaded by path, from tests only.
extends RefCounted

const MIN_OUTLINE := 2.0  ## device pixels: the least width of an outline on a rounded shape
const MIN_RADIUS := 3.0  ## smaller corners have no curve to judge (the meter's own limit)
const MIN_SIZE := 12.0  ## a shape smaller than this is all curve: what is drawn in and around it fills the meter's samples

## Display scales and window sizes to cover: `scales=1,1.25,1.5,2 sizes=1280x800,393x852` after `--`
## on the command line (run.sh passes them), these when absent; or `runs=1280x800@1,393x852@1.5` for
## just those pairs (a fast lane's sample). Sizes are in points: the window is
## size x scale device pixels, as a desktop gives an app that scales with the display. Returns
## [{scale, px (Vector2i), label}], pixels even (a 200 % display has no odd window sizes).
static func matrix(default_sizes: Array = [Vector2i(1280, 800), Vector2i(393, 852)]) -> Array:
	var scales: Array = [1.0, 1.25, 1.5, 2.0]
	var sizes: Array = default_sizes
	for a in OS.get_cmdline_user_args():
		if a.begins_with("scales="):
			scales = Array(a.substr(7).split(",", false)).map(func(s: String) -> float: return s.to_float())
		elif a.begins_with("sizes="):
			sizes = Array(a.substr(6).split(",", false)).map(func(s: String) -> Vector2i: return Vector2i(s.get_slice("x", 0).to_int(), s.get_slice("x", 1).to_int()))
	var pairs: Array = []
	for scale: float in scales:
		for size: Vector2i in sizes:
			pairs.append([size, scale])
	for a in OS.get_cmdline_user_args():
		if a.begins_with("runs="):
			pairs = Array(a.substr(5).split(",", false)).map(func(s: String) -> Array:
				var size := s.get_slice("@", 0)
				return [Vector2i(size.get_slice("x", 0).to_int(), size.get_slice("x", 1).to_int()), maxf(0.25, s.get_slice("@", 1).to_float())])
	var out: Array = []
	for pair: Array in pairs:
		var size: Vector2i = pair[0]
		var scale: float = pair[1]
		var px := Vector2i(roundi(size.x * scale / 2.0) * 2, roundi(size.y * scale / 2.0) * 2)
		out.append({"scale": scale, "px": px, "label": "%dx%d@%s" % [size.x, size.y, str(scale).trim_suffix(".0")]})
	return out

## The folder shots go to: `out=<folder>` after `--`, else the ROUND_CHECK_OUT environment variable.
static func out_dir() -> String:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("out="):
			return a.substr(4)
	return OS.get_environment("ROUND_CHECK_OUT")

## Call first, awaited: puts the window where nobody sees it. run.sh starts the project with a
## borderless, transparent, unfocusable window 64 pixels wide (the system puts a new window on a screen
## whatever position is asked); after its first frame it can go off every screen, and stay there at any size.
static func hide_window(tree: SceneTree) -> void:
	await tree.process_frame
	print("window %s at %s, borderless %s, transparent %s: moving it off screen" % [tree.root.size, tree.root.position, tree.root.borderless, tree.root.transparent])
	tree.root.position = Vector2i(-20000, -20000)
	tree.root.transparent_bg = false  # an opaque ground, as the app has it
	await tree.process_frame

## Resizes the window to `px` device pixels and lets layouts settle.
static func resize(tree: SceneTree, px: Vector2i) -> void:
	tree.root.size = px
	for i in 3:
		await tree.process_frame

## One rounded shape, for a project's drawing layer to append to its own list while it draws:
##   item          the CanvasItem drawing it
##   rect          its box in the item's coordinates (a circle or ring: the square around its outer edge)
##   r             corner radius, or [top left, top right, bottom right, bottom left]
##   stroke        outline width (0: none); the outline lies inside the box
##   stroke_color  the outline's Color
##   name          what to call it in a failure ("" takes the calling line, from `stack`)
##   xf            the draw transform in force (draw_set_transform), when not identity
##   shown         [tl, tr, br, bl] booleans, for an arc that is not a whole ring
##   shadow        the size of its drop shadow or glow, 0 for none (check.mjs then does not read the
##                 shadow around the curve as blur)
##   stack         get_stack() at the call, to name the box by the line that drew it
static func note(item: CanvasItem, rect: Rect2, r: Variant, stroke := 0.0, stroke_color := Color.TRANSPARENT, name := "", xf := Transform2D.IDENTITY, shown: Variant = null, shadow := 0.0, stack: Array = []) -> Dictionary:
	return {"item": item, "rect": rect, "r": r, "stroke": stroke, "stroke_color": stroke_color, "name": name, "xf": xf, "shown": shown, "shadow": shadow, "stack": stack}

## Redraws every CanvasItem under `root`, so one frame's notes hold everything on screen.
static func redraw_all(root: Node, notes: Variant = null) -> void:
	if root is CanvasItem:
		if notes is Array and not root.has_meta(&"round_check_mark"):
			# each time the item draws, a mark goes into the notes: only what its last draw noted is read
			# (put before the item's own draw connections: some draw from the signal, not from _draw)
			root.set_meta(&"round_check_mark", true)
			var theirs: Array = root.draw.get_connections()
			for c: Dictionary in theirs:
				root.draw.disconnect(c["callable"])
			root.draw.connect(func() -> void: notes.append({"item": root, "mark": true}))
			for c: Dictionary in theirs:
				root.draw.connect(c["callable"], int(c["flags"]))
		root.queue_redraw()
	for child in root.get_children():
		redraw_all(child, notes)

## Draws one frame and saves it with its boxes: `<out_dir>/<label>.png` and `.json`. `notes` is the
## project's list (cleared here before the frame, read after it); `style_files` are the res:// paths
## of the drawing layer itself, skipped when a box is named by its calling line. Returns
## {boxes, sites (the name of every shape noted, judged or not, as keys), skipped (shapes the meter
## cannot judge: rotated or stretched), lint (Array of String)}.
static func shoot(tree: SceneTree, label: String, notes: Variant = null, style_files: Array = []) -> Dictionary:
	# A timing test of any project first (quiet-time.sh); nothing to wait for is one quick look.
	OS.execute("sh", [OS.get_environment("ROUND_CHECK_GD").get_base_dir().path_join("../../quiet-time.sh"), "yield", "round check"])
	if notes is Array:
		notes.clear()
	redraw_all(tree.root, notes)
	await tree.process_frame
	if notes is Array:
		notes.clear()  # the frame above may have drawn before its layout settled
	redraw_all(tree.root, notes)
	await tree.process_frame
	RenderingServer.force_draw(false)  # the window is off screen, where nothing is drawn unasked
	var image := tree.root.get_texture().get_image()
	var found := {"boxes": [], "shapes": [], "sites": {}, "skipped": 0, "lint": []}
	if notes is Array:
		_from_notes(notes, tree.root, style_files, found)
	_from_tree(tree.root, tree.root, found)
	_hide_covered(found, tree.root)
	for shape: Dictionary in found["shapes"]:
		if shape["box"] != null:
			found["boxes"].append(shape["box"])
	found.erase("shapes")
	var dir := out_dir()
	if dir != "":
		DirAccess.make_dir_recursive_absolute(dir)
		var base := dir.path_join(label.validate_filename().replace(" ", "_"))
		image.save_png(base + ".png")
		var f := FileAccess.open(base + ".json", FileAccess.WRITE)
		f.store_string(JSON.stringify(found["boxes"], " "))
		f.close()
		if not found["lint"].is_empty():
			var l := FileAccess.open(base + ".lint", FileAccess.WRITE)
			l.store_string("\n".join(found["lint"]) + "\n")
			l.close()
	print("shot %s %s: %d boxes%s%s" % [label, image.get_size(), found["boxes"].size(),
		"" if found["skipped"] == 0 else ", %d not judged (rotated)" % found["skipped"],
		"" if found["lint"].is_empty() else ", %d lint" % found["lint"].size()])
	return found

# From a CanvasItem's coordinates to pixels of the frame.
static func _to_image(item: CanvasItem) -> Transform2D:
	var t := item.get_global_transform_with_canvas()
	if item is Control and item.get_viewport().gui_snap_controls_to_pixels:
		t.origin = t.origin.round()  # Godot draws a Control from a whole pixel, wherever its layout put it
	return _view_to_image(item.get_viewport()) * t

# From a viewport's coordinates to pixels of the frame.
static func _view_to_image(view: Viewport) -> Transform2D:
	var t := view.get_final_transform()
	while view is Window and (view as Window).is_embedded():  # a dialog drawn inside its parent's window
		var outer := (view as Window).get_parent().get_viewport()
		t = outer.get_final_transform() * Transform2D(0.0, Vector2((view as Window).position)) * t
		view = outer
	return t

# What an item's colours are multiplied by: its own and its ancestors' modulate.
static func _tint(item: CanvasItem) -> Color:
	var c := item.self_modulate
	var n: Node = item
	while n is CanvasItem:
		c *= (n as CanvasItem).modulate
		if (n as CanvasItem).top_level:
			break
		n = n.get_parent()
	return c

static func _rgb(c: Color) -> Array:
	return [roundi(clampf(c.r, 0, 1) * 255), roundi(clampf(c.g, 0, 1) * 255), roundi(clampf(c.b, 0, 1) * 255)]

# Appends one shape to found["shapes"] in image pixels, or counts it as skipped (rotated or stretched:
# the meter reads upright boxes only; such a shape still hides what it is drawn over).
static func _add(found: Dictionary, root: Window, item: CanvasItem, rect: Rect2, radii: Array, stroke: float, stroke_color: Color, name: String, xf: Transform2D, shown: Variant, shadow := 0.0) -> void:
	if not item.is_visible_in_tree():
		return
	var t := _to_image(item) * xf
	var shape := {"item": item, "t": t, "rect": rect, "box": null}
	found["shapes"].append(shape)
	if absf(t.x.y) > 0.001 or absf(t.y.x) > 0.001 or t.x.x <= 0 or absf(t.x.x - t.y.y) > 0.001 * t.x.x:
		found["skipped"] += 1
		return
	var k := t.x.x
	var at := t * rect.position
	var size := rect.size * k
	if size.x < MIN_SIZE or size.y < MIN_SIZE:
		return
	var seen := _clip(item, Rect2(Vector2.ZERO, Vector2(root.size)))  # the window, less what clipping parents cut off
	if not seen.intersects(Rect2(at, size)):
		return
	var most := 0.0
	var rr: Array = []
	for r: float in radii:
		rr.append(minf(r * k, 0.5 * minf(size.x, size.y)))
		most = maxf(most, rr.back())
	if not seen.grow(0.5).encloses(Rect2(at, size)):  # cut off in part: only the corners still whole are judged
		var points := [at, at + Vector2(size.x, 0), at + size, at + Vector2(0, size.y)]
		var inward := [Vector2(1, 1), Vector2(-1, 1), Vector2(-1, -1), Vector2(1, -1)]
		var whole: Array = shown.duplicate() if shown is Array else [true, true, true, true]
		for c in 4:
			var far: Vector2 = points[c] + inward[c] * (float(rr[c]) + 2.0)
			whole[c] = whole[c] and seen.grow(0.5).encloses(Rect2(points[c], Vector2.ZERO).expand(far).grow(2.0))
		if not whole.has(true):
			return
		shown = whole
	var tint := _tint(item)
	if stroke > 0 and stroke_color.a > 0 and most >= MIN_RADIUS and stroke * k < MIN_OUTLINE - 0.01:
		found["lint"].append("%s: its outline is %.2f device pixels wide; a rounded shape's outline needs %d" % [name, stroke * k, int(MIN_OUTLINE)])
	if most < MIN_RADIUS:
		return
	var box := {"name": name, "x": at.x, "y": at.y, "w": size.x, "h": size.y, "r": rr}
	if stroke > 0 and stroke_color.a > 0:
		var ink := stroke_color * Color(tint.r, tint.g, tint.b, 1.0)
		box["stroke"] = stroke * k
		box["strokeColor"] = _rgb(ink)
		if stroke_color.a < 0.999:
			box["strokeAlpha"] = stroke_color.a
			box["fill"] = null  # Godot draws a border beside the fill, not over it: it blends with what is behind the box
	if tint.a < 0.999:
		box["opacity"] = tint.a
	if shown is Array:
		box["shown"] = shown
	if shadow > 0:
		box["shadow"] = shadow * k
	shape["box"] = box

# The frame Godot draws around a dialog shown inside its parent's window (the theme's
# embedded_border): the window's rectangle grown by the style's margins, title bar included.
static func _window_frame(w: Window, root: Window, found: Dictionary) -> void:
	var name := "embedded_border" if w.has_focus() else "embedded_unfocused_border"
	var flat := w.get_theme_stylebox(name) as StyleBoxFlat
	var inside: CanvasItem = null
	for child in w.find_children("*", "CanvasItem", true, false):
		if (child as CanvasItem).is_visible_in_tree():
			inside = child
			break
	if flat == null or inside == null:
		return
	var outer := _view_to_image(w.get_parent().get_viewport())
	for line: String in lint_style(flat, outer.x.x):
		found["lint"].append("%s (%s): %s" % [w.get_path(), name, line])
	var rect := Rect2(Vector2(w.position), Vector2(w.size)).grow_individual(flat.expand_margin_left, flat.expand_margin_top, flat.expand_margin_right, flat.expand_margin_bottom)
	var radii := [flat.corner_radius_top_left, flat.corner_radius_top_right, flat.corner_radius_bottom_right, flat.corner_radius_bottom_left]
	var even := flat.border_width_left == flat.border_width_top and flat.border_width_left == flat.border_width_right and flat.border_width_left == flat.border_width_bottom
	_add(found, root, inside, rect, radii, float(flat.border_width_left) if even else 0.0, flat.border_color, "%s (%s)" % [w.get_path(), name], _to_image(inside).affine_inverse() * outer, null, flat.shadow_size if flat.shadow_color.a > 0 else 0.0)

# `within` cut down to what the item's clipping parents show of it (Control.clip_contents, as a
# scroll area or a cropped preview has), in image pixels.
static func _clip(item: CanvasItem, within: Rect2) -> Rect2:
	var node: Node = item
	while node != null and not (node is Window):
		if node is Control and (node as Control).clip_contents:
			var t := _to_image(node as Control)
			within = within.intersection(Rect2(t * Vector2.ZERO, (node as Control).size * t.get_scale()).abs())
		node = node.get_parent()
	return within

# Where each CanvasItem comes in drawing order (parents before children, siblings in order).
static func _order(node: Node, index: Dictionary) -> void:
	if node is CanvasItem:
		index[node.get_instance_id()] = index.size()
	for child in node.get_children(true):  # a dialog's own buttons and a scroll area's bars are internal children
		_order(child, index)

# Marks the corners that a shape drawn later lies over as not shown: they are not on screen to judge.
# So is a corner under a later shape's outline at the same place (a track's ground under its own
# outline). A later fill that only shares the corner's edge (a fill drawn over an outlined track)
# hides nothing here: its fringe is what the meter should see.
static func _hide_covered(found: Dictionary, root: Window) -> void:
	# an open dialog lies over what the main window draws
	var dialogs: Array = []
	for w in root.find_children("*", "Window", true, false):
		if (w as Window).visible and (w as Window).is_embedded():
			var outer := (w as Window).get_parent().get_viewport().get_final_transform()
			var k := outer.get_scale().x
			dialogs.append([w, Rect2(outer * Vector2((w as Window).position), Vector2((w as Window).size) * k).grow_individual(12 * k, 48 * k, 12 * k, 12 * k)])
	for shape: Dictionary in found["shapes"]:
		var boxed: Variant = shape["box"]
		if boxed == null:
			continue
		for d: Array in dialogs:
			if (shape["item"] as CanvasItem).get_viewport() == d[0] or (d[0] as Window).is_ancestor_of(shape["item"]):
				continue
			var keep: Array = boxed.get("shown", [true, true, true, true]).duplicate()
			var ends := [Vector2(boxed["x"], boxed["y"]), Vector2(boxed["x"] + boxed["w"], boxed["y"]), Vector2(boxed["x"] + boxed["w"], boxed["y"] + boxed["h"]), Vector2(boxed["x"], boxed["y"] + boxed["h"])]
			for c in 4:
				if (d[1] as Rect2).grow(float(boxed["r"][c]) + 2.0).has_point(ends[c]):
					keep[c] = false
			boxed["shown"] = keep
	var index := {}
	_order(root, index)
	var shapes: Array = found["shapes"]
	for i in shapes.size():
		var box: Variant = shapes[i]["box"]
		if box == null:
			continue
		var mine: int = index.get(shapes[i]["item"].get_instance_id(), 0)
		var shown: Array = box.get("shown", [true, true, true, true]).duplicate()
		var rr: Array = box["r"]
		var squares := [
			Rect2(box["x"], box["y"], rr[0], rr[0]), Rect2(box["x"] + box["w"] - rr[1], box["y"], rr[1], rr[1]),
			Rect2(box["x"] + box["w"] - rr[2], box["y"] + box["h"] - rr[2], rr[2], rr[2]), Rect2(box["x"], box["y"] + box["h"] - rr[3], rr[3], rr[3])]
		for j in shapes.size():
			var theirs: int = index.get(shapes[j]["item"].get_instance_id(), 0)
			if j == i or theirs < mine or (theirs == mine and j < i):
				continue
			var back: Transform2D = (shapes[j]["t"] as Transform2D).affine_inverse()
			var over: Rect2 = shapes[j]["rect"]
			var later: Variant = shapes[j]["box"]
			for c in 4:
				if not shown[c]:
					continue
				if later != null and later.get("stroke", 0.0) > 0:  # under that shape's outline, corner on corner
					var lr: float = later["r"][c]
					var theirs_at := [Vector2(later["x"], later["y"]), Vector2(later["x"] + later["w"], later["y"]), Vector2(later["x"] + later["w"], later["y"] + later["h"]), Vector2(later["x"], later["y"] + later["h"])]
					var mine_at := [Vector2(box["x"], box["y"]), Vector2(box["x"] + box["w"], box["y"]), Vector2(box["x"] + box["w"], box["y"] + box["h"]), Vector2(box["x"], box["y"] + box["h"])]
					if (theirs_at[c] as Vector2).distance_to(mine_at[c]) < 1.0 and absf(lr - rr[c]) < 1.5:
						shown[c] = false
						continue
				var sq: Rect2 = (squares[c] as Rect2).grow(2.0)
				var inside := true
				for corner: Vector2 in [sq.position, Vector2(sq.end.x, sq.position.y), sq.end, Vector2(sq.position.x, sq.end.y)]:
					if not over.has_point(back * corner):
						inside = false
						break
				if inside:
					shown[c] = false
		if shown.has(false):
			box["shown"] = shown

static func _site(stack: Array, style_files: Array) -> String:
	for frame: Dictionary in stack:
		var src := str(frame.get("source", ""))
		if src != "" and not style_files.has(src):
			return "%s:%d" % [src.trim_prefix("res://"), int(frame.get("line", 0))]
	return "a rounded shape"

static func _from_notes(notes: Array, root: Window, style_files: Array, found: Dictionary) -> void:
	# An item may have drawn more than once since the notes were cleared (a frame draws what was
	# asked before it and what its own processing asks): what is on screen is its last draw.
	var last := {}
	for i in notes.size():
		if notes[i].has("mark") and is_instance_valid(notes[i]["item"]):
			last[notes[i]["item"]] = i
	for i in notes.size():
		var n: Dictionary = notes[i]
		var item: Variant = n.get("item")
		if n.has("mark") or not is_instance_valid(item) or not (item is CanvasItem) or int(last.get(item, -1)) > i:
			continue
		var r: Variant = n.get("r", 0.0)
		var radii: Array = r if r is Array else [r, r, r, r]
		var name := str(n.get("name", ""))
		if name == "":
			name = _site(n.get("stack", []), style_files)
		found["sites"][name] = true
		_add(found, root, item, n["rect"], radii, float(n.get("stroke", 0.0)), n.get("stroke_color", Color.TRANSPARENT), name, n.get("xf", Transform2D.IDENTITY), n.get("shown"), float(n.get("shadow", 0.0)))

# The style boxes a Control is drawing now, by its class and state: [[theme name, StyleBox]].
static func _drawn_styles(c: Control) -> Array:
	var names: Array = []
	if c is BaseButton:
		match (c as BaseButton).get_draw_mode():
			BaseButton.DRAW_NORMAL: names = ["normal"]
			BaseButton.DRAW_PRESSED: names = ["pressed"]
			BaseButton.DRAW_HOVER: names = ["hover"]
			BaseButton.DRAW_DISABLED: names = ["disabled"]
			BaseButton.DRAW_HOVER_PRESSED: names = ["hover_pressed"]
		if c.has_focus():
			names.append("focus")
	elif c is LineEdit:
		names = ["normal" if (c as LineEdit).editable else "read_only"]
		if c.has_focus():
			names.append("focus")
	elif c is TextEdit:
		names = ["normal" if (c as TextEdit).editable else "read_only"]
		if c.has_focus():
			names.append("focus")
	elif c is ProgressBar:
		names = ["background"]
	elif c is Panel or c is PanelContainer or c is ScrollContainer or c is ItemList or c is Tree:
		names = ["panel"]
	elif c is RichTextLabel or c is Label:
		names = ["normal"]
	var out: Array = []
	for n: String in names:
		if c.has_theme_stylebox(n):
			out.append([n, c.get_theme_stylebox(n)])
	return out

## What is wrong with a StyleBoxFlat drawn at `k` device pixels per unit, as sentences ("" when fine).
static func lint_style(sb: StyleBoxFlat, k := 1.0) -> Array:
	var out: Array = []
	var radius := maxi(maxi(sb.corner_radius_top_left, sb.corner_radius_top_right), maxi(sb.corner_radius_bottom_left, sb.corner_radius_bottom_right))
	if radius * k < MIN_RADIUS:
		return out
	if not sb.anti_aliasing:
		out.append("anti_aliasing is off on a box with rounded corners")
	var widths := [sb.border_width_left, sb.border_width_top, sb.border_width_right, sb.border_width_bottom]
	for w: int in widths:
		if w > 0 and w * k < MIN_OUTLINE - 0.01 and sb.border_color.a > 0:
			out.append("its outline is %.2f device pixels wide; a rounded box's outline needs %d" % [w * k, int(MIN_OUTLINE)])
			break
	if sb.corner_detail < 4 or (radius * k > 12 and sb.corner_detail < 8):
		out.append("corner_detail %d is too few segments for a radius of %d pixels" % [sb.corner_detail, roundi(radius * k)])
	return out

static func _from_tree(node: Node, root: Window, found: Dictionary) -> void:
	if node is Window and not (node as Window).visible:
		return  # a closed dialog: its controls still say they are visible
	if node is Window and node != root and (node as Window).is_embedded() and not (node as Window).borderless:
		_window_frame(node as Window, root, found)
	if node is Control and (node as Control).is_visible_in_tree():
		var c := node as Control
		var k := _to_image(c).x.x
		var widths := {}
		for name: String in ThemeDB.get_default_theme().get_stylebox_list(c.get_class()):
			var sb := c.get_theme_stylebox(name)
			if sb is StyleBoxFlat:
				var flat := sb as StyleBoxFlat
				for line: String in lint_style(flat, k):
					found["lint"].append("%s (%s): %s" % [c.get_path(), name, line])
				if flat.border_width_left > 0 and flat.border_color.a > 0 and flat.corner_radius_top_left > 0:
					widths[name] = flat.border_width_left
		var seen: Array = []
		for name: String in widths:
			if not seen.has(widths[name]):
				seen.append(widths[name])
		if seen.size() > 1:
			found["lint"].append("%s: its outline changes width between states (%s); a state changes an outline's colour, never its width" % [c.get_path(), widths])
		for pair: Array in _drawn_styles(c):
			if pair[1] is StyleBoxFlat:
				var flat := pair[1] as StyleBoxFlat
				if not flat.draw_center and (flat.border_width_left == 0 or flat.border_color.a == 0):
					continue
				var rect := Rect2(Vector2.ZERO, c.size).grow_individual(flat.expand_margin_left, flat.expand_margin_top, flat.expand_margin_right, flat.expand_margin_bottom)
				var radii := [flat.corner_radius_top_left, flat.corner_radius_top_right, flat.corner_radius_bottom_right, flat.corner_radius_bottom_left]
				var stroke := float(flat.border_width_left) if flat.border_width_left == flat.border_width_top and flat.border_width_left == flat.border_width_right and flat.border_width_left == flat.border_width_bottom else 0.0
				_add(found, root, c, rect, radii, stroke, flat.border_color, "%s (%s)" % [c.get_path(), pair[0]], Transform2D.IDENTITY, null, flat.shadow_size if flat.shadow_color.a > 0 else 0.0)
	for child in node.get_children(true):
		_from_tree(child, root, found)
