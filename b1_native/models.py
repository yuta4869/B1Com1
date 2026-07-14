"""Typed local-model registry and background generation worker for B1-014."""
from __future__ import annotations

from dataclasses import dataclass
import gc
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import time
from typing import Any, Optional

import requests


OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
HF_CACHE = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"


@dataclass(frozen=True)
class ModelSpec:
    key: str
    label: str
    backend: str
    model_id: str
    path: str = ""
    size_gb: float = 0.0
    detail: str = ""
    badge: str = ""


MLX_KNOWN = (
    {
        "key": "mlx:qwen3-30b-a3b",
        "label": "Qwen3 30B-A3B（推奨・高性能）",
        "repo": "mlx-community/Qwen3-30B-A3B-Instruct-2507-4bit",
        "slug": "models--mlx-community--Qwen3-30B-A3B-Instruct-2507-4bit",
        "size": 16.0,
        "detail": "新しいMoEモデル。高品質ながら非常に高速。このMacで約95 token/s。",
        "badge": "RECOMMENDED",
    },
    {
        "key": "mlx:qwen2.5-72b",
        "label": "Qwen2.5 72B（最大品質・重い）",
        "repo": "mlx-community/Qwen2.5-72B-Instruct-4bit",
        "slug": "models--mlx-community--Qwen2.5-72B-Instruct-4bit",
        "size": 38.0,
        "detail": "72Bの高品質モデル。約38GBを使うため、応答開始と生成は遅め。",
        "badge": "MAX QUALITY",
    },
    {
        "key": "mlx:qwen2.5-32b",
        "label": "Qwen2.5 32B（MLX・高品質）",
        "repo": "mlx-community/Qwen2.5-32B-Instruct-4bit",
        "slug": "models--mlx-community--Qwen2.5-32B-Instruct-4bit",
        "size": 17.0,
        "detail": "安定した32BモデルをApple Silicon向けMLXで実行。",
        "badge": "QUALITY",
    },
)


OLLAMA_LABELS = {
    "qwen2.5:32b": ("Qwen2.5 32B（Ollama・安定）", "高品質で安定したOllama版。", "QUALITY"),
    "qwen2.5:3b": ("Qwen2.5 3B（高速・軽量）", "最も軽い会話モデル。速度優先。", "FAST"),
    "llama3.2:3b": ("Llama 3.2 3B（軽量）", "英語寄りの軽量モデル。", "FAST"),
    "llama3.2:1b": ("Llama 3.2 1B（最軽量）", "品質より省メモリを優先。", "LIGHT"),
}


def _snapshot_for(slug: str) -> Optional[Path]:
    root = HF_CACHE / slug / "snapshots"
    if not root.is_dir():
        return None
    candidates = [path for path in root.iterdir() if path.is_dir()]
    candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    for path in candidates:
        if (path / "config.json").exists() and (path / "tokenizer_config.json").exists():
            shards = list(path.glob("*.safetensors"))
            if shards:
                return path
    return None


def ollama_models(timeout: float = 1.5) -> dict[str, dict[str, Any]]:
    try:
        response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=timeout)
        response.raise_for_status()
    except requests.RequestException:
        return {}
    result = {}
    for raw in response.json().get("models", []):
        name = str(raw.get("name") or "")
        lower = name.lower()
        if not name or any(token in lower for token in ("embed", "nomic", "moondream", "llava")):
            continue
        result[name] = raw
    return result


def discover_models() -> list[ModelSpec]:
    """Return only models that are completely available on this machine."""
    found: list[ModelSpec] = []
    for entry in MLX_KNOWN:
        snapshot = _snapshot_for(entry["slug"])
        if snapshot:
            found.append(
                ModelSpec(
                    key=entry["key"],
                    label=entry["label"],
                    backend="mlx",
                    model_id=entry["repo"],
                    path=str(snapshot),
                    size_gb=float(entry["size"]),
                    detail=entry["detail"],
                    badge=entry["badge"],
                )
            )

    installed = ollama_models()
    for name in ("qwen2.5:32b", "qwen2.5:3b", "llama3.2:3b", "llama3.2:1b"):
        if name not in installed:
            continue
        raw = installed[name]
        size = float(raw.get("size") or 0) / (1024**3)
        label, detail, badge = OLLAMA_LABELS[name]
        found.append(
            ModelSpec(
                key=f"ollama:{name}",
                label=label,
                backend="ollama",
                model_id=name,
                size_gb=size,
                detail=detail,
                badge=badge,
            )
        )
    return found


def preferred_model(models: list[ModelSpec]) -> Optional[ModelSpec]:
    for key in ("mlx:qwen3-30b-a3b", "ollama:qwen2.5:32b", "mlx:qwen2.5-32b", "ollama:qwen2.5:3b"):
        for model in models:
            if model.key == key:
                return model
    return models[0] if models else None


class GenerationWorker(threading.Thread):
    """Own all heavy model work; the Tk thread only consumes event tuples."""

    def __init__(self, event_queue: queue.Queue):
        super().__init__(daemon=True, name="B1GenerationWorker")
        self.event_queue = event_queue
        self.request_queue: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.shutdown_event = threading.Event()
        self.busy = False
        self._mlx_key = ""
        self._mlx_model: Any = None
        self._mlx_tokenizer: Any = None
        self._ollama_process: Optional[subprocess.Popen] = None

    def submit(self, spec: ModelSpec, messages: list[dict[str, str]]) -> None:
        if self.busy:
            raise RuntimeError("generation already in progress")
        self.cancel_event.clear()
        self.busy = True
        self.request_queue.put((spec, messages))

    def cancel(self) -> None:
        self.cancel_event.set()

    def shutdown(self) -> None:
        self.cancel_event.set()
        self.shutdown_event.set()
        self.request_queue.put(None)

    def run(self) -> None:
        while not self.shutdown_event.is_set():
            item = self.request_queue.get()
            if item is None:
                break
            spec, messages = item
            try:
                if spec.backend == "mlx":
                    self._run_mlx(spec, messages)
                else:
                    self._run_ollama(spec, messages)
            except Exception as exc:
                self.event_queue.put(("error", f"{type(exc).__name__}: {exc}"))
            finally:
                self.busy = False
        self._stop_owned_ollama()

    def _emit(self, kind: str, payload: Any = None) -> None:
        self.event_queue.put((kind, payload))

    def _clear_mlx(self) -> None:
        if self._mlx_model is None and self._mlx_tokenizer is None:
            return
        self._mlx_model = None
        self._mlx_tokenizer = None
        self._mlx_key = ""
        gc.collect()
        try:
            import mlx.core as mx

            mx.clear_cache()
        except Exception:
            pass

    def _ensure_mlx(self, spec: ModelSpec) -> float:
        if self._mlx_key == spec.key and self._mlx_model is not None:
            return 0.0
        self._emit("model_loading", {"label": spec.label, "size": spec.size_gb})
        self._clear_mlx()
        if not spec.path or not Path(spec.path).exists():
            raise FileNotFoundError(f"ローカルモデルが見つかりません: {spec.model_id}")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        from mlx_lm import load

        started = time.perf_counter()
        self._mlx_model, self._mlx_tokenizer = load(spec.path)
        elapsed = time.perf_counter() - started
        self._mlx_key = spec.key
        self._emit("model_ready", {"label": spec.label, "seconds": elapsed})
        return elapsed

    def _run_mlx(self, spec: ModelSpec, messages: list[dict[str, str]]) -> None:
        self._ensure_mlx(spec)
        if self.cancel_event.is_set():
            self._emit("done", {"cancelled": True, "model": spec.label})
            return
        from mlx_lm import stream_generate
        from mlx_lm.sample_utils import make_sampler

        prompt = self._mlx_tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )
        sampler = make_sampler(temp=0.68, top_p=0.9, min_p=0.04)
        started = time.perf_counter()
        last_response = None
        output_chars = 0
        for response in stream_generate(
            self._mlx_model,
            self._mlx_tokenizer,
            prompt,
            max_tokens=360,
            sampler=sampler,
        ):
            if self.cancel_event.is_set():
                break
            token = response.text
            last_response = response
            if token:
                output_chars += len(token)
                self._emit("token", token)
        elapsed = time.perf_counter() - started
        self._emit(
            "done",
            {
                "cancelled": self.cancel_event.is_set(),
                "model": spec.label,
                "seconds": elapsed,
                "tokensPerSecond": float(getattr(last_response, "generation_tps", 0.0) or 0.0),
                "characters": output_chars,
            },
        )

    def _ensure_ollama(self) -> None:
        try:
            response = requests.get(f"{OLLAMA_URL}/api/version", timeout=1.0)
            response.raise_for_status()
            return
        except requests.RequestException:
            pass
        executable = shutil.which("ollama")
        if not executable:
            raise RuntimeError("Ollamaが見つかりません")
        self._emit("model_loading", {"label": "Ollama", "size": 0})
        self._ollama_process = subprocess.Popen(
            [executable, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(40):
            try:
                response = requests.get(f"{OLLAMA_URL}/api/version", timeout=0.4)
                if response.ok:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.1)
        raise RuntimeError("Ollamaを起動できませんでした")

    def _run_ollama(self, spec: ModelSpec, messages: list[dict[str, str]]) -> None:
        if self._mlx_model is not None:
            self._emit("model_unloading", "MLXメモリを解放中…")
            self._clear_mlx()
        self._ensure_ollama()
        self._emit("model_ready", {"label": spec.label, "seconds": 0.0})
        payload = {
            "model": spec.model_id,
            "messages": messages,
            "stream": True,
            "keep_alive": "10m",
            "options": {
                "temperature": 0.68,
                "num_ctx": 8192,
                "num_predict": 360,
                "repeat_penalty": 1.08,
            },
        }
        started = time.perf_counter()
        output_chars = 0
        eval_count = 0
        eval_duration = 0
        with requests.post(
            f"{OLLAMA_URL}/api/chat",
            json=payload,
            stream=True,
            timeout=(5, 600),
        ) as response:
            response.raise_for_status()
            for raw in response.iter_lines():
                if self.cancel_event.is_set():
                    response.close()
                    break
                if not raw:
                    continue
                obj = json.loads(raw)
                if obj.get("error"):
                    raise RuntimeError(str(obj["error"]))
                token = str((obj.get("message") or {}).get("content") or "")
                if token:
                    output_chars += len(token)
                    self._emit("token", token)
                if obj.get("done"):
                    eval_count = int(obj.get("eval_count") or 0)
                    eval_duration = int(obj.get("eval_duration") or 0)
                    break
        elapsed = time.perf_counter() - started
        tps = eval_count / (eval_duration / 1_000_000_000) if eval_duration else 0.0
        self._emit(
            "done",
            {
                "cancelled": self.cancel_event.is_set(),
                "model": spec.label,
                "seconds": elapsed,
                "tokensPerSecond": tps,
                "characters": output_chars,
            },
        )

    def _stop_owned_ollama(self) -> None:
        if self._ollama_process is not None and self._ollama_process.poll() is None:
            self._ollama_process.terminate()
            try:
                self._ollama_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._ollama_process.kill()
        self._ollama_process = None
