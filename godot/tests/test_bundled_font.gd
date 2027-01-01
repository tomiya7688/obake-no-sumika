extends SceneTree
## 同梱フォントが、.godot/ の取り込み結果なしで読めることを確かめる。

const UiFont = preload("res://scripts/ui_font.gd")
const EXPECTED_BYTES := 4669688


# {
#   "責務": "同梱フォントが FontFile として読めたかを終了コードで返す",
#   "処理": ["UiFont.get_font() を呼び、FontFile でデータが既定のサイズと一致するかを調べる", "結果を1行出して終了する"],
#   "引数": {},
#   "戻り値": []
# }
func _initialize() -> void:
	var font := UiFont.get_font()
	var ok := font is FontFile and (font as FontFile).data.size() == EXPECTED_BYTES
	print("BUNDLED_FONT ", font.get_class(), " ok=", ok)
	quit(0 if ok else 1)
