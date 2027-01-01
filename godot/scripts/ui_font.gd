extends RefCounted
## 吹き出しと名前で使う日本語フォントを1つにまとめる。
## 同梱の BIZ UDPGothic を主にし、同梱に無い文字だけ OS の日本語書体へ回す。

const BUNDLED := preload("res://fonts/BIZUDPGothic-Regular.ttf")
static var _font: Font = null


# {
#   "責務": "吹き出しと名前の描画に使う Font を1つだけ用意して返す",
#   "処理": ["初回だけ同梱 TTF の fallbacks に OS の日本語書体（SystemFont）を置き、以後は同じ Font を返す"],
#   "引数": {},
#   "戻り値": "同梱フォントを主、OS書体を予備にした Font"
# }
static func get_font() -> Font:
	if _font == null:
		var system := SystemFont.new()
		system.font_names = PackedStringArray(["Yu Gothic", "Meiryo", "Noto Sans CJK JP"])
		var fallbacks: Array[Font] = [system]
		# 定数そのものへは代入できないため、同じ参照を変数に受けてから予備を付ける。
		var bundled: FontFile = BUNDLED
		bundled.fallbacks = fallbacks
		_font = bundled
	return _font
