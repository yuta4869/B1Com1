<p align="center">
  <img src="b1_native/assets/icon_256x256.png" width="160" alt="B1-014 droid icon">
</p>

# B1Com1 — B1-014 Local Droid

B1バトルドロイドを思わせる、オリジナルの会話ドロイドをMac内で動かすネイティブアプリです。ブラウザ、有料API、クラウド会話サービスは使いません。

## 主な機能

- TkによるmacOSデスクトップUI
- Apple Silicon向けMLXモデルの直接実行
- Ollamaモデルへの明示的な切り替え
- `faster-whisper`によるローカル音声入力
- macOS `say`による音声応答
- 量産兵・新兵・小隊長の人格モード
- 思考、録音、文字起こし、読み上げに連動するドロイドアニメーション
- 会話履歴をファイルへ保存しないプライバシー設計

## 対応環境

- Apple Silicon Mac
- macOS 13以降
- Python 3.12以降（Tk対応ビルド）
- ローカルに保存したMLXモデル、またはOllama会話モデル

## セットアップ

```bash
git clone https://github.com/yuta4869/B1Com1.git
cd B1Com1

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

推奨モデルは `mlx-community/Qwen3-30B-A3B-Instruct-2507-4bit` です。`hf` コマンドが利用できる環境では次のようにローカルキャッシュへ取得できます。

```bash
hf download mlx-community/Qwen3-30B-A3B-Instruct-2507-4bit
```

軽量なOllamaモデルを使う場合は、Ollamaを起動してモデルを用意します。

```bash
ollama pull qwen2.5:3b
```

モデル本体はサイズが大きいため、このリポジトリには含まれません。

## 起動

ソースから直接起動：

```bash
./run.command
```

macOSアプリを生成して起動：

```bash
./b1_native/build_app.sh
open B1-014.app
```

## 認識するモデル

| モデル | バックエンド | 用途 |
|---|---|---|
| Qwen3 30B-A3B Instruct 2507 4bit | MLX | 推奨。品質と速度の両立 |
| Qwen2.5 72B Instruct 4bit | MLX | 最大品質・重い |
| Qwen2.5 32B Instruct 4bit | MLX | 高品質 |
| qwen2.5:32b | Ollama | 安定した高品質 |
| qwen2.5:3b | Ollama | 高速・軽量 |
| llama3.2:3b / 1b | Ollama | 軽量代替 |

アプリはローカルのHugging FaceキャッシュとOllama一覧を調べ、実際に存在するモデルだけを表示します。MLXモデルは選択後の最初の発話時に読み込み、切り替え時には前の大型モデルを解放します。

## テスト

```bash
python -m unittest discover -s b1_native/tests -v
python b1_native/app.py --smoke-test
```

詳しいモデル・音声・ビルド情報は [`b1_native/README.md`](b1_native/README.md) を参照してください。

## 注意

このプロジェクトは特定作品の公式製品・公式キャラクターではありません。レトロSFの量産型ドロイドから着想した独自デザインです。
