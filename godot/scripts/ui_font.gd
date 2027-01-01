extends RefCounted
## 吹き出しと名前で使う日本語フォントを1つにまとめる。
## 同梱の BIZ UDPGothic を主にし、同梱に無い文字だけ OS の日本語書体へ回す。
## 取り込み（.import）に頼らず、res:// の TTF を実行時に読む。.godot/ が無い取得直後の checkout でも動く。

const BUNDLED_PATH := "res://fonts/BIZUDPGothic-Regular.ttf"
const SYSTEM_FALLBACK_NAMES := ["Yu Gothic", "Meiryo", "Noto Sans CJK JP"]
static var _font: Font = null


# {
#   "責務": "吹き出しと名前の描画に使う Font を1つだけ用意して返す",
#   "処理": ["初回だけ同梱 TTF を読んで FontFile にし、取り込み時と同じ描画設定と OS 書体の予備を付ける", "TTF が読めない時は push_error を出し、OS 書体だけで続行する"],
#   "引数": {},
#   "戻り値": "同梱フォントを主、OS書体を予備にした Font（読めない時は OS 書体）"
# }
static func get_font() -> Font:
	if _font == null:
		var system := SystemFont.new()
		system.font_names = PackedStringArray(SYSTEM_FALLBACK_NAMES)
		_font = system
		var bytes := FileAccess.get_file_as_bytes(BUNDLED_PATH)
		if bytes.is_empty():
			push_error("同梱フォントを読めませんでした（OS の日本語書体で続行します）: " + BUNDLED_PATH)
		else:
			_font = _bundled_font(bytes, system)
	return _font


# {
#   "責務": "読み込んだ TTF から、取り込み時と同じ設定の FontFile を作る",
#   "処理": ["data に TTF の中身を入れ、取り込み設定（アンチエイリアス・ヒンティング等）を既定値と同じ値にする", "予備の書体を fallbacks に置く"],
#   "引数": {"bytes": "TTF ファイルの中身", "system": "予備に使う OS 書体"},
#   "戻り値": "同梱フォントの FontFile"
# }
static func _bundled_font(bytes: PackedByteArray, system: Font) -> FontFile:
	var bundled := FontFile.new()
	bundled.data = bytes
	# 取り込み時の設定（godot/fonts/*.ttf.import の既定値）と同じ値にして、見た目を変えない。
	bundled.antialiasing = TextServer.FONT_ANTIALIASING_GRAY
	bundled.generate_mipmaps = false
	bundled.disable_embedded_bitmaps = true
	bundled.multichannel_signed_distance_field = false
	bundled.allow_system_fallback = true
	bundled.force_autohinter = false
	bundled.modulate_color_glyphs = false
	bundled.hinting = TextServer.HINTING_LIGHT
	bundled.subpixel_positioning = TextServer.SUBPIXEL_POSITIONING_AUTO
	bundled.keep_rounding_remainders = true
	bundled.oversampling = 0.0
	var fallbacks: Array[Font] = [system]
	bundled.fallbacks = fallbacks
	return bundled
