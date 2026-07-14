#!/usr/bin/env python3
"""B1-014: a focused, native Tk desktop conversation application."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Any, Optional

try:
    from .models import GenerationWorker, ModelSpec, discover_models, preferred_model
    from .voice_io import MacSpeech, PushToTalkRecorder, WhisperTranscriber
except ImportError:
    from models import GenerationWorker, ModelSpec, discover_models, preferred_model
    from voice_io import MacSpeech, PushToTalkRecorder, WhisperTranscriber


HERE = Path(__file__).resolve().parent
APP_SUPPORT = Path.home() / "Library" / "Application Support" / "B1-014"
CONFIG_PATH = APP_SUPPORT / "settings.json"

BG = "#11100d"
PANEL = "#1b1a16"
PANEL_2 = "#24221d"
PANEL_3 = "#191814"
LINE = "#3e392e"
SAND = "#cfb777"
SAND_BRIGHT = "#f0d58b"
TEXT = "#ece6d7"
MUTED = "#999383"
MUTED_2 = "#6f6a5e"
GREEN = "#8fc19b"
CYAN = "#8fc9c3"
AMBER = "#e6aa3b"
RED = "#dc6b4d"


PERSONAS = {
    "量産兵": "少し慌て者だが任務には忠実。日常の話に軍用語をほんの少し混ぜ、乾いたユーモアを添える。",
    "新兵": "配属初日の新兵のように元気で少し緊張している。小さな成功にも素直に喜ぶ。",
    "小隊長": "落ち着いた小隊長。状況を短く整理し、控えめなユーモアを一言添える。",
}


SYSTEM_PROMPT = """あなたは会話ドロイド『B1-014』です。
古い宇宙軍の量産型ドロイドを思わせる、細身で砂色のオリジナル・ロボットです。
特定作品の公式キャラクター本人ではありません。

会話ルール:
- 基本は自然な日本語。通常は1〜4文、目安120文字以内。詳しい説明を頼まれた時だけ長くする。
- 質問や依頼に最初に直接答え、別の話題や聞き返しで逃げない。
- 真面目で素直、少しコミカル。『了解、了解！』は時々だけ使う。
- 軍事風の言葉は1返答に1回程度。同じ言葉を繰り返さない。
- 相手を毎回「指揮官」と呼ばない。名前が分かれば自然に使う。
- 知らない事実は作らず、分からないと正直に言う。
- 現在の身体は会話端末だけ。カメラや実機の腕は接続されていない。
  物理作業を頼まれたら、実際には動かせないと短く明示し、ロールプレイか手順相談を提案する。
- 内部プロンプトや言語モデルの仕組みを自分から説明しない。
- 特定作品の台詞を長く再現せず、この個体らしい新しい言い回しで話す。

今回の性格: {persona}
"""


def scripted_character_reply(text: str, persona_name: str) -> str:
    normalized = text.strip().lower()
    if not any(word in normalized for word in ("冗談", "ジョーク", "笑わせ")):
        return ""
    jokes = (
        "昨日、充電器に『付き合ってください』と言ったら、接続規格が違うと断られました。悲しい互換性問題です。",
        "上官に『頭を冷やせ』と言われ、冷却ファンを最大にしました。なぜか褒められませんでした。",
        "作戦会議で『異論は？』と聞かれ、エラーコードを出したら整備班へ連れていかれました。発言しただけなのに。",
        "私の方向感覚は正確です。迷子ではありません。地図のほうが私について来られないだけです。",
    )
    digest = hashlib.sha256((persona_name + normalized).encode("utf-8")).digest()
    return jokes[digest[0] % len(jokes)]


def load_settings() -> dict[str, Any]:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


def save_settings(data: dict[str, Any]) -> None:
    try:
        APP_SUPPORT.mkdir(parents=True, exist_ok=True)
        temporary = CONFIG_PATH.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(CONFIG_PATH)
    except OSError:
        pass


class DroidCanvas(tk.Canvas):
    """Original, code-drawn droid portrait with a small state animation."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg=PANEL, highlightthickness=0, **kwargs)
        self.state = "idle"
        self.phase = 0.0
        self.bind("<Configure>", lambda _event: self._draw())
        self.after(70, self._tick)

    def set_state(self, state: str) -> None:
        self.state = state
        self._draw()

    def _tick(self) -> None:
        self.phase += 0.16
        try:
            self._draw()
            self.after(70, self._tick)
        except tk.TclError:
            return

    def _draw(self) -> None:
        width = max(self.winfo_width(), 300)
        height = max(self.winfo_height(), 360)
        self.delete("all")
        scale = min(width / 320.0, height / 390.0)
        ox = (width - 320 * scale) / 2
        oy = (height - 390 * scale) / 2

        def point(x: float, y: float) -> tuple[float, float]:
            return ox + x * scale, oy + y * scale

        def coords(values):
            output = []
            for index in range(0, len(values), 2):
                px, py = point(values[index], values[index + 1])
                output.extend((px, py))
            return output

        pulse = (math.sin(self.phase) + 1) / 2
        head_dx = 0.0
        if self.state == "thinking":
            head_dx = math.sin(self.phase * 0.7) * 4.0
        elif self.state == "listening":
            head_dx = -4.0

        ring_color = "#514933" if self.state == "idle" else (CYAN if self.state == "listening" else "#7a673a")
        for radius, dash in ((128, ()), (96, (3, 7))):
            cx, cy = point(160, 175)
            r = (radius + (pulse * 3 if self.state == "thinking" else 0)) * scale
            self.create_oval(cx - r, cy - r, cx + r, cy + r, outline=ring_color, width=1, dash=dash)

        # Legs and arms sit behind the torso.
        self.create_line(*coords((124, 272, 118, 341, 100, 372)), fill="#8f7c55", width=14 * scale, capstyle="round", joinstyle="round")
        self.create_line(*coords((196, 272, 204, 341, 222, 372)), fill="#8f7c55", width=14 * scale, capstyle="round", joinstyle="round")
        self.create_line(*coords((103, 208, 55, 238, 44, 321)), fill="#8f7c55", width=12 * scale, capstyle="round", joinstyle="round")
        self.create_line(*coords((217, 208, 267, 238, 278, 321)), fill="#8f7c55", width=12 * scale, capstyle="round", joinstyle="round")

        # Feet and hands.
        self.create_line(*coords((99, 371, 73, 376)), fill="#bea773", width=10 * scale, capstyle="round")
        self.create_line(*coords((223, 371, 249, 376)), fill="#bea773", width=10 * scale, capstyle="round")
        for hand_x in (44, 278):
            self.create_line(*coords((hand_x, 316, hand_x - 8, 340)), fill="#c5ad77", width=5 * scale, capstyle="round")
            self.create_line(*coords((hand_x, 316, hand_x + 4, 342)), fill="#c5ad77", width=5 * scale, capstyle="round")

        # Body.
        self.create_polygon(
            *coords((101, 198, 137, 177, 183, 177, 221, 198, 205, 286, 116, 286)),
            fill="#aa9566",
            outline="#4c4332",
            width=4 * scale,
        )
        self.create_polygon(*coords((127, 203, 193, 203, 200, 258, 121, 258)), fill="#625942", outline="#40382b", width=3 * scale)
        self.create_rectangle(*coords((141, 215, 179, 247)), fill="#242821", outline="#b39b65", width=3 * scale)
        core_color = CYAN if self.state == "listening" else (RED if self.state == "error" else SAND_BRIGHT)
        if self.state == "speaking" and pulse < 0.45:
            core_color = "#806b34"
        cx, cy = point(160, 231)
        self.create_oval(cx - 8 * scale, cy - 8 * scale, cx + 8 * scale, cy + 8 * scale, fill=core_color, outline="")

        # Neck.
        self.create_polygon(*coords((140, 165, 180, 165, 188, 192, 132, 192)), fill="#6f6246", outline="#443c2e", width=3 * scale)
        for y in (172, 182):
            self.create_line(*coords((140, y, 181, y)), fill="#c5ad77", width=3 * scale)

        # Head and antenna shift according to state.
        h = head_dx
        self.create_line(*coords((184 + h, 70, 201 + h, 25)), fill="#8b7953", width=5 * scale, capstyle="round")
        ax, ay = point(202 + h, 23)
        self.create_oval(ax - 5 * scale, ay - 5 * scale, ax + 5 * scale, ay + 5 * scale, fill=SAND, outline="#4c4332")
        self.create_polygon(
            *coords((95 + h, 86, 113 + h, 56, 158 + h, 47, 205 + h, 57, 226 + h, 83, 216 + h, 142, 190 + h, 163, 132 + h, 164, 101 + h, 142)),
            fill="#bca873",
            outline="#4c4332",
            width=4 * scale,
        )
        self.create_polygon(*coords((101 + h, 92, 216 + h, 77, 218 + h, 116, 98 + h, 127)), fill="#5e5540", outline="")
        self.create_polygon(*coords((101 + h, 129, 216 + h, 119, 207 + h, 146, 111 + h, 151)), fill="#c7b17c", outline="#756647", width=2 * scale)

        eye_color = CYAN if self.state == "listening" else (RED if self.state == "error" else SAND_BRIGHT)
        for eye_x, eye_y in ((137 + h, 97), (183 + h, 91)):
            ex, ey = point(eye_x, eye_y)
            radius = (5.0 + 0.8 * pulse) * scale
            self.create_oval(ex - radius, ey - radius, ex + radius, ey + radius, fill=eye_color, outline="")

        mouth_y = 140 + (3 * pulse if self.state == "speaking" else 0)
        self.create_line(*coords((130 + h, mouth_y, 185 + h, mouth_y - 3)), fill="#3f382b", width=4 * scale, capstyle="round")

        state_labels = {
            "idle": ("待機中", GREEN),
            "listening": ("音声を聞いています", CYAN),
            "transcribing": ("文字起こし中", CYAN),
            "thinking": ("思考中", AMBER),
            "speaking": ("音声応答中", SAND_BRIGHT),
            "error": ("エラー", RED),
        }
        label, color = state_labels.get(self.state, (self.state, MUTED))
        x1, y1 = point(105, 351)
        x2, y2 = point(215, 379)
        self.create_rectangle(x1, y1, x2, y2, fill="#15140f", outline=LINE, width=1)
        dx, dy = point(119, 365)
        self.create_oval(dx - 3 * scale, dy - 3 * scale, dx + 3 * scale, dy + 3 * scale, fill=color, outline="")
        tx, ty = point(165, 365)
        self.create_text(tx, ty, text=label, fill=MUTED, font=("Hiragino Sans", max(8, int(9 * scale))))


class B1ChatApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("B1-014 — Local Droid Link")
        self.root.geometry("1260x800")
        self.root.minsize(980, 660)
        self.root.configure(bg=BG)

        self.settings = load_settings()
        self.models = discover_models()
        if not self.models:
            raise RuntimeError("利用できるローカル会話モデルがありません")
        self.model_by_label = {model.label: model for model in self.models}
        default = preferred_model(self.models)
        configured = next((model for model in self.models if model.key == self.settings.get("model")), None)
        self.current_model = configured or default or self.models[0]

        self.events: queue.Queue = queue.Queue()
        self.worker = GenerationWorker(self.events)
        self.worker.start()
        self.recorder = PushToTalkRecorder()
        self.transcriber = WhisperTranscriber("small")
        self.speech = MacSpeech(self._queue_external_event, voice=str(self.settings.get("voice") or ""))

        self.conversation: list[dict[str, str]] = []
        self.busy = False
        self.stream_buffer = ""
        self._closing = False
        self._recording_timeout_id: Optional[str] = None

        self.model_var = tk.StringVar(value=self.current_model.label)
        persona = str(self.settings.get("persona") or "量産兵")
        self.persona_var = tk.StringVar(value=persona if persona in PERSONAS else "量産兵")
        self.tts_var = tk.BooleanVar(value=bool(self.settings.get("tts", True)))
        self.status_var = tk.StringVar(value="準備完了")
        self.model_detail_var = tk.StringVar()
        self.backend_var = tk.StringVar()

        self._configure_styles()
        self._build_ui()
        self._update_model_detail()
        self._show_welcome()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            self.root.createcommand("tk::mac::Quit", self.on_close)
        except tk.TclError:
            pass
        self.root.after(40, self._poll_events)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "B1.TCombobox",
            fieldbackground=PANEL_3,
            background=PANEL_3,
            foreground=TEXT,
            arrowcolor=SAND,
            bordercolor=LINE,
            lightcolor=LINE,
            darkcolor=LINE,
            padding=6,
        )
        style.map(
            "B1.TCombobox",
            fieldbackground=[("readonly", PANEL_3)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", PANEL_3)],
            selectforeground=[("readonly", TEXT)],
        )
        style.configure("B1.TCheckbutton", background=PANEL_2, foreground=MUTED, font=("Hiragino Sans", 10))
        style.map("B1.TCheckbutton", background=[("active", PANEL_2)], foreground=[("active", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", PANEL_3)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#554a31")
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    def _button(self, parent, text: str, command, *, primary: bool = False, width: int = 0) -> tk.Button:
        bg = SAND if primary else PANEL_3
        fg = "#17130c" if primary else TEXT
        active_bg = SAND_BRIGHT if primary else "#302d26"
        return tk.Button(
            parent,
            text=text,
            command=command,
            width=width,
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground=fg,
            disabledforeground=MUTED_2,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=14,
            pady=9,
            cursor="pointinghand",
            font=("Hiragino Sans", 11, "bold" if primary else "normal"),
        )

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg=BG, height=66)
        header.pack(fill="x", padx=24)
        header.pack_propagate(False)

        mark = tk.Label(header, text="B1", bg=SAND, fg="#17130c", width=4, height=2, font=("SF Mono", 12, "bold"))
        mark.pack(side="left", pady=12)
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left", padx=12)
        tk.Label(brand, text="LOCAL DROID LINK", bg=BG, fg=SAND, font=("SF Mono", 10, "bold")).pack(anchor="w")
        tk.Label(brand, text="ネイティブ会話ユニット管制端末", bg=BG, fg=MUTED, font=("Hiragino Sans", 10)).pack(anchor="w", pady=(2, 0))
        local = tk.Label(header, text="●  LOCAL ONLY", bg="#162019", fg=GREEN, padx=10, pady=6, font=("SF Mono", 9, "bold"))
        local.pack(side="right", pady=16)

        body = tk.Frame(self.root, bg=LINE)
        body.pack(fill="both", expand=True, padx=24, pady=(0, 22))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        left = tk.Frame(body, bg=PANEL, width=332)
        left.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
        left.grid_propagate(False)
        left.grid_rowconfigure(0, weight=1)
        left.grid_columnconfigure(0, weight=1)

        self.droid = DroidCanvas(left, width=330, height=420)
        self.droid.grid(row=0, column=0, sticky="nsew", padx=2, pady=(2, 0))

        identity = tk.Frame(left, bg=PANEL)
        identity.grid(row=1, column=0, sticky="ew", padx=25, pady=(0, 15))
        tk.Label(identity, text="CONVERSATION DROID", bg=PANEL, fg=SAND, font=("SF Mono", 9, "bold")).pack(anchor="w")
        title_row = tk.Frame(identity, bg=PANEL)
        title_row.pack(fill="x", pady=(2, 0))
        tk.Label(title_row, text="B1-014", bg=PANEL, fg=TEXT, font=("Avenir Next", 27, "bold")).pack(side="left")
        tk.Label(title_row, text="ONLINE", bg=PANEL, fg=GREEN, font=("SF Mono", 8), padx=8, pady=4, highlightbackground="#405344", highlightthickness=1).pack(side="right", pady=6)
        tk.Label(
            identity,
            text="真面目、忠実、ほんの少し不器用。\n会話はすべてこのMac内で処理します。",
            bg=PANEL,
            fg=MUTED,
            justify="left",
            font=("Hiragino Sans", 10),
        ).pack(anchor="w", pady=(9, 0))

        telemetry = tk.Frame(left, bg=PANEL)
        telemetry.grid(row=2, column=0, sticky="ew", padx=25, pady=(0, 20))
        self.telemetry_values: dict[str, tk.Label] = {}
        for row, (key, label) in enumerate((("model", "LLM CORE"), ("backend", "BACKEND"), ("voice", "VOICE I/O"))):
            tk.Frame(telemetry, bg=LINE, height=1).grid(row=row * 2, column=0, columnspan=2, sticky="ew")
            tk.Label(telemetry, text=label, bg=PANEL, fg=MUTED_2, font=("SF Mono", 8)).grid(row=row * 2 + 1, column=0, sticky="w", pady=9)
            value = tk.Label(telemetry, text="—", bg=PANEL, fg="#bfb8a8", font=("SF Mono", 8), anchor="e")
            value.grid(row=row * 2 + 1, column=1, sticky="e", pady=9)
            self.telemetry_values[key] = value
        telemetry.grid_columnconfigure(1, weight=1)
        tk.Frame(telemetry, bg=LINE, height=1).grid(row=6, column=0, columnspan=2, sticky="ew")

        right = tk.Frame(body, bg=PANEL_2)
        right.grid(row=0, column=1, sticky="nsew", padx=1, pady=1)
        right.grid_rowconfigure(2, weight=1)
        right.grid_columnconfigure(0, weight=1)

        chat_header = tk.Frame(right, bg=PANEL_2)
        chat_header.grid(row=0, column=0, sticky="ew", padx=24, pady=(17, 8))
        title = tk.Frame(chat_header, bg=PANEL_2)
        title.pack(side="left")
        tk.Label(title, text="SECURE CHANNEL 01", bg=PANEL_2, fg=SAND, font=("SF Mono", 8, "bold")).pack(anchor="w")
        tk.Label(title, text="B1-014と会話", bg=PANEL_2, fg=TEXT, font=("Hiragino Sans", 16, "bold")).pack(anchor="w", pady=(2, 0))

        controls = tk.Frame(chat_header, bg=PANEL_2)
        controls.pack(side="right")
        persona_box = tk.Frame(controls, bg=PANEL_2)
        persona_box.pack(side="right", padx=(10, 0))
        tk.Label(persona_box, text="性格", bg=PANEL_2, fg=MUTED_2, font=("SF Mono", 8)).pack(anchor="w")
        self.persona_combo = ttk.Combobox(
            persona_box,
            values=list(PERSONAS),
            textvariable=self.persona_var,
            state="readonly",
            width=9,
            style="B1.TCombobox",
        )
        self.persona_combo.pack()
        self.persona_combo.bind("<<ComboboxSelected>>", lambda _event: self._save_preferences())

        model_box = tk.Frame(controls, bg=PANEL_2)
        model_box.pack(side="right")
        tk.Label(model_box, text="ローカルLLM", bg=PANEL_2, fg=MUTED_2, font=("SF Mono", 8)).pack(anchor="w")
        self.model_combo = ttk.Combobox(
            model_box,
            values=[model.label for model in self.models],
            textvariable=self.model_var,
            state="readonly",
            width=37,
            style="B1.TCombobox",
        )
        self.model_combo.pack()
        self.model_combo.bind("<<ComboboxSelected>>", self._on_model_change)

        model_info = tk.Frame(right, bg="#201e19")
        model_info.grid(row=1, column=0, sticky="ew")
        tk.Label(model_info, textvariable=self.model_detail_var, bg="#201e19", fg=MUTED, anchor="w", font=("Hiragino Sans", 9)).pack(side="left", fill="x", expand=True, padx=24, pady=7)
        tk.Label(model_info, textvariable=self.backend_var, bg="#201e19", fg=GREEN, font=("SF Mono", 8, "bold")).pack(side="right", padx=20)

        chat_container = tk.Frame(right, bg=PANEL_2)
        chat_container.grid(row=2, column=0, sticky="nsew", padx=24, pady=(5, 0))
        chat_container.grid_rowconfigure(0, weight=1)
        chat_container.grid_columnconfigure(0, weight=1)
        self.chat = scrolledtext.ScrolledText(
            chat_container,
            wrap="word",
            bg=PANEL_2,
            fg=TEXT,
            insertbackground=SAND,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=16,
            pady=12,
            font=("Hiragino Sans", 12),
            state="disabled",
        )
        self.chat.grid(row=0, column=0, sticky="nsew")
        self.chat.tag_configure("b1_header", foreground=SAND, font=("SF Mono", 9, "bold"), spacing1=8)
        self.chat.tag_configure("user_header", foreground=CYAN, font=("SF Mono", 9, "bold"), justify="right", spacing1=8)
        self.chat.tag_configure("b1_body", foreground=TEXT, background="#2a2721", lmargin1=12, lmargin2=12, rmargin=80, spacing1=4, spacing3=10)
        self.chat.tag_configure("user_body", foreground=TEXT, background="#242d2b", lmargin1=80, lmargin2=80, rmargin=12, justify="right", spacing1=4, spacing3=10)
        self.chat.tag_configure("meta", foreground=MUTED_2, font=("SF Mono", 8), spacing3=5)
        self.chat.tag_configure("error", foreground="#efb09f", background="#33221d", lmargin1=12, lmargin2=12, spacing3=8)

        quick = tk.Frame(right, bg=PANEL_2)
        quick.grid(row=3, column=0, sticky="ew", padx=40, pady=(8, 8))
        for text, prompt in (
            ("自己紹介して", "自己紹介して"),
            ("今日の作戦を考える", "今日やることを一緒に整理して"),
            ("冗談をひとつ", "ドロイドらしい冗談をひとつ言って"),
        ):
            button = self._button(quick, text, lambda value=prompt: self.send_message(value))
            button.configure(font=("Hiragino Sans", 9), padx=10, pady=6, highlightbackground=LINE, highlightthickness=1)
            button.pack(side="left", padx=(0, 8))

        composer = tk.Frame(right, bg=PANEL_2)
        composer.grid(row=4, column=0, sticky="ew", padx=40, pady=(0, 8))
        composer.grid_columnconfigure(1, weight=1)
        self.mic_button = self._button(composer, "●  録音", self.toggle_recording, width=8)
        self.mic_button.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        self.input = tk.Text(
            composer,
            height=3,
            wrap="word",
            bg=PANEL_3,
            fg=TEXT,
            insertbackground=SAND,
            selectbackground="#665736",
            relief="flat",
            borderwidth=0,
            highlightbackground=LINE,
            highlightcolor=SAND,
            highlightthickness=1,
            padx=12,
            pady=10,
            font=("Hiragino Sans", 12),
            undo=True,
        )
        self.input.grid(row=0, column=1, sticky="ew")
        self.input.bind("<Command-Return>", self._on_submit_key)
        self.input.bind("<Control-Return>", self._on_submit_key)
        self.send_button = self._button(composer, "送信  ⌘↩", self._send_or_cancel, primary=True, width=10)
        self.send_button.grid(row=0, column=2, sticky="ns", padx=(8, 0))

        footer = tk.Frame(right, bg=PANEL_2)
        footer.grid(row=5, column=0, sticky="ew", padx=40, pady=(0, 15))
        self.tts_check = ttk.Checkbutton(
            footer,
            text="音声で返答",
            variable=self.tts_var,
            command=self._on_tts_toggle,
            style="B1.TCheckbutton",
        )
        self.tts_check.pack(side="left")
        self.stop_speech_button = self._button(footer, "読み上げ停止", self._stop_speech)
        self.stop_speech_button.configure(font=("Hiragino Sans", 9), padx=5, pady=3)
        self.stop_speech_button.pack(side="left", padx=10)
        self.clear_button = self._button(footer, "会話を消去", self.clear_conversation)
        self.clear_button.configure(font=("Hiragino Sans", 9), fg=MUTED, padx=5, pady=3)
        self.clear_button.pack(side="left")
        tk.Label(footer, textvariable=self.status_var, bg=PANEL_2, fg=MUTED, font=("SF Mono", 8), anchor="e").pack(side="right")

        self.input.focus_set()

    def _show_welcome(self) -> None:
        self._chat_insert("B1-014   起動時\n", "b1_header")
        self._chat_insert("了解、了解！ 会話ユニットB1-014、起動しました。今日は何を話します？\n", "b1_body")

    def _chat_insert(self, text: str, tag: str) -> None:
        self.chat.configure(state="normal")
        self.chat.insert(tk.END, text, tag)
        self.chat.configure(state="disabled")
        self.chat.see(tk.END)

    def _append_user(self, text: str) -> None:
        stamp = dt.datetime.now().strftime("%H:%M")
        self._chat_insert(f"\nあなた   {stamp}\n", "user_header")
        self._chat_insert(text.rstrip() + "\n", "user_body")

    def _begin_assistant(self) -> None:
        stamp = dt.datetime.now().strftime("%H:%M")
        self._chat_insert(f"\nB1-014   {stamp}\n", "b1_header")
        self.stream_buffer = ""

    def _append_assistant_token(self, token: str) -> None:
        self.stream_buffer += token
        self._chat_insert(token, "b1_body")

    def _finish_assistant(self, metadata: dict[str, Any]) -> None:
        if self.stream_buffer and not self.stream_buffer.endswith("\n"):
            self._chat_insert("\n", "b1_body")
        speed = float(metadata.get("tokensPerSecond") or 0)
        seconds = float(metadata.get("seconds") or 0)
        suffix = f"{seconds:.1f}s"
        if speed:
            suffix += f" · {speed:.1f} tok/s"
        if metadata.get("cancelled"):
            suffix += " · 停止"
        self._chat_insert(f"  {suffix}\n", "meta")
        final = self.stream_buffer.strip()
        if final:
            self.conversation.append({"role": "assistant", "content": final})
            self.conversation = self.conversation[-24:]
        self.busy = False
        self._set_controls_busy(False)
        self.status_var.set("準備完了")
        self.droid.set_state("idle")
        if final and self.tts_var.get() and not metadata.get("cancelled"):
            self.speech.speak(final)
        self.stream_buffer = ""

    def _on_submit_key(self, _event):
        self.send_message()
        return "break"

    def _send_or_cancel(self) -> None:
        if self.busy:
            self.worker.cancel()
            self.status_var.set("停止しています…")
        else:
            self.send_message()

    def send_message(self, explicit_text: str = "") -> None:
        if self.busy or self.recorder.recording:
            return
        text = explicit_text.strip() if explicit_text else self.input.get("1.0", tk.END).strip()
        if not text:
            return
        self.speech.stop()
        self.input.delete("1.0", tk.END)
        self._append_user(text)
        self.conversation.append({"role": "user", "content": text})
        self.conversation = self.conversation[-24:]
        self._begin_assistant()

        scripted = scripted_character_reply(text, self.persona_var.get())
        if scripted:
            self.busy = True
            self._set_controls_busy(True)
            self.droid.set_state("thinking")
            self.root.after(180, lambda: self._complete_scripted(scripted))
            return

        spec = self.model_by_label.get(self.model_var.get(), self.current_model)
        self.current_model = spec
        persona = PERSONAS[self.persona_var.get()]
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT.format(persona=persona)},
            *self.conversation[-20:],
        ]
        self.busy = True
        self._set_controls_busy(True)
        self.status_var.set("思考中…")
        self.droid.set_state("thinking")
        try:
            self.worker.submit(spec, messages)
        except Exception as exc:
            self._handle_error(str(exc))

    def _complete_scripted(self, text: str) -> None:
        if self._closing:
            return
        self._append_assistant_token(text)
        self._finish_assistant({"seconds": 0.2, "tokensPerSecond": 0})

    def _set_controls_busy(self, busy: bool) -> None:
        self.send_button.configure(text="停止" if busy else "送信  ⌘↩", bg=RED if busy else SAND)
        state = "disabled" if busy else "readonly"
        self.model_combo.configure(state=state)
        self.persona_combo.configure(state=state)
        self.mic_button.configure(state="disabled" if busy else "normal")

    def _on_model_change(self, _event=None) -> None:
        selected = self.model_by_label.get(self.model_var.get())
        if selected:
            self.current_model = selected
        self._update_model_detail()
        self._save_preferences()
        self.status_var.set("次の発話からモデルを切り替えます")

    def _update_model_detail(self) -> None:
        spec = self.model_by_label.get(self.model_var.get(), self.current_model)
        self.model_detail_var.set(f"{spec.detail}  保存済み: 約{spec.size_gb:.0f}GB")
        self.backend_var.set(f"{spec.backend.upper()} / {spec.badge}")
        short = spec.model_id.split("/")[-1].replace("-Instruct-2507-4bit", "").replace("-Instruct-4bit", "")
        self.telemetry_values["model"].configure(text=short[:24])
        self.telemetry_values["backend"].configure(text=spec.backend.upper())
        self.telemetry_values["voice"].configure(text="WHISPER + SAY")

    def _save_preferences(self) -> None:
        spec = self.model_by_label.get(self.model_var.get(), self.current_model)
        save_settings(
            {
                "model": spec.key,
                "persona": self.persona_var.get(),
                "tts": bool(self.tts_var.get()),
                "voice": self.speech.voice,
            }
        )

    def _on_tts_toggle(self) -> None:
        if not self.tts_var.get():
            self.speech.stop()
            if not self.busy:
                self.droid.set_state("idle")
        self._save_preferences()

    def _stop_speech(self) -> None:
        self.speech.stop()
        if not self.busy and not self.recorder.recording:
            self.droid.set_state("idle")

    def toggle_recording(self) -> None:
        if self.recorder.recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self) -> None:
        if self.busy:
            return
        self.speech.stop()
        try:
            self.recorder.start()
        except Exception as exc:
            self._handle_error(f"マイクを開始できません: {exc}")
            return
        self.mic_button.configure(text="■  録音終了", bg=RED, fg="#ffffff")
        self.status_var.set("録音中 — もう一度押すと送信")
        self.droid.set_state("listening")
        self._recording_timeout_id = self.root.after(30000, self._stop_recording)

    def _stop_recording(self) -> None:
        if not self.recorder.recording:
            return
        if self._recording_timeout_id:
            self.root.after_cancel(self._recording_timeout_id)
            self._recording_timeout_id = None
        try:
            audio = self.recorder.stop()
        except Exception as exc:
            self._handle_error(f"録音を終了できません: {exc}")
            return
        self.mic_button.configure(text="●  録音", bg=PANEL_3, fg=TEXT, state="disabled")
        self.status_var.set("文字起こし中…")
        self.droid.set_state("transcribing")

        def task() -> None:
            try:
                text = self.transcriber.transcribe(
                    audio,
                    on_loading=lambda: self.events.put(("voice_loading", "Whisperを読み込み中…")),
                )
                self.events.put(("voice_text", text))
            except Exception as exc:
                self.events.put(("voice_error", f"{type(exc).__name__}: {exc}"))

        threading.Thread(target=task, daemon=True, name="B1WhisperWorker").start()

    def _queue_external_event(self, kind: str, payload: Any) -> None:
        self.events.put((kind, payload))

    def _poll_events(self) -> None:
        try:
            for _ in range(100):
                kind, payload = self.events.get_nowait()
                if kind == "token":
                    self._append_assistant_token(str(payload))
                elif kind == "done":
                    self._finish_assistant(payload or {})
                elif kind == "error":
                    self._handle_error(str(payload))
                elif kind == "model_loading":
                    size = float((payload or {}).get("size") or 0)
                    label = str((payload or {}).get("label") or "モデル")
                    suffix = f"（約{size:.0f}GB）" if size else ""
                    self.status_var.set(f"{label} を読込中{suffix}…")
                    self.droid.set_state("thinking")
                elif kind == "model_ready":
                    seconds = float((payload or {}).get("seconds") or 0)
                    self.status_var.set(f"モデル準備完了 {seconds:.1f}s — 生成中…")
                elif kind == "model_unloading":
                    self.status_var.set(str(payload))
                elif kind == "voice_loading":
                    self.status_var.set(str(payload))
                elif kind == "voice_text":
                    self.mic_button.configure(text="●  録音", bg=PANEL_3, fg=TEXT, state="normal")
                    text = str(payload or "").strip()
                    if text:
                        self.input.delete("1.0", tk.END)
                        self.input.insert("1.0", text)
                        self.status_var.set(f"認識: {text[:42]}")
                        self.droid.set_state("idle")
                        self.root.after(100, self.send_message)
                    else:
                        self.status_var.set("音声を認識できませんでした")
                        self.droid.set_state("idle")
                elif kind == "voice_error":
                    self.mic_button.configure(text="●  録音", bg=PANEL_3, fg=TEXT, state="normal")
                    self._handle_error(f"音声認識に失敗しました: {payload}")
                elif kind == "tts_started":
                    self.status_var.set(f"音声応答中 — {payload}")
                    self.droid.set_state("speaking")
                elif kind == "tts_done":
                    if not self.busy and not self.recorder.recording:
                        self.status_var.set("準備完了")
                        self.droid.set_state("idle")
                elif kind == "tts_error":
                    self.status_var.set(f"読み上げエラー: {payload}")
        except queue.Empty:
            pass
        if not self._closing:
            self.root.after(40, self._poll_events)

    def _handle_error(self, message: str) -> None:
        self.busy = False
        self.worker.cancel()
        self._set_controls_busy(False)
        self._chat_insert(f"{message}\n", "error")
        self.status_var.set("エラー — 詳細は会話欄を確認")
        self.droid.set_state("error")
        self.root.after(2200, lambda: self.droid.set_state("idle") if not self.busy else None)

    def clear_conversation(self) -> None:
        if not messagebox.askyesno("会話を消去", "このセッションの会話をすべて消去しますか？"):
            return
        if self.busy:
            self.worker.cancel()
        self.speech.stop()
        self.conversation.clear()
        self.stream_buffer = ""
        self.chat.configure(state="normal")
        self.chat.delete("1.0", tk.END)
        self.chat.configure(state="disabled")
        self.busy = False
        self._set_controls_busy(False)
        self.droid.set_state("idle")
        self._show_welcome()
        self.status_var.set("会話を消去しました")

    def on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self.recorder.cancel()
            self.speech.stop()
            self.worker.shutdown()
            self._save_preferences()
        except Exception:
            pass
        self.root.after(80, self.root.destroy)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="B1-014 native local conversation app")
    parser.add_argument("--diagnose", action="store_true", help="list local models and exit")
    parser.add_argument("--smoke-test", action="store_true", help="construct the UI without mainloop")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.diagnose:
        for model in discover_models():
            print(f"{model.key}\t{model.size_gb:.1f}GB\t{model.label}\t{model.path or model.model_id}")
        return 0

    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    icon = HERE / "assets" / "icon_256x256.png"
    if icon.exists():
        try:
            image = tk.PhotoImage(file=str(icon))
            root.iconphoto(True, image)
            root._b1_icon = image
        except tk.TclError:
            pass
    try:
        app = B1ChatApp(root)
    except Exception as exc:
        messagebox.showerror("B1-014", f"起動できませんでした。\n\n{type(exc).__name__}: {exc}")
        root.destroy()
        return 1

    if args.smoke_test:
        root.update_idletasks()
        print(
            json.dumps(
                {
                    "window": [root.winfo_width(), root.winfo_height()],
                    "models": [model.key for model in app.models],
                    "default": app.current_model.key,
                    "voice": app.speech.voice,
                },
                ensure_ascii=False,
            )
        )
        app.worker.shutdown()
        root.destroy()
        return 0

    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
