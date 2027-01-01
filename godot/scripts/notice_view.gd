extends Node2D
## 画面左上に数秒だけ出す小さな表示。入力を受けず、シミュレーションも変えない。

const FONT_SIZE := 14
const SECONDS := 4.0
var font := SystemFont.new()
var style := StyleBoxFlat.new()
var message: String = ""
var remaining: float = 0.0


# {"責務": "表示の見た目を用意する",
#  "処理": "name_view.gd と同じフォントと背景にし、吹き出しより上の層に隠した状態で置く",
#  "引数": [], "戻り値": []}
func _init() -> void:
	# フォントの指定はここ1か所。共通化する時はこの行だけ差し替える。
	font.font_names = PackedStringArray(["Yu Gothic", "Meiryo", "Noto Sans CJK JP"])
	style.bg_color = Color8(17, 20, 29)
	style.border_color = Color8(105, 111, 120)
	style.set_border_width_all(1)
	position = Vector2(12, 12)
	z_index = 110
	visible = false


# {"責務": "文を数秒だけ表示する",
#  "処理": "文と残り時間を入れ替えて描き直す",
#  "引数": {"text": "表示する文"}, "戻り値": []}
func show_message(text: String) -> void:
	message = text
	remaining = SECONDS
	visible = true
	queue_redraw()


# {"責務": "会話の読み直しに成功したことを表示する",
#  "処理": "実行できる会話の件数を添えて show_message を呼ぶ。端末にも件数を出す",
#  "引数": {"count": "実行できる会話の件数"}, "戻り値": []}
func show_reloaded(count: int) -> void:
	print("CONVERSATION_RELOADED runnable=", count)
	show_message("会話を読み込み直しました（%d件）" % count)


# {"責務": "表示時間が過ぎたら隠す",
#  "処理": "残り時間を経過秒だけ減らす",
#  "引数": {"delta": "経過秒"}, "戻り値": []}
func _process(delta: float) -> void:
	if not visible:
		return
	remaining -= delta
	if remaining <= 0:
		visible = false


# {"責務": "表示を描く", "処理": "背景の枠と文を描く", "引数": [], "戻り値": []}
func _draw() -> void:
	var size := Vector2(font.get_string_size(message, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_SIZE).x + 12, font.get_height(FONT_SIZE) + 6)
	draw_style_box(style, Rect2(Vector2.ZERO, size))
	draw_string(font, Vector2(6, 3 + font.get_ascent(FONT_SIZE)), message, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_SIZE, Color8(235, 236, 229))
