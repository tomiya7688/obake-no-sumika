extends Sprite2D
## A reusable pixel shadow on the floor, independent of sprite rotation and AI.


# {"責務": "床の影を用意する", "処理": "体の大きさで絵を作り、ドットのまま描く設定にする",
#  "引数": {"display_size": "体の表示の大きさ"}, "戻り値": []}
func _init(display_size: Vector2 = Vector2(64, 64)) -> void:
	texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	centered = false
	resize(display_size)


# {"責務": "影を体の大きさに合わせる", "処理": "同じノードのまま絵と中心のずれを作り直す",
#  "引数": {"display_size": "体の表示の大きさ"}, "戻り値": []}
func resize(display_size: Vector2) -> void:
	var width := maxi(1, int(display_size.x * 0.58))
	var height := maxi(5, int(display_size.y * 0.08))
	var image := Image.create(width, height, false, Image.FORMAT_RGBA8)
	image.fill(Color.TRANSPARENT)
	# Fill rather than overlap translucent draw calls, matching the source pixels.
	image.fill_rect(Rect2i(floori(width / 6.0), 0, floori(width * 4 / 6.0), height), Color8(0, 0, 5, 46))
	image.fill_rect(Rect2i(0, floori(height / 3.0), width, maxi(2, floori(height / 3.0))), Color8(0, 0, 5, 34))
	texture = ImageTexture.create_from_image(image)
	offset = Vector2(-width * 0.5, 0)


func follow(base_position: Vector2, half_height: float) -> void:
	# GhostModel.position already includes the moving loop, but not hover bobbing.
	position = base_position + Vector2(0, half_height + 19)
