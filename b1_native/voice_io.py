"""Local push-to-talk input and macOS speech output for the native app."""
from __future__ import annotations

import re
import subprocess
import threading
from typing import Any, Callable, Optional

import numpy as np


class PushToTalkRecorder:
    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self._stream: Any = None
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self.recording:
            return
        import sounddevice as sd

        self._chunks = []

        def callback(indata, _frames, _time_info, status):
            if status:
                # PortAudio status is diagnostic only; captured audio is still usable.
                pass
            mono = indata[:, 0] if indata.ndim > 1 else indata
            with self._lock:
                self._chunks.append(mono.astype(np.float32, copy=True))

        stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=2048,
            callback=callback,
        )
        stream.start()
        self._stream = stream

    def stop(self) -> np.ndarray:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
        with self._lock:
            chunks = self._chunks
            self._chunks = []
        if not chunks:
            return np.empty(0, dtype=np.float32)
        return np.concatenate(chunks).astype(np.float32, copy=False)

    def cancel(self) -> None:
        self.stop()


class WhisperTranscriber:
    def __init__(self, model_name: str = "small"):
        self.model_name = model_name
        self._model: Any = None
        self._lock = threading.Lock()

    def transcribe(
        self,
        audio: np.ndarray,
        *,
        on_loading: Optional[Callable[[], None]] = None,
    ) -> str:
        if audio.size < 1600:
            return ""
        with self._lock:
            if self._model is None:
                if on_loading:
                    on_loading()
                from faster_whisper import WhisperModel

                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            segments, _info = self._model.transcribe(
                audio,
                language="ja",
                beam_size=3,
                vad_filter=True,
            )
            return "".join(segment.text for segment in segments).strip()


def available_japanese_voices() -> list[str]:
    try:
        output = subprocess.run(
            ["/usr/bin/say", "-v", "?"],
            capture_output=True,
            text=True,
            timeout=4,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    voices = []
    for line in output.splitlines():
        if "ja_JP" not in line:
            continue
        # Voice name occupies the text before the locale column.
        match = re.match(r"^(.*?)\s+ja_JP\s+#", line)
        if match:
            voices.append(match.group(1).strip())
    preferred = ["Reed (Japanese (Japan))", "Rocko (Japanese (Japan))", "Kyoko"]
    ordered = [voice for voice in preferred if voice in voices]
    ordered.extend(voice for voice in voices if voice not in ordered)
    return ordered


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"[*_#>]", "", text)
    text = re.sub(r"\[[A-Z_]+:.*?\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


class MacSpeech:
    def __init__(self, event_callback: Callable[[str, Any], None], voice: str = ""):
        voices = available_japanese_voices()
        self.voice = voice if voice in voices else (voices[0] if voices else "Kyoko")
        self.event_callback = event_callback
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()

    @property
    def speaking(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def speak(self, text: str) -> None:
        cleaned = clean_for_speech(text)
        if not cleaned:
            return
        self.stop()
        try:
            process = subprocess.Popen(
                ["/usr/bin/say", "-v", self.voice, "-r", "225", cleaned],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            self.event_callback("tts_error", str(exc))
            return
        with self._lock:
            self._process = process
        self.event_callback("tts_started", self.voice)
        threading.Thread(target=self._watch, args=(process,), daemon=True).start()

    def _watch(self, process: subprocess.Popen) -> None:
        process.wait()
        with self._lock:
            if self._process is not process:
                return
            self._process = None
        self.event_callback("tts_done", None)

    def stop(self) -> None:
        with self._lock:
            process = self._process
            self._process = None
        if process is not None and process.poll() is None:
            process.terminate()
