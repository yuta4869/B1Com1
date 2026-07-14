from __future__ import annotations

import sys
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from b1_native.app import PERSONAS, SYSTEM_PROMPT, scripted_character_reply
from b1_native.models import discover_models, preferred_model
from b1_native.voice_io import clean_for_speech


class ModelInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = discover_models()

    def test_qwen3_is_present_and_preferred(self):
        if not any(model.key == "mlx:qwen3-30b-a3b" for model in self.models):
            self.skipTest("Qwen3 MLX cache is not installed on this machine")
        selected = preferred_model(self.models)
        self.assertIsNotNone(selected)
        self.assertEqual(selected.key, "mlx:qwen3-30b-a3b")
        self.assertTrue(Path(selected.path).exists())

    def test_quality_tiers_are_available(self):
        keys = {model.key for model in self.models}
        expected = {"mlx:qwen2.5-72b", "ollama:qwen2.5:32b", "ollama:qwen2.5:3b"}
        if not expected.issubset(keys):
            self.skipTest("all local quality tiers are not installed on this machine")
        self.assertIn("mlx:qwen2.5-72b", keys)
        self.assertIn("ollama:qwen2.5:32b", keys)
        self.assertIn("ollama:qwen2.5:3b", keys)

    def test_all_mlx_paths_are_local_snapshots(self):
        for model in self.models:
            if model.backend == "mlx":
                self.assertIn("/snapshots/", model.path)
                self.assertTrue((Path(model.path) / "config.json").exists())


class CharacterTests(unittest.TestCase):
    def test_prompt_is_honest_about_disconnected_body(self):
        prompt = SYSTEM_PROMPT.format(persona=PERSONAS["量産兵"])
        self.assertIn("実際には動かせない", prompt)
        self.assertIn("カメラや実機の腕は接続されていない", prompt)

    def test_joke_prompt_returns_character_line(self):
        reply = scripted_character_reply("ドロイドらしい冗談をひとつ", "量産兵")
        self.assertTrue(reply)
        self.assertEqual(scripted_character_reply("今日の予定を整理して", "量産兵"), "")

    def test_tts_cleaner_removes_markup(self):
        cleaned = clean_for_speech("**了解**。`code`\n```python\nprint(1)\n```")
        self.assertEqual(cleaned, "了解。code")


if __name__ == "__main__":
    unittest.main()
