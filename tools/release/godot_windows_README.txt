おばけの住処 Godot版（Windows x86_64）

起動:
  ZIP を展開して、ObakeNoSumika.exe をダブルクリックします。
  Python や Godot のインストールは要りません。
  同じフォルダーの ObakeNoSumika.pck、JSON、assets / objects を使うので、
  EXE だけを別の場所へ移さないでください。

操作:
  左クリック: 集合  右ボタン: 光
  F11 / Alt+Enter: 全画面  Esc: 終了

Windows の警告について:
  この EXE はコード署名をしていません。そのため、初回の起動で
  「Windows によって PC が保護されました」（SmartScreen）の警告が出ることがあります。
  入手元を確かめたうえで、「詳細情報」→「実行」で起動できます。
  入手元が分からないファイルは実行しないでください。

確認:
  zip に添えた SHA256SUMS-windows の値と、次のコマンドの結果を比べられます。
  certutil -hashfile <zip> SHA256

同梱フォント:
  BIZ UDPGothic（SIL Open Font License 1.1）。フォントは実行ファイルと同じ名前の .pck（実行ファイルと同じフォルダー）の中に入っています。
  ライセンス本文は、zip 内の godot/fonts/OFL.txt です。

作者: Tomiya
