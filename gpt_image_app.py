"""
Image2 Studio - AI Image Generation & Editing Tool
"""

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
import threading
import json
import time
import os
import io
import base64
import ctypes
import subprocess
from datetime import datetime
from pathlib import Path

import httpx
from PIL import Image, ImageTk, ImageDraw, ImageFont

ENV_API_BASE = "GPT_IMAGE_API_BASE"
ENV_API_EDIT_BASE = "GPT_IMAGE_API_EDIT_BASE"
ENV_MODEL = "GPT_IMAGE_MODEL"
ENV_AUTH = "GPT_IMAGE_AUTH"
ENV_SIZE = "GPT_IMAGE_SIZE"
ENV_QUALITY = "GPT_IMAGE_QUALITY"
ENV_STYLE = "GPT_IMAGE_STYLE"

PLACEHOLDER_TEXT = "在此输入描述文字来生成图片...\n例如：一只可爱的小狗坐在草地上"
DEFAULT_API_BASE = os.environ.get(ENV_API_BASE, "https://api.example.com/v1")
DEFAULT_API_EDIT_BASE = os.environ.get(ENV_API_EDIT_BASE, "")
DEFAULT_MODEL = os.environ.get(ENV_MODEL, "gpt-image-2")
DEFAULT_AUTH = os.environ.get(ENV_AUTH, "Bearer <token>")
DEFAULT_SIZE = os.environ.get(ENV_SIZE, "1:1")
DEFAULT_QUALITY = os.environ.get(ENV_QUALITY, "auto")
DEFAULT_FORMAT = "b64_json"
DEFAULT_STYLE = os.environ.get(ENV_STYLE, "无（原始）")
APP_DIR = Path(__file__).parent
HISTORY_DIR = APP_DIR / "history"
HISTORY_DB = APP_DIR / "history_db.json"
CONFIG_PATH = APP_DIR / "gpt_image_app_config.json"
SIZE_OPTIONS = [
    "3840x2160", "2160x3840", "3840x3840",
    "2048x2048", "2048x1152", "1152x2048",
    "1536x1024", "1024x1536", "1024x1024",
    "auto",
]
QUALITY_OPTIONS = ["auto", "low", "medium", "high"]
LEGACY_SIZE_MAP = {
    "1:1": "1024x1024",
    "16:9": "2048x1152",
    "9:16": "1152x2048",
    "3:2": "1536x1024",
    "2:3": "1024x1536",
    "4:3": "auto",
    "3:4": "auto",
    "5:4": "auto",
    "4:5": "auto",
    "2:1": "auto",
    "1:2": "auto",
    "21:9": "auto",
    "9:21": "auto",
}
LEGACY_MODELS = {"gpt-5.4", "gpt-4.1", "gpt-4o", "o3", "o4-mini"}
REQUEST_TIMEOUT = httpx.Timeout(connect=30.0, read=600.0, write=300.0, pool=300.0)
DOWNLOAD_TIMEOUT = httpx.Timeout(connect=30.0, read=300.0, write=120.0, pool=120.0)
TASK_INITIAL_DELAY = 15
TASK_POLL_INTERVAL = 5
TASK_POLL_LIMIT = 60

CANVAS_BG = {
    "light": "#f0f0f0",
    "dark": "#2b2b2b",
}

STYLE_PRESETS = {
    "无（原始）": "",
    "水彩画": " in watercolor painting style, soft brush strokes, paper texture",
    "油画": " in oil painting style, rich impasto, canvas texture, classical technique",
    "像素艺术": " in pixel art style, 16-bit retro game aesthetic, crisp pixels",
    "赛博朋克": " in cyberpunk style, neon lights, dark futuristic cityscape, holographic",
    "日式动漫": " in Japanese anime style, cel-shaded, vibrant colors, detailed eyes",
    "水墨画": " in Chinese ink wash painting style, monochrome, rice paper, elegant brushwork",
    "素描": " in pencil sketch style, cross-hatching, graphite on white paper",
    "波普艺术": " in pop art style, bold colors, Ben-Day dots, comic book aesthetic",
    "低多边形": " in low-poly 3D style, geometric facets, clean edges, gradient lighting",
    "梵高风格": " in Van Gogh post-impressionist style, swirling brushstrokes, vivid colors",
    "宫崎骏风格": " in Studio Ghibli style, lush nature, whimsical, hand-painted backgrounds",
}

PROMPT_TEMPLATES = {
    "通用质感": "high quality, highly detailed, clean composition, balanced lighting, refined texture, natural color, sharp focus",
    "真人摄影": "photorealistic portrait, natural skin texture, soft cinematic lighting, 85mm lens look, shallow depth of field, high-end editorial photography",
    "产品图": "premium product photography, studio lighting, crisp edges, reflective control, clean background, high detail, commercial quality",
    "电商海报": "commercial poster, strong visual hierarchy, polished product presentation, clean typography area, vibrant but controlled color contrast",
    "小红书": "lifestyle photography, soft natural light, clean composition, aesthetic detail, shareable social-media visual style",
    "电影感": "cinematic still, dramatic lighting, layered depth, 35mm film look, high dynamic range, moody but realistic atmosphere",
}


class ImageGenerator:
    """Encapsulates image generation/edit API calls."""

    def __init__(self, api_base, model, auth_token, api_edit_base=""):
        self.api_base = api_base.rstrip("/")
        self.api_edit_base = api_edit_base.rstrip("/") if api_edit_base else ""
        self.model = model
        self.auth_token = auth_token

    def _headers(self, extra=None):
        h = {"Content-Type": "application/json"}
        auth_value = self.auth_token.strip()
        if auth_value:
            if not auth_value.lower().startswith("bearer "):
                auth_value = f"Bearer {auth_value}"
            h["Authorization"] = auth_value
        if extra:
            h.update(extra)
        return h

    def _images_url(self):
        base = self.api_base.rstrip("/")
        if base.endswith("/images/generations"):
            return base
        if base.endswith("/v1"):
            return f"{base}/images/generations"
        return f"{base}/v1/images/generations"

    def _images_edit_url(self):
        if self.api_edit_base:
            base = self.api_edit_base.rstrip("/")
        else:
            base = self.api_base.rstrip("/")
        if base.endswith("/images/edits"):
            return base
        if base.endswith("/v1"):
            return f"{base}/images/edits"
        return f"{base}/v1/images/edits"

    def _task_url(self, task_id):
        base = self.api_base.rstrip("/")
        if base.endswith("/images/generations"):
            base = base.rsplit("/", 2)[0]
        elif not base.endswith("/v1"):
            base = f"{base}/v1"
        return f"{base}/tasks/{task_id}"

    @staticmethod
    def _error_text(resp):
        try:
            data = resp.json()
        except Exception:
            return resp.text[:500]
        if isinstance(data, dict):
            for key in ("error", "message", "detail"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value[:500]
                if isinstance(value, dict):
                    nested = value.get("message") or value.get("detail")
                    if isinstance(nested, str) and nested.strip():
                        return nested[:500]
        return json.dumps(data, ensure_ascii=False)[:500]

    @staticmethod
    def _extract_image_result(data):
        if not isinstance(data, dict):
            raise RuntimeError(f"unexpected response: {data}")
        payload = data.get("data")
        if isinstance(payload, list) and payload:
            first = payload[0]
            if isinstance(first, dict) and first.get("b64_json"):
                return first["b64_json"], first.get("revised_prompt", "")
        if isinstance(payload, dict) and payload.get("id"):
            return None, payload["id"]
        raise RuntimeError(f"unexpected response: {data}")

    @staticmethod
    def _extract_task_image(task_data):
        if not isinstance(task_data, dict):
            raise RuntimeError(f"unexpected task response: {task_data}")
        payload = task_data.get("data", {})
        status = payload.get("status")
        if status == "completed":
            result = payload.get("result", {})
            images = result.get("images", [])
            if images and isinstance(images[0], dict):
                urls = images[0].get("url", [])
                if urls and urls[0]:
                    return urls[0]
            raise RuntimeError("任务已完成，但返回结果中没有图片地址")
        if status == "failed":
            err = payload.get("error", {})
            message = err.get("message") if isinstance(err, dict) else str(err)
            raise RuntimeError(message or "任务执行失败")
        return None

    def _download_image_as_b64(self, client, image_url):
        resp = client.get(image_url, timeout=DOWNLOAD_TIMEOUT)
        resp.raise_for_status()
        return base64.b64encode(resp.content).decode("ascii")

    def _request_worker(self, endpoint_url, payload, on_partial, on_done, on_error):
        try:
            with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True, trust_env=False) as client:
                resp = client.post(endpoint_url, headers=self._headers(), json=payload)
                if resp.status_code != 200:
                    if on_error:
                        on_error(f"HTTP {resp.status_code}: {self._error_text(resp)}")
                    return
                data = resp.json()
                b64, revised_or_task = self._extract_image_result(data)
                if b64:
                    if on_done:
                        on_done(b64, 1)
                    return
                task_id = revised_or_task
                time.sleep(TASK_INITIAL_DELAY)
                for _ in range(TASK_POLL_LIMIT):
                    task_resp = client.get(self._task_url(task_id), headers=self._headers())
                    if task_resp.status_code != 200:
                        if on_error:
                            on_error(f"任务查询失败 HTTP {task_resp.status_code}: {self._error_text(task_resp)}")
                        return
                    task_data = task_resp.json()
                    image_url = self._extract_task_image(task_data)
                    if image_url:
                        b64 = self._download_image_as_b64(client, image_url)
                        if on_done:
                            on_done(b64, 1)
                        return
                    time.sleep(TASK_POLL_INTERVAL)
                if on_error:
                    on_error("任务轮询超时，请稍后重试")
        except Exception as e:
            if on_error:
                if isinstance(e, httpx.ReadTimeout):
                    on_error("读取结果超时：上游可能已开始生成并扣费，但本地等待结果超时。请稍后重试，或降低尺寸/质量。")
                else:
                    on_error(str(e))

    @staticmethod
    def _build_payload(prompt, size=DEFAULT_SIZE, quality=DEFAULT_QUALITY, image_data_urls=None):
        payload = {"prompt": prompt, "size": size, "n": 1, "response_format": DEFAULT_FORMAT}
        quality_value = (quality or "").strip()
        if quality_value and quality_value != "auto":
            payload["quality"] = quality_value
        if image_data_urls:
            payload["image_urls"] = list(image_data_urls)
        return payload

    def generate_stream(self, prompt, size=DEFAULT_SIZE, quality=DEFAULT_QUALITY,
                        output_format=DEFAULT_FORMAT, image_data_urls=None,
                        on_partial=None, on_done=None, on_error=None):
        payload = self._build_payload(prompt, size, quality, image_data_urls)
        payload["model"] = self.model
        t = threading.Thread(target=self._request_worker, args=(self._images_url(), payload, on_partial, on_done, on_error), daemon=True)
        t.start()
        return t

    def edit_stream(self, prompt, image_data_urls, size=DEFAULT_SIZE, quality=DEFAULT_QUALITY,
                    output_format=DEFAULT_FORMAT, on_partial=None, on_done=None, on_error=None):
        payload = self._build_payload(prompt, size, quality, image_data_urls)
        payload["model"] = self.model
        t = threading.Thread(target=self._request_worker, args=(self._images_edit_url(), payload, on_partial, on_done, on_error), daemon=True)
        t.start()
        return t

    def describe_image(self, image_b64, on_done=None, on_error=None):
        def _worker():
            if on_done:
                on_done("图片理解/描述功能暂未接入")
        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        return t

    @staticmethod
    def b64_to_image(b64_str):
        data = base64.b64decode(b64_str)
        return Image.open(io.BytesIO(data))

    @staticmethod
    def image_to_b64(img, fmt="PNG"):
        buf = io.BytesIO()
        img.save(buf, format=fmt)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    @staticmethod
    def file_to_b64(path):
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")


class HistoryManager:
    """Persistent history record management."""

    def __init__(self, db_path, img_dir):
        self.db_path = Path(db_path)
        self.img_dir = Path(img_dir)
        self.img_dir.mkdir(parents=True, exist_ok=True)
        self.records = []
        self._load()

    def _load(self):
        if self.db_path.exists():
            try:
                self.records = json.loads(self.db_path.read_text("utf-8"))
            except Exception:
                self.records = []
        self._repair_records()

    @staticmethod
    def _needs_prompt_fallback(value):
        if not isinstance(value, str):
            return True
        if not value.strip():
            return True
        stripped = value.strip()
        if "?" in stripped or "" in stripped:
            return True
        return all(ch in "?？" for ch in stripped)

    def _repair_records(self):
        repaired = []
        changed = False
        for record in self.records:
            if not isinstance(record, dict):
                changed = True
                continue
            filename = str(record.get("filename", "")).strip()
            timestamp = str(record.get("timestamp", "")).strip()
            prompt = str(record.get("prompt", "")).strip()
            img_path = self.img_dir / filename if filename else None
            if img_path and img_path.exists():
                repaired.append({"prompt": prompt, "filename": filename, "timestamp": timestamp})
                continue
            prefix = ""
            if timestamp:
                prefix = timestamp.replace("-", "").replace(":", "").replace(" ", "_")
            matches = list(self.img_dir.glob(f"{prefix}_*.png")) if prefix else []
            if len(matches) == 1:
                matched = matches[0]
                filename = matched.name
                if self._needs_prompt_fallback(prompt):
                    stem = matched.stem
                    prompt = stem[len(prefix) + 1:] if stem.startswith(prefix + "_") else stem
                repaired.append({"prompt": prompt or "无提示词", "filename": filename, "timestamp": timestamp})
                changed = True
                continue
            changed = True
        self.records = repaired
        if changed:
            self._save()

    def _save(self):
        try:
            self.db_path.write_text(json.dumps(self.records, ensure_ascii=False, indent=2), "utf-8")
        except Exception:
            pass

    def add(self, prompt, filename, timestamp=None):
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.records.append({"prompt": prompt, "filename": filename, "timestamp": timestamp})
        if len(self.records) > 100:
            old = self.records[:len(self.records) - 100]
            self.records = self.records[-100:]
            for r in old:
                try:
                    p = self.img_dir / r["filename"]
                    if p.exists():
                        p.unlink()
                except Exception:
                    pass
        self._save()

    def get_image_path(self, idx):
        if 0 <= idx < len(self.records):
            return self.img_dir / self.records[idx]["filename"]
        return None

    def get_record(self, idx):
        if 0 <= idx < len(self.records):
            return self.records[idx]
        return None

    def clear(self):
        for r in self.records:
            try:
                p = self.img_dir / r["filename"]
                if p.exists():
                    p.unlink()
            except Exception:
                pass
        self.records.clear()
        self._save()


class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("Image2 Studio")
        self.geometry("1320x900")
        self.minsize(1100, 760)

        self.current_image = None
        self.current_b64 = None
        self.current_image_path = None
        self.current_prompt = ""
        self.reference_image_urls = []
        self.reference_names = []
        self.reference_paths = []
        self.is_generating = False
        self.start_time = 0
        self._main_photo = None
        self._thumb_refs = []
        self._ref_thumb_refs = []
        self._undo_stack = []
        self._redo_stack = []
        self._compare_image = None
        self._progress_job = None
        self._request_seq = 0
        self._active_request_id = None
        self._zoom_scale = 1.0
        self._pan_x = 0
        self._pan_y = 0
        self._pan_start = None
        self.api_dialog = None

        self.api_base_var = tk.StringVar(value=DEFAULT_API_BASE)
        self.api_edit_base_var = tk.StringVar(value=DEFAULT_API_EDIT_BASE)
        self.model_var = tk.StringVar(value=DEFAULT_MODEL)
        self.auth_var = tk.StringVar(value=DEFAULT_AUTH)
        self.size_var = tk.StringVar(value=DEFAULT_SIZE)
        self.quality_var = tk.StringVar(value=DEFAULT_QUALITY)
        self.style_var = tk.StringVar(value=DEFAULT_STYLE)
        self.format_var = tk.StringVar(value=DEFAULT_FORMAT)
        self.prompt_template_var = tk.StringVar(value="通用质感")
        self.ref_info_var = tk.StringVar(value="参考图：无")
        self.status_var = tk.StringVar(value="就绪")
        self.time_var = tk.StringVar(value="")

        self.history_mgr = HistoryManager(HISTORY_DB, HISTORY_DIR)
        self._build_ui()
        self._load_config()
        self._refresh_reference_strip()
        self._refresh_history()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _update_canvas_colors(self):
        mode = ctk.get_appearance_mode().lower()
        bg = CANVAS_BG.get(mode, CANVAS_BG["dark"])
        self.canvas.configure(bg=bg)

    def _build_ui(self):
        # ── Header ──────────────────────────────────────
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(10, 4))

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(title_row, text="Image2 Studio",
                      font=("Microsoft YaHei UI", 17, "bold")).pack(side="left")
        ctk.CTkLabel(title_row, text="Image2 生成与编辑工具",
                      font=("Microsoft YaHei UI", 9),
                      text_color=("gray", "gray")).pack(side="left", padx=(10, 0), pady=(2, 0))

        self.theme_btn = ctk.CTkButton(header, text="☀", width=32, height=32,
                                        fg_color="transparent", command=self._toggle_theme)
        self.theme_btn.pack(side="right", padx=(8, 0))
        self.api_btn = ctk.CTkButton(header, text="⚙", width=32, height=32,
                                      fg_color="transparent", command=self._open_api_dialog)
        self.api_btn.pack(side="right", padx=(8, 0))
        ctk.CTkLabel(header, textvariable=self.status_var,
                      font=("Microsoft YaHei UI", 9),
                      text_color=("gray", "gray")).pack(side="right", padx=(0, 8))

        # ── Main workspace ──────────────────────────────
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=18, pady=(0, 14))

        left = ctk.CTkFrame(main, width=400)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        self._build_controls(left)

        right = ctk.CTkFrame(main, fg_color="transparent")
        right.pack(side="left", fill="both", expand=True)
        self._build_display(right)

    def _new_section(self, parent, *, fill="x", expand=False, padx=10, pady=(0, 10), height=None):
        section = ctk.CTkFrame(parent, border_width=1, corner_radius=8)
        section.pack(fill=fill, expand=expand, padx=padx, pady=pady)
        if height is not None:
            section.configure(height=height)
            section.pack_propagate(False)
        return section

    def _build_controls(self, parent):
        # ── Parameters ──────────────────────────────────
        param_frame = self._new_section(parent)
        row1 = ctk.CTkFrame(param_frame, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=(10, 6))
        row1.columnconfigure((0, 1), weight=1, uniform="params")
        ctk.CTkLabel(row1, text="尺寸").grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(row1, text="质量").grid(row=0, column=1, sticky="w", padx=(8, 0))
        ctk.CTkComboBox(row1, variable=self.size_var, values=SIZE_OPTIONS, state="readonly").grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(4, 0))
        ctk.CTkComboBox(row1, variable=self.quality_var, values=QUALITY_OPTIONS, state="readonly").grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(4, 0))
        row2 = ctk.CTkFrame(param_frame, fg_color="transparent")
        row2.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkLabel(row2, text="风格").pack(anchor="w")
        ctk.CTkComboBox(row2, variable=self.style_var, values=list(STYLE_PRESETS.keys()), state="readonly").pack(fill="x", pady=(4, 0))

        # ── Prompt ──────────────────────────────────────
        prompt_frame = self._new_section(parent)
        self.prompt_text = ctk.CTkTextbox(prompt_frame, height=180, wrap="word",
                                           font=("Microsoft YaHei UI", 10))
        self.prompt_text.pack(fill="both", expand=True, padx=10, pady=10)
        self._prompt_has_placeholder = True
        self._set_placeholder()
        self.prompt_text.bind("<FocusIn>", self._on_prompt_focus_in, add="+")
        self.prompt_text.bind("<FocusOut>", self._on_prompt_focus_out, add="+")

        # ── Template ────────────────────────────────────
        template_frame = self._new_section(parent)
        trow = ctk.CTkFrame(template_frame, fg_color="transparent")
        trow.pack(fill="x", padx=10, pady=10)
        trow.columnconfigure(0, weight=1)
        ctk.CTkComboBox(trow, variable=self.prompt_template_var, values=list(PROMPT_TEMPLATES.keys()), state="readonly").grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(trow, text="插入", fg_color="transparent", width=60,
                       command=lambda: self._apply_prompt_template(self.prompt_template_var.get(), replace=False)).grid(row=0, column=1, padx=6)
        ctk.CTkButton(trow, text="替换", fg_color="transparent", width=60,
                       command=lambda: self._apply_prompt_template(self.prompt_template_var.get(), replace=True)).grid(row=0, column=2)

        # ── Actions ─────────────────────────────────────
        action_frame = self._new_section(parent, pady=(0, 8))
        self.gen_btn = ctk.CTkButton(action_frame, text="生成图片",
                                      fg_color="#2563eb", hover_color="#1d4ed8",
                                      text_color="white", font=("Microsoft YaHei UI", 12, "bold"),
                                      command=self._on_generate)
        self.gen_btn.pack(fill="x", padx=10, pady=(10, 8))
        self.edit_btn = ctk.CTkButton(action_frame, text="基于当前图片修改",
                                       fg_color="transparent", command=self._on_edit, state="disabled")
        self.edit_btn.pack(fill="x", padx=10, pady=(0, 8))
        row = ctk.CTkFrame(action_frame, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 10))
        row.columnconfigure((0, 1, 2), weight=1)
        ctk.CTkButton(row, text="添加参考图", fg_color="transparent",
                       command=self._on_upload_multi_images).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ctk.CTkButton(row, text="清空参考图", fg_color="transparent",
                       command=self._on_clear_references).grid(row=0, column=1, sticky="ew", padx=4)
        ctk.CTkButton(row, text="复制当前提示词", fg_color="transparent",
                       command=lambda: self._copy_text(self.prompt_text.get("1.0", "end").strip())).grid(row=0, column=2, sticky="ew", padx=(4, 0))

        # ── Reference strip ─────────────────────────────
        ref_frame = self._new_section(parent, fill="both", expand=True, pady=(6, 10))
        ctk.CTkLabel(ref_frame, textvariable=self.ref_info_var).pack(anchor="w", padx=10, pady=(10, 4))
        self.ref_strip = ctk.CTkScrollableFrame(ref_frame, orientation="horizontal", height=170)
        self.ref_strip.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def _build_display(self, parent):
        display_frame = self._new_section(parent, fill="both", expand=True, padx=0, pady=(0, 0))
        tool_bar = ctk.CTkFrame(display_frame, fg_color="transparent")
        tool_bar.pack(fill="x", padx=10, pady=(10, 0))
        items = [
            ("风格转换", self._on_style_transfer),
            ("背景移除", self._on_bg_remove),
            ("背景替换", self._on_bg_replace),
            ("图片放大", self._on_upscale),
            ("前后对比", self._on_compare),
            ("撤销", self._on_undo),
            ("重做", self._on_redo),
            ("图片信息", self._on_image_info),
        ]
        for col in range(4):
            tool_bar.columnconfigure(col, weight=1, uniform="tools")
        for idx, (label, cmd) in enumerate(items):
            ctk.CTkButton(tool_bar, text=label, fg_color="transparent", height=28,
                           command=cmd).grid(row=idx // 4, column=idx % 4, sticky="ew", padx=2, pady=2)

        self.canvas = tk.Canvas(display_frame, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=10)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<Double-Button-1>", lambda _e: self._on_upload_image())
        self.canvas.bind("<Button-1>", self._on_canvas_press)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.canvas.bind("<ButtonRelease-3>", self._show_canvas_menu)
        self.canvas.bind("<MouseWheel>", self._on_canvas_zoom)
        self.canvas.bind("<Button-4>", self._on_canvas_zoom)
        self.canvas.bind("<Button-5>", self._on_canvas_zoom)

        self._update_canvas_colors()

        # ── History strip ───────────────────────────────
        hist_frame = self._new_section(parent, fill="x", expand=False, padx=0, pady=(10, 0))
        self.hist_strip = ctk.CTkScrollableFrame(hist_frame, orientation="horizontal", height=124)
        self.hist_strip.pack(fill="x", padx=10, pady=(10, 10))

        self._draw_empty_state()

    def _open_api_dialog(self):
        if self.api_dialog is not None and self.api_dialog.winfo_exists():
            self.api_dialog.lift()
            self.api_dialog.focus_force()
            return
        dialog = ctk.CTkToplevel(self)
        dialog.title("API 设置")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        self.api_dialog = dialog
        self._center_dialog(dialog, 480, 380)
        self._set_windows_dark_title_for(dialog, ctk.get_appearance_mode() == "Dark")
        body = ctk.CTkFrame(dialog, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(body, text="生成接口地址（/images/generations）", anchor="w").pack(fill="x", pady=(0, 4))
        ctk.CTkEntry(body, textvariable=self.api_base_var).pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(body, text="编辑接口地址（/images/edits，留空则与生成共用）", anchor="w").pack(fill="x", pady=(0, 4))
        ctk.CTkEntry(body, textvariable=self.api_edit_base_var).pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(body, text="模型", anchor="w").pack(fill="x", pady=(0, 4))
        ctk.CTkComboBox(body, variable=self.model_var, values=["gpt-image-2"], state="readonly").pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(body, text="认证 Token", anchor="w").pack(fill="x", pady=(0, 4))
        ctk.CTkEntry(body, textvariable=self.auth_var, show="*").pack(fill="x", pady=(0, 14))
        action = ctk.CTkFrame(body, fg_color="transparent")
        action.pack(fill="x")
        action.columnconfigure((0, 1, 2), weight=1)
        ctk.CTkButton(action, text="测试连接", fg_color="transparent",
                       command=self._on_test_connection).grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(action, text="保存配置", fg_color="transparent",
                       command=self._save_config_with_status).grid(row=0, column=1, sticky="ew", padx=6)
        ctk.CTkButton(action, text="关闭", fg_color="transparent",
                       command=dialog.destroy).grid(row=0, column=2, sticky="ew")

    def _center_dialog(self, dialog, width, height):
        self.update_idletasks()
        x = self.winfo_x() + max(0, (self.winfo_width() - width) // 2)
        y = self.winfo_y() + max(0, (self.winfo_height() - height) // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")

    def _make_modal_dialog(self, title, width, height):
        dialog = ctk.CTkToplevel(self)
        dialog.title(title)
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        self._center_dialog(dialog, width, height)
        self._set_windows_dark_title_for(dialog, ctk.get_appearance_mode() == "Dark")
        return dialog

    def _set_windows_dark_title_for(self, window, enabled):
        if os.name != "nt":
            return
        try:
            window.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
            value = ctypes.c_int(1 if enabled else 0)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    break
        except Exception:
            pass

    def _toggle_theme(self):
        current = ctk.get_appearance_mode()
        new = "Light" if current == "Dark" else "Dark"
        ctk.set_appearance_mode(new)
        self._update_canvas_colors()
        self._set_windows_dark_title_for(self, new == "Dark")
        self.theme_btn.configure(text="🌙" if new == "Dark" else "☀")
        if self.api_dialog is not None and self.api_dialog.winfo_exists():
            self._set_windows_dark_title_for(self.api_dialog, new == "Dark")
        self._save_config()

    def _apply_prompt_template(self, name, replace=False):
        template = PROMPT_TEMPLATES.get(name)
        if not template:
            return
        current = self.prompt_text.get("1.0", "end").strip()
        new_text = template if replace or not current else f"{current}\n\n{template}"
        self.prompt_text.delete("1.0", "end")
        self.prompt_text.insert("1.0", new_text)
        self._set_status(f"已{'替换' if replace else '插入'}提示词模板：{name}")

    @staticmethod
    def _normalize_size_value(value):
        value = (value or "").strip()
        if value in LEGACY_SIZE_MAP:
            return LEGACY_SIZE_MAP[value]
        if value in SIZE_OPTIONS:
            return value
        parts = value.lower().split("x", 1)
        if len(parts) == 2 and all(part.isdigit() and int(part) > 0 for part in parts):
            return value.lower()
        return LEGACY_SIZE_MAP.get(value, DEFAULT_SIZE)

    @staticmethod
    def _normalize_quality_value(value):
        value = (value or "").strip().lower()
        return value if value in QUALITY_OPTIONS else DEFAULT_QUALITY

    def _load_config(self):
        cfg = {}
        if CONFIG_PATH.exists():
            try:
                cfg = json.loads(CONFIG_PATH.read_text("utf-8"))
            except Exception:
                cfg = {}
        self.api_base_var.set(cfg.get("api_base", DEFAULT_API_BASE))
        self.api_edit_base_var.set(cfg.get("api_edit_base", DEFAULT_API_EDIT_BASE))
        model = cfg.get("model", DEFAULT_MODEL)
        self.model_var.set(model if model and model not in LEGACY_MODELS else DEFAULT_MODEL)
        self.auth_var.set(cfg.get("auth", DEFAULT_AUTH))
        self.size_var.set(self._normalize_size_value(cfg.get("size", DEFAULT_SIZE)))
        self.quality_var.set(self._normalize_quality_value(cfg.get("quality", DEFAULT_QUALITY)))
        style = cfg.get("style", DEFAULT_STYLE)
        self.style_var.set(style if style in STYLE_PRESETS else DEFAULT_STYLE)
        theme = cfg.get("theme", "dark")
        mode = "dark" if theme in ("深色", "dark") else "light"
        ctk.set_appearance_mode("Dark" if mode == "dark" else "Light")
        self.theme_btn.configure(text="🌙" if mode == "dark" else "☀")
        self._update_canvas_colors()

    def _save_config(self):
        cfg = {
            "api_base": self.api_base_var.get().strip(),
            "api_edit_base": self.api_edit_base_var.get().strip(),
            "model": self.model_var.get().strip(),
            "auth": self.auth_var.get().strip(),
            "size": self.size_var.get(),
            "quality": self.quality_var.get(),
            "format": DEFAULT_FORMAT,
            "style": self.style_var.get(),
            "theme": ctk.get_appearance_mode().lower(),
        }
        try:
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
        except Exception:
            pass

    def _save_config_with_status(self):
        self._save_config()
        self._set_status("配置已保存")

    def _update_reference_info(self):
        self.ref_info_var.set("参考图：无" if not self.reference_names else f"参考图：{len(self.reference_names)} 张")
        self._refresh_reference_strip()

    @staticmethod
    def _image_to_data_url(img):
        mode = "RGBA" if "A" in img.getbands() else "RGB"
        b64 = ImageGenerator.image_to_b64(img.convert(mode))
        return f"data:image/png;base64,{b64}"

    def _load_reference_urls_from_paths(self, paths):
        image_urls, names, clean_paths = [], [], []
        for raw_path in paths:
            path = Path(raw_path)
            with Image.open(path) as img:
                image_urls.append(self._image_to_data_url(img))
            names.append(path.name)
            clean_paths.append(path)
        return image_urls, names, clean_paths

    def _set_reference_images(self, image_urls, names, paths=None):
        self.reference_image_urls = list(image_urls)
        self.reference_names = list(names)
        self.reference_paths = list(paths or [])
        self._update_reference_info()

    def _refresh_reference_strip(self):
        if not hasattr(self, "ref_strip"):
            return
        for widget in self.ref_strip.winfo_children():
            widget.destroy()
        self._ref_thumb_refs.clear()
        if not self.reference_paths:
            return
        for idx, path in enumerate(self.reference_paths):
            try:
                img = Image.open(path).convert("RGB")
                thumb = img.resize((76, 76), Image.LANCZOS)
                photo = ImageTk.PhotoImage(thumb)
                self._ref_thumb_refs.append(photo)
                card = ctk.CTkFrame(self.ref_strip, fg_color="transparent", border_width=1, corner_radius=4)
                card.pack(side="left", padx=8, pady=8)
                ctk.CTkLabel(card, image=photo, text="").pack(padx=4, pady=(4, 2))
                close_btn = ctk.CTkButton(card, text="×", width=20, height=20,
                                           fg_color="transparent", hover_color=("gray85", "gray30"),
                                           command=lambda i=idx: self._remove_reference(i))
                close_btn.place(relx=1.0, x=-4, y=4, anchor="ne")
                ctk.CTkLabel(card, text=path.name[:10], font=("Microsoft YaHei UI", 8),
                              text_color=("gray", "gray")).pack(padx=4, pady=(0, 4))
                card.bind("<Button-3>", lambda e, i=idx: self._show_reference_menu(e, i))
            except Exception:
                continue

    def _show_reference_menu(self, event, idx):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="移除这张参考图", command=lambda: self._remove_reference(idx))
        if 0 <= idx < len(self.reference_paths):
            menu.add_command(label="打开图片所在文件夹",
                             command=lambda p=self.reference_paths[idx]: self._open_path_in_folder(p))
        menu.tk_popup(event.x_root + 8, event.y_root + 8)

    def _remove_reference(self, idx):
        if not (0 <= idx < len(self.reference_paths)):
            return
        del self.reference_paths[idx]
        del self.reference_names[idx]
        del self.reference_image_urls[idx]
        self._update_reference_info()

    def _get_request_image_urls(self, include_current=False):
        image_urls = []
        if include_current and self.current_b64:
            image_urls.append(f"data:image/png;base64,{self.current_b64}")
        image_urls.extend(self.reference_image_urls)
        return image_urls

    def _draw_empty_state(self, title="还没有图片", subtitle="输入提示词后点击生成"):
        self.canvas.delete("all")
        mode = ctk.get_appearance_mode().lower()
        text_color = "#111827" if mode == "light" else "#f5f5f5"
        muted_color = "#7c8596" if mode == "light" else "#b3b3b3"
        w = max(self.canvas.winfo_width(), 300)
        h = max(self.canvas.winfo_height(), 200)
        self.canvas.create_text(w // 2, h // 2 - 18, text=title,
                                fill=text_color, font=("Microsoft YaHei UI", 20, "bold"))
        self.canvas.create_text(w // 2, h // 2 + 18, text=subtitle,
                                fill=muted_color, font=("Microsoft YaHei UI", 10))

    def _show_image(self, pil_image):
        self.current_image = pil_image
        self._fit_preview()

    def _fit_preview(self):
        self._zoom_scale = 1.0
        self._pan_x = 0
        self._pan_y = 0
        self._draw_image_on_canvas()

    def _draw_image_on_canvas(self):
        self.canvas.delete("all")
        if self.current_image is None:
            self._draw_empty_state()
            return
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw < 10 or ch < 10:
            return
        iw, ih = self.current_image.size
        fit = min(cw / iw, ch / ih)
        scale = max(0.05, fit * self._zoom_scale)
        new_w = max(1, int(iw * scale))
        new_h = max(1, int(ih * scale))
        resized = self.current_image.resize((new_w, new_h), Image.LANCZOS)
        self._main_photo = ImageTk.PhotoImage(resized)
        x = cw // 2 + self._pan_x
        y = ch // 2 + self._pan_y
        self.canvas.create_image(x, y, image=self._main_photo, anchor="center")

    def _on_canvas_resize(self, _event):
        self._draw_image_on_canvas()

    def _on_canvas_press(self, event):
        self._pan_start = (event.x, event.y)

    def _on_canvas_drag(self, event):
        if self.current_image is None or not self._pan_start:
            return
        dx = event.x - self._pan_start[0]
        dy = event.y - self._pan_start[1]
        self._pan_x += dx
        self._pan_y += dy
        self._pan_start = (event.x, event.y)
        self._draw_image_on_canvas()

    def _on_canvas_release(self, _event):
        self._pan_start = None

    def _on_canvas_zoom(self, event):
        if self.current_image is None:
            return
        if getattr(event, "delta", 0) > 0 or getattr(event, "num", None) == 4:
            self._zoom_scale *= 1.1
        else:
            self._zoom_scale /= 1.1
        self._zoom_scale = min(max(self._zoom_scale, 0.2), 8.0)
        self._draw_image_on_canvas()

    def _show_canvas_menu(self, event):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="打开图片", command=self._on_upload_image)
        menu.add_command(label="保存图片", command=self._on_save_image,
                         state=("normal" if self.current_image is not None else "disabled"))
        menu.add_command(label="打开图片所在文件夹", command=self._open_current_image_folder,
                         state=("normal" if self.current_image_path else "disabled"))
        menu.add_command(label="使用提示词",
                         command=lambda: self._use_prompt_text(self.current_prompt),
                         state=("normal" if self.current_prompt else "disabled"))
        menu.add_command(label="适应窗口", command=self._fit_preview,
                         state=("normal" if self.current_image is not None else "disabled"))
        menu.add_command(label="清空画布", command=self._on_clear,
                         state=("normal" if self.current_image is not None else "disabled"))
        menu.tk_popup(event.x_root + 8, event.y_root + 8)

    def _open_path_in_folder(self, path):
        if not path:
            return
        path = Path(path)
        try:
            if os.name == "nt":
                subprocess.run(["explorer", "/select,", str(path)], check=False)
            else:
                subprocess.run(["xdg-open", str(path.parent)], check=False)
        except Exception:
            pass

    def _open_current_image_folder(self):
        if self.current_image_path:
            self._open_path_in_folder(self.current_image_path)

    def _copy_text(self, text):
        text = (text or "").strip()
        if not text:
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self._set_status("已复制到剪贴板")

    def _use_prompt_text(self, text):
        text = (text or "").strip()
        if not text:
            return
        self.prompt_text.delete("1.0", "end")
        self.prompt_text.insert("1.0", text)
        self._set_status("已填入提示词")

    def _push_undo(self):
        if self.current_b64:
            self._undo_stack.append(self.current_b64)
            self._redo_stack.clear()
            if len(self._undo_stack) > 30:
                self._undo_stack = self._undo_stack[-30:]

    def _on_undo(self):
        if not self._undo_stack:
            self._set_status("没有可撤销的操作")
            return
        if self.current_b64:
            self._redo_stack.append(self.current_b64)
        b64 = self._undo_stack.pop()
        self.current_b64 = b64
        self.current_image = ImageGenerator.b64_to_image(b64)
        self.edit_btn.configure(state="normal")
        self._fit_preview()
        self._set_status("已撤销")

    def _on_redo(self):
        if not self._redo_stack:
            self._set_status("没有可重做的操作")
            return
        if self.current_b64:
            self._undo_stack.append(self.current_b64)
        b64 = self._redo_stack.pop()
        self.current_b64 = b64
        self.current_image = ImageGenerator.b64_to_image(b64)
        self.edit_btn.configure(state="normal")
        self._fit_preview()
        self._set_status("已重做")

    def _add_to_history(self, b64_str, prompt):
        try:
            img = ImageGenerator.b64_to_image(b64_str)
            HISTORY_DIR.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_prompt = "".join(c for c in prompt[:20] if c.isalnum() or c in " _-").strip() or "image"
            filename = f"{ts}_{safe_prompt}.png"
            save_path = HISTORY_DIR / filename
            img.save(save_path, format="PNG")
            self.history_mgr.add(prompt, filename)
            self.current_image_path = save_path
            self._refresh_history()
        except Exception as e:
            self._set_status(f"写入历史失败：{e}")

    def _refresh_history(self):
        if not hasattr(self, "hist_strip"):
            return
        for widget in self.hist_strip.winfo_children():
            widget.destroy()
        self._thumb_refs.clear()
        for idx in range(len(self.history_mgr.records) - 1, -1, -1):
            rec = self.history_mgr.records[idx]
            img_path = self.history_mgr.get_image_path(idx)
            if not img_path or not img_path.exists():
                continue
            try:
                img = Image.open(img_path).convert("RGB")
                thumb = img.resize((78, 78), Image.LANCZOS)
                photo = ImageTk.PhotoImage(thumb)
                self._thumb_refs.append(photo)
                card = ctk.CTkFrame(self.hist_strip, fg_color="transparent", border_width=1, corner_radius=4)
                card.pack(side="left", padx=(0 if idx == len(self.history_mgr.records) - 1 else 8), pady=8)
                lbl = ctk.CTkLabel(card, image=photo, text="", cursor="hand2")
                lbl.pack(padx=6, pady=6)
                lbl.bind("<Button-1>", lambda _e, i=idx: self._load_from_history(i))
                lbl.bind("<Button-3>", lambda e, i=idx: self._show_history_menu(e, i))
            except Exception:
                continue

    def _load_from_history(self, idx):
        rec = self.history_mgr.get_record(idx)
        img_path = self.history_mgr.get_image_path(idx)
        if not rec or not img_path or not img_path.exists():
            return
        img = Image.open(img_path).convert("RGB")
        self.current_b64 = ImageGenerator.image_to_b64(img)
        self.current_image = img
        self.current_prompt = rec.get("prompt", "")
        self.current_image_path = img_path
        self.edit_btn.configure(state="normal")
        self._fit_preview()
        self._set_status("已加载历史图片")

    def _show_history_menu(self, event, idx):
        rec = self.history_mgr.get_record(idx) or {}
        img_path = self.history_mgr.get_image_path(idx)
        prompt = rec.get("prompt", "")
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="复制当时提示词", command=lambda: self._copy_text(prompt),
                         state=("normal" if prompt else "disabled"))
        menu.add_command(label="使用提示词", command=lambda: self._use_prompt_text(prompt),
                         state=("normal" if prompt else "disabled"))
        menu.add_command(label="打开图片所在文件夹", command=lambda: self._open_path_in_folder(img_path),
                         state=("normal" if img_path else "disabled"))
        menu.add_command(label="删除记录", command=lambda: self._delete_from_history(idx))
        menu.tk_popup(event.x_root + 8, event.y_root + 8)

    def _delete_from_history(self, idx):
        if not messagebox.askyesno("确认删除", "确定要删除这条历史记录吗？"):
            return
        img_path = self.history_mgr.get_image_path(idx)
        try:
            if img_path and img_path.exists():
                img_path.unlink()
        except Exception:
            pass
        if 0 <= idx < len(self.history_mgr.records):
            self.history_mgr.records.pop(idx)
        self.history_mgr._save()
        self._refresh_history()
        self._set_status("已删除历史记录")

    def _set_placeholder(self):
        if self._prompt_has_placeholder:
            self.prompt_text.delete("1.0", "end")
            self.prompt_text.insert("1.0", PLACEHOLDER_TEXT)
            self.prompt_text.configure(text_color="gray")

    def _on_prompt_focus_in(self, event=None):
        if self._prompt_has_placeholder:
            self.prompt_text.delete("1.0", "end")
            self._prompt_has_placeholder = False
            self.prompt_text.configure(text_color=("black", "white"))

    def _on_prompt_focus_out(self, event=None):
        text = self.prompt_text.get("1.0", "end").strip()
        if not text:
            self._prompt_has_placeholder = True
            self._set_placeholder()

    def _auto_resize_prompt(self, event=None):
        if self._prompt_has_placeholder:
            return
        line_count = int(self.prompt_text.index("end-1c").split(".")[0])
        new_height = max(5, min(line_count + 1, 20))
        self.prompt_text.configure(height=new_height)

    def _raw_prompt(self):
        if self._prompt_has_placeholder:
            return ""
        return self.prompt_text.get("1.0", "end").strip()

    def _get_prompt(self):
        text = self._raw_prompt()
        if not text:
            return None
        return text + STYLE_PRESETS.get(self.style_var.get(), "")

    def _create_generator(self):
        self._save_config()
        auth_token = self.auth_var.get().strip()
        if auth_token in {"Bearer <token>", "<token>"}:
            auth_token = ""
        return ImageGenerator(self.api_base_var.get(), self.model_var.get(), auth_token,
                                 self.api_edit_base_var.get())

    def _has_auth_token(self):
        token = self.auth_var.get().strip()
        return bool(token and token not in {"Bearer <token>", "<token>"})

    def _on_test_connection(self):
        if not self._has_auth_token():
            messagebox.showwarning("缺少 Token", "请先填写认证 Token")
            return
        self._save_config()
        gen = self._create_generator()
        try:
            with httpx.Client(timeout=10.0, follow_redirects=True, trust_env=False) as client:
                resp = client.get(gen.api_base.rstrip("/"),
                                  headers=gen._headers())
            self._set_status(f"生成接口测试：HTTP {resp.status_code}")
        except Exception as e:
            self._set_status(f"生成接口测试失败：{e}")
        if gen.api_edit_base:
            try:
                with httpx.Client(timeout=10.0, follow_redirects=True, trust_env=False) as client:
                    resp = client.get(gen.api_edit_base.rstrip("/"),
                                      headers=gen._headers())
                self._set_status(f"编辑接口测试：HTTP {resp.status_code}")
            except Exception as e:
                self._set_status(f"编辑接口测试失败：{e}")

    def _set_status(self, msg):
        self.status_var.set(msg)

    def _begin_request(self):
        self._request_seq += 1
        self._active_request_id = self._request_seq
        return self._request_seq

    def _dispatch_if_active(self, request_id, callback, *args):
        if request_id == self._active_request_id:
            callback(*args)

    def _tick_progress(self):
        if not self.is_generating:
            self._progress_job = None
            return
        elapsed = max(0.0, time.time() - self.start_time)
        self.time_var.set(f"处理中  |  已用时 {elapsed:.1f}s")
        self._progress_job = self.after(500, self._tick_progress)

    def _set_generating(self, active):
        self.is_generating = active
        if active:
            self.gen_btn.configure(text="停止生成", fg_color="#dc2626", hover_color="#b91c1c",
                                    text_color="white", command=self._on_stop)
        else:
            self.gen_btn.configure(text="生成图片", fg_color="#2563eb", hover_color="#1d4ed8",
                                    text_color="white", command=self._on_generate)
        self.edit_btn.configure(state="disabled" if active or not self.current_b64 else "normal")
        if active:
            if self._progress_job is None:
                self._progress_job = self.after(500, self._tick_progress)
        else:
            if self._progress_job is not None:
                self.after_cancel(self._progress_job)
                self._progress_job = None
            if self.status_var.get().startswith("正在"):
                self.status_var.set("就绪")

    def _on_generate(self):
        prompt = self._get_prompt()
        if not prompt:
            messagebox.showwarning("提示", "请先输入图片描述文字")
            return
        self.current_prompt = self._raw_prompt()
        gen = self._create_generator()
        reference_urls = self._get_request_image_urls(include_current=False)
        request_id = self._begin_request()
        self._set_generating(True)
        self.start_time = time.time()
        self._set_status("正在生成图片..." if not reference_urls else f"正在生成图片... 已附带 {len(reference_urls)} 张参考图")

        def on_partial(b64, count):
            self.after(0, self._dispatch_if_active, request_id, self._update_partial, b64, count, time.time() - self.start_time)

        def on_done(b64, count):
            self.after(0, self._dispatch_if_active, request_id, self._update_done, b64, count, time.time() - self.start_time)

        def on_error(msg):
            self.after(0, self._dispatch_if_active, request_id, self._update_error, msg)

        gen.generate_stream(
            prompt=prompt,
            size=self._normalize_size_value(self.size_var.get()),
            quality=self.quality_var.get(),
            image_data_urls=reference_urls,
            on_partial=on_partial,
            on_done=on_done,
            on_error=on_error,
        )

    def _on_edit(self):
        prompt = self._get_prompt()
        if not prompt:
            messagebox.showwarning("提示", "请输入修改描述")
            return
        if not self.current_b64:
            messagebox.showwarning("提示", "没有可编辑的图片")
            return
        self.current_prompt = self._raw_prompt()
        gen = self._create_generator()
        image_urls = self._get_request_image_urls(include_current=True)
        request_id = self._begin_request()
        self._push_undo()
        self._set_generating(True)
        self.start_time = time.time()
        self._set_status("正在编辑图片...")

        def on_partial(b64, count):
            self.after(0, self._dispatch_if_active, request_id, self._update_partial, b64, count, time.time() - self.start_time)

        def on_done(b64, count):
            self.after(0, self._dispatch_if_active, request_id, self._update_done, b64, count, time.time() - self.start_time)

        def on_error(msg):
            self.after(0, self._dispatch_if_active, request_id, self._update_error, msg)

        gen.edit_stream(
            prompt=prompt,
            image_data_urls=image_urls,
            size=self._normalize_size_value(self.size_var.get()),
            quality=self.quality_var.get(),
            on_partial=on_partial,
            on_done=on_done,
            on_error=on_error,
        )

    def _require_image(self):
        if not self.current_b64:
            messagebox.showwarning("提示", "请先生成或打开一张图片")
            return False
        return True

    def _run_ai_edit(self, prompt_text, status_msg="正在处理..."):
        if not self._require_image():
            return
        gen = self._create_generator()
        image_urls = self._get_request_image_urls(include_current=True)
        request_id = self._begin_request()
        self._push_undo()
        self._set_generating(True)
        self.start_time = time.time()
        self._set_status(status_msg)

        def on_partial(b64, count):
            self.after(0, self._dispatch_if_active, request_id, self._update_partial, b64, count, time.time() - self.start_time)

        def on_done(b64, count):
            self.after(0, self._dispatch_if_active, request_id, self._update_done, b64, count, time.time() - self.start_time)

        def on_error(msg):
            self.after(0, self._dispatch_if_active, request_id, self._update_error, msg)

        gen.edit_stream(
            prompt=prompt_text,
            image_data_urls=image_urls,
            size=self._normalize_size_value(self.size_var.get()),
            quality=self.quality_var.get(),
            on_partial=on_partial,
            on_done=on_done,
            on_error=on_error,
        )

    def _on_style_transfer(self):
        suffix = STYLE_PRESETS.get(self.style_var.get(), "")
        if not suffix:
            messagebox.showwarning("提示", "请先选择一个风格")
            return
        self._run_ai_edit(f"Transform this image{suffix}. Keep the main subject and composition.",
                          f"正在应用风格：{self.style_var.get()}...")

    def _on_bg_remove(self):
        self._run_ai_edit(
            "Remove the entire background from this image, making it fully transparent. "
            "Keep only the main subject with clean edges. Output as a clean cutout on transparent background.",
            "正在移除背景...")

    def _on_bg_replace(self):
        dialog = self._make_modal_dialog("背景替换", 420, 190)
        body = ctk.CTkFrame(dialog, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=14)
        ctk.CTkLabel(body, text="描述新背景", anchor="w").pack(fill="x", pady=(0, 4))
        entry = ctk.CTkTextbox(body, height=3, wrap="word", font=("Microsoft YaHei UI", 10))
        entry.pack(fill="x", pady=(0, 12))
        entry.insert("1.0", "a sunny beach with ocean waves")

        def do_replace():
            desc = entry.get("1.0", "end").strip()
            if not desc:
                return
            dialog.destroy()
            self._run_ai_edit(
                f"Replace the background of this image with: {desc}. "
                f"Keep the main subject exactly as is, only change the background.",
                "正在替换背景...")

        ctk.CTkButton(body, text="替换背景", fg_color="#2563eb", hover_color="#1d4ed8",
                       text_color="white", command=do_replace).pack(fill="x")

    def _on_upscale(self):
        self._run_ai_edit(
            "Upscale this image to higher resolution. Enhance details, sharpen edges, "
            "and improve overall quality while maintaining the exact same composition and content.",
            "正在放大图片...")

    def _on_compare(self):
        if self.current_image is None:
            self._set_status("没有当前图片可对比")
            return
        if self._compare_image is None:
            self._compare_image = self.current_image.copy()
            self._set_status("已记录当前图片为对比基准")
            return
        before = self._compare_image
        after = self.current_image
        dialog = self._make_modal_dialog("前后对比", 1100, 620)
        left = ctk.CTkFrame(dialog, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        right = ctk.CTkFrame(dialog, fg_color="transparent")
        right.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        ctk.CTkLabel(left, text="修改前").pack()
        ctk.CTkLabel(right, text="修改后").pack()
        c1 = tk.Canvas(left, highlightthickness=0)
        c1.pack(fill="both", expand=True)
        c2 = tk.Canvas(right, highlightthickness=0)
        c2.pack(fill="both", expand=True)
        mode = ctk.get_appearance_mode().lower()
        bg = CANVAS_BG.get(mode, CANVAS_BG["dark"])
        c1.configure(bg=bg)
        c2.configure(bg=bg)

        def draw(canvas, img):
            canvas.update_idletasks()
            cw = max(canvas.winfo_width(), 200)
            ch = max(canvas.winfo_height(), 200)
            scale = min(cw / img.size[0], ch / img.size[1])
            resized = img.resize((max(1, int(img.size[0] * scale)), max(1, int(img.size[1] * scale))), Image.LANCZOS)
            photo = ImageTk.PhotoImage(resized)
            canvas._photo = photo
            canvas.create_image(cw // 2, ch // 2, image=photo, anchor="center")

        dialog.after(80, lambda: draw(c1, before))
        dialog.after(80, lambda: draw(c2, after))
        self._compare_image = None

    def _on_image_info(self):
        if self.current_image is None:
            self._set_status("没有当前图片")
            return
        img = self.current_image
        info = [
            f"尺寸：{img.size[0]} x {img.size[1]}",
            f"模式：{img.mode}",
            f"请求尺寸：{self.size_var.get()}",
            f"质量：{self.quality_var.get()}",
            f"风格：{self.style_var.get()}",
            f"模型：{self.model_var.get()}",
        ]
        if self.reference_image_urls:
            info.append(f"参考图：{len(self.reference_image_urls)} 张")
        messagebox.showinfo("图片信息", "\n".join(info))

    def _update_partial(self, b64, count, elapsed):
        try:
            self.current_b64 = b64
            self.current_image = ImageGenerator.b64_to_image(b64)
            self.edit_btn.configure(state="normal")
            self.time_var.set(f"处理中  |  第 {count} 次返回  |  {elapsed:.1f}s")
            self._draw_image_on_canvas()
            self._set_status(f"正在处理... 已收到第 {count} 次返回")
        except Exception:
            pass

    def _update_done(self, b64, count, elapsed):
        try:
            self.current_b64 = b64
            self.current_image = ImageGenerator.b64_to_image(b64)
            self.edit_btn.configure(state="normal")
            self.time_var.set(f"完成  |  共 {count} 次返回  |  {elapsed:.1f}s")
            self._fit_preview()
            self._set_status(f"处理完成，用时 {elapsed:.1f}s")
            self._add_to_history(b64, self.current_prompt or self._raw_prompt() or "无提示词")
        finally:
            self._active_request_id = None
            self._set_generating(False)

    def _update_error(self, msg):
        self._active_request_id = None
        self._set_generating(False)
        self._set_status(f"请求失败：{msg[:80]}")
        messagebox.showerror("请求失败", msg[:500])

    def _on_upload_image(self):
        path = filedialog.askopenfilename(
            title="打开图片用于编辑",
            filetypes=[("图片文件", "*.png *.jpg *.jpeg *.webp *.bmp"), ("所有文件", "*.*")])
        if not path:
            return
        img = Image.open(path).convert("RGB")
        self._push_undo()
        self.current_b64 = ImageGenerator.image_to_b64(img)
        self.current_image = img
        self.current_image_path = Path(path)
        self.current_prompt = ""
        self.edit_btn.configure(state="normal")
        self._fit_preview()
        self._set_status(f"已打开图片：{Path(path).name}")

    def _on_upload_multi_images(self):
        paths = filedialog.askopenfilenames(
            title="选择参考图",
            filetypes=[("图片文件", "*.png *.jpg *.jpeg *.webp *.bmp"), ("所有文件", "*.*")])
        if not paths:
            return
        image_urls, names, clean_paths = self._load_reference_urls_from_paths(paths)
        self._set_reference_images(
            [*self.reference_image_urls, *image_urls],
            [*self.reference_names, *names],
            [*self.reference_paths, *clean_paths])
        self._set_status(f"已添加 {len(clean_paths)} 张参考图")

    def _on_clear_references(self):
        self._set_reference_images([], [], [])
        self._set_status("已清空参考图")

    def _on_save_image(self):
        if self.current_image is None:
            messagebox.showwarning("提示", "没有可保存的图片")
            return
        path = filedialog.asksaveasfilename(
            title="保存图片", defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg"), ("WebP", "*.webp")])
        if not path:
            return
        fmt = Path(path).suffix.lstrip(".").upper()
        if fmt == "JPG":
            fmt = "JPEG"
        self.current_image.save(path, format=fmt, quality=95)
        self.current_image_path = Path(path)
        self._set_status(f"已保存：{Path(path).name}")

    def _on_clear(self):
        self.current_image = None
        self.current_b64 = None
        self.current_image_path = None
        self.current_prompt = ""
        self._main_photo = None
        self.edit_btn.configure(state="disabled")
        self._draw_empty_state()
        self._set_status("已清空")

    def _on_stop(self):
        self._active_request_id = None
        self._set_generating(False)
        self._set_status("已停止，本次结果将被忽略")

    def _on_close(self):
        self._save_config()
        self.destroy()


if __name__ == "__main__":
    app = App()
    app.mainloop()