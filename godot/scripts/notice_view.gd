extends Node2D
## 画面左上に数秒だけ出す小さな表示。入力を受けず、シミュレーションも変えない。

const FONT_SIZE := 14
const UiFont = preload("res://scripts/ui_font.gd")
const SECONDS := 4.0
const MAX_WIDTH := 936.0 # 枠の最大幅。左右に12pxずつ残す
const BREAK_FLAGS := TextServer.BREAK_MANDATORY | TextServer.BREAK_WORD_BOUND | TextServer.BREAK_ADAPTIVE
var font: Font = UiFont.get_font()
var style := StyleBoxFlat.new()
var message: String = ""
var remaining: float = 0.0


# {"責務": "表示の見た目を用意する",
#  "処理": "name_view.gd と同じフォントと背景にし、吹き出しより上の層に隠した状態で置く",
#  "引数": [], "戻り値": []}
func _init() -> void:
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


# {"責務": "表示時間が過ぎたら隠す",
#  "処理": "残り時間を経過秒だけ減らす",
#  "引数": {"delta": "経過秒"}, "戻り値": []}
func _process(delta: float) -> void:
	if not visible:
		return
	remaining -= delta
	if remaining <= 0:
		visible = false


# {"責務": "今の文を入れる枠の大きさを返す",
#  "処理": "1行で画面内に収まる文は文の幅に合わせる。長い文は最大幅で折り返し、行数に合わせた高さにする",
#  "引数": [], "戻り値": ["枠の大きさ"]}
func box_size() -> Vector2:
	var line := font.get_string_size(message, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_SIZE)
	if line.x + 12 <= MAX_WIDTH:
		return Vector2(line.x + 12, font.get_height(FONT_SIZE) + 6)
	var text := font.get_multiline_string_size(message, HORIZONTAL_ALIGNMENT_LEFT, MAX_WIDTH - 12, FONT_SIZE, -1, BREAK_FLAGS)
	# 1行目の基準線は font の高さで置くので、行の高さとの差を足して下が欠けないようにする。
	return Vector2(MAX_WIDTH, text.y + font.get_height(FONT_SIZE) - line.y + 6)


# {"責務": "表示を描く", "処理": "背景の枠と文を描く。長い文は折り返して描く", "引数": [], "戻り値": []}
func _draw() -> void:
	var size := box_size()
	draw_style_box(style, Rect2(Vector2.ZERO, size))
	var origin := Vector2(6, 3 + font.get_ascent(FONT_SIZE))
	if size.x < MAX_WIDTH:
		draw_string(font, origin, message, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_SIZE, Color8(235, 236, 229))
	else:
		draw_multiline_string(font, origin, message, HORIZONTAL_ALIGNMENT_LEFT, MAX_WIDTH - 12, FONT_SIZE, -1, Color8(235, 236, 229), BREAK_FLAGS)
