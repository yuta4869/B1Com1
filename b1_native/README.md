# B1-014 ネイティブ会話アプリ

ブラウザやWebサーバーを使わない、macOS用の会話アプリです。ビルド後、Finderで `B1-014.app` をダブルクリックして起動します。

## 標準モデル

標準は、このMacに保存済みの `Qwen3-30B-A3B-Instruct-2507-4bit` です。

- 追加ダウンロードなし
- MLXでApple Silicon GPUを使用
- 実測モデル読込 約1.5秒
- 実測生成 約89〜95 token/s
- 約30Bの総パラメータ、推論時は約3Bを使うMoE構成

アプリ右上から次のモデルを明示的に切り替えられます。

| 表示 | バックエンド | ローカル容量 | 用途 |
|---|---|---:|---|
| Qwen3 30B-A3B | MLX | 約16GB | 標準。品質と速度の両立 |
| Qwen2.5 72B | MLX | 約38GB | 難しい質問向け。重い |
| Qwen2.5 32B | MLX / Ollama | 約17〜19GB | 安定した高品質 |
| Qwen2.5 3B | Ollama | 約1.9GB | 軽さと速度優先 |

MLXモデルは選択後、最初の発話時だけ読み込みます。複数の大型モデルを同時には保持せず、切り替え時に前のMLXモデルを解放します。

## 音声

- 「録音」を押して話し、もう一度押すと `faster-whisper small` がMac内で文字起こしします。
- 返答はmacOSの日本語音声で読み上げます。
- 録音、文字起こし、生成、読み上げの各状態をドロイドの色とアニメーションで表示します。

会話履歴は現在のセッションのメモリ上だけに置き、ファイルへ保存しません。保存するのは選択モデル、性格、読み上げ設定だけです。

## 再ビルド

```bash
cd B1Com1
./b1_native/build_app.sh
```

この `.app` は現在のプロジェクトと `.venv` を参照する、このMac専用の薄いアプリバンドルです。アドホック署名済みですが、他のMacへ配布する場合はPython環境の同梱、Developer ID署名、公証が別途必要です。

## 診断

```bash
cd B1Com1
HF_HUB_OFFLINE=1 .venv/bin/python b1_native/app.py --diagnose
HF_HUB_OFFLINE=1 .venv/bin/python b1_native/app.py --smoke-test
```
