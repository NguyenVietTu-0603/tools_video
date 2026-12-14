from __future__ import annotations

import math
import json
import os
import shutil
import sys
import threading
import tkinter as _tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, simpledialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageOps, ImageTk

from studio.api import ApiError, Factory
from studio.ai_planner import AIPlannerPage, video_job_from_storyboard
from studio.sidebar import ProjectSidebar
from studio.project_home import ProjectHome, CreateProjectDialog
from studio.job import (
    DEFAULT_VIDEO_MODE, VIDEO_MODES, Job, load_job, save_job,
)
from studio import projects as P
from studio import settings as S
from studio import theme as T


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _default_out() -> Path:
    return Path.home() / "Documents" / "StudioChuoiShot"


APP_DIR = _app_dir()
DEFAULT_OUT = _default_out()


class StepBar(ctk.CTkFrame):
    """Animated overall progress bar."""

    def __init__(self, parent):
        super().__init__(parent, fg_color=T.PANEL, corner_radius=10)
        self._frac = 0.0
        self._target = 0.0
        self._anim_id = None
        self._build()

    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(14, 4))
        self.pct_lbl = ctk.CTkLabel(hdr, text="0%", font=("Segoe UI", 22, "bold"),
                                    text_color=T.GOLD, width=60)
        self.pct_lbl.pack(side="left")
        self.state_lbl = ctk.CTkLabel(hdr, text="Chưa chạy", font=("Segoe UI", 12),
                                      text_color=T.MUTED)
        self.state_lbl.pack(side="left", padx=14)
        self.bar_frame = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=6, height=28)
        self.bar_frame.pack(fill="x", padx=16, pady=6)
        self.bar_frame.pack_propagate(False)
        self.bar_inner = ctk.CTkFrame(self.bar_frame, fg_color=T.GOLD, corner_radius=4)
        self.bar_inner.place(x=0, y=2, relheight=1.0, relwidth=0.0)

    def set(self, frac, state="running"):
        self._target = max(0.0, min(1.0, frac))
        text = {
            "idle": "Chưa chạy",
            "running": "Đang tạo",
            "queued": "Đang gửi",
            "success": "Hoàn thành",
            "failed": "Không xong",
            "needs_edit": "Cần chỉnh sửa",
        }.get(state, state)
        self.state_lbl.configure(text=text)
        if self._anim_id is None:
            self._animate()

    def _animate(self):
        diff = self._target - self._frac
        if abs(diff) < 0.005:
            self._frac = self._target
            self._paint()
            self._anim_id = None
            if self._target >= 1.0:
                return
            self.after(30, self._animate)
            return
        self._frac += diff * 0.18
        self._paint()
        self._anim_id = self.after(16, self._animate)

    def _paint(self):
        pct = int(self._frac * 100)
        self.pct_lbl.configure(text=f"{pct}%")
        self.bar_inner.place(relwidth=self._frac)


class _Lightbox(ctk.CTkToplevel):
    def __init__(self, parent, path, kind):
        super().__init__(parent)
        self.title(path.name)
        self.configure(fg_color=T.BG)
        self.geometry("700x600")
        self.transient(parent)
        self.grab_set()
        try:
            if kind == "video":
                import vlc
                inst = vlc.Instance()
                player = inst.media_player_new(str(path))
                media = inst.media_new(str(path))
                player.set_media(media)
                frame = ctk.CTkFrame(self, fg_color=T.BG)
                frame.pack(fill="both", expand=True)
                hwin = int(frame.winfo_id())
                player.set_hwnd(hwin)
                player.play()
                self._player = player
                ctk.CTkButton(self, text="Đóng", fg_color=T.LINE,
                              command=lambda: (player.stop(), self.destroy())).pack(pady=6)
            else:
                raw = Image.open(path)
                max_w, max_h = 640, 520
                ratio = min(max_w / raw.width, max_h / raw.height)
                size = (int(raw.width * ratio), int(raw.height * ratio))
                img = ImageOps.fit(raw, size, Image.LANCZOS)
                ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=size)
                ctk.CTkLabel(self, image=ctk_img, text="").pack(padx=20, pady=20)
                ctk.CTkButton(self, text="Đóng", fg_color=T.LINE,
                              command=self.destroy).pack(pady=6)
        except Exception:
            ctk.CTkLabel(self, text=f"Không xem trước được: {path.name}\nMở bằng ứng dụng mặc định.",
                         text_color=T.MUTED, wraplength=540).pack(pady=40, padx=30)
            ctk.CTkButton(self, text="Mở file", fg_color=T.LINE,
                          command=lambda: os.startfile(str(path))).pack(pady=6)


class StudioApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.title("Studio chuỗi shot")
        self.geometry("1400x880")
        self.minsize(1200, 720)
        self.configure(fg_color=T.BG)

        self.job = Job(output_dir=str(DEFAULT_OUT))
        self.running = False
        self.active_video_shots: set[int] = set()
        self._job_lock = threading.RLock()
        self._thumbs: list = []
        self._media_refs: list = []
        self.cfg = S.load()
        self.project_dir: Path | None = None
        self.project_name = "Dự án"
        self.shot_phase: list[str] = ["chờ"]
        self.shot_status_labels: list = []
        self.video_prompts: dict[int, ctk.CTkTextbox] = {}
        self.input_thumbs: dict[tuple[int, str], ctk.CTkFrame] = {}
        self.batch_run_buttons: dict[int, ctk.CTkButton] = {}
        self.catalog: dict = {"models": [], "labels": [], "rules": []}
        self.catalog_loaded = False
        self._view_phase = "frames"

        self._build()
        self._refresh_all()
        self._show_home()
        self._connection_busy = False
        self.after(200, self._check_connection)
        self.after(30000, self._connection_tick)
        self.protocol("WM_DELETE_WINDOW", self._close_app)

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 8}

        header = ctk.CTkFrame(self, fg_color=T.BG, height=56)
        header.pack(fill="x", padx=16, pady=(12, 0))
        ctk.CTkLabel(header, text="Phòng tối", font=T.FONT_TITLE,
                     text_color=T.GOLD).pack(side="left")
        ctk.CTkLabel(header, text="Chuỗi shot trên máy · file lưu ổ đĩa của bạn",
                     font=T.FONT_SMALL, text_color=T.MUTED).pack(side="left", padx=16)
        ctk.CTkButton(header, text="Quản lý dự án", command=self._show_home,
                      fg_color=T.LINE, width=150).pack(side="right")

        body = ctk.CTkFrame(self, fg_color=T.BG)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        body.grid_columnconfigure(0, weight=0, minsize=230)
        body.grid_columnconfigure(1, weight=2, minsize=760)
        body.grid_columnconfigure(2, weight=0, minsize=230)
        body.grid_rowconfigure(0, weight=1)

        self.col_shots = ProjectSidebar(
            body, on_create=self._new_project, on_select=self._switch_project,
            on_settings=self._project_settings, on_results=self._project_results,
            on_connect=self._open_connect, on_check=self._check_connection,
        )
        self.col_center = ctk.CTkFrame(body, fg_color=T.PANEL, corner_radius=10)
        self.col_run = ctk.CTkFrame(body, fg_color=T.PANEL, corner_radius=10)

        self.col_shots.grid(row=0, column=0, sticky="nsew", **pad)
        self.col_center.grid(row=0, column=1, sticky="nsew", **pad)
        self.col_run.grid(row=0, column=2, sticky="nsew", **pad)

        self._build_center()
        self._build_run()

        self.project_home = ProjectHome(body, self._switch_project,
                                        self._delete_project_card, self._new_project)
        self.ai_workspace = AIPlannerPage(
            body, self._factory, self._create_production_project,
        )
        self.development = ctk.CTkFrame(body, fg_color=T.PANEL, corner_radius=10)
        self.development_title = ctk.CTkLabel(self.development, text="",
                                              font=("Georgia", 28), text_color=T.GOLD)
        self.development_title.pack(pady=(100, 16))
        ctk.CTkLabel(self.development, text="Đang phát triển", font=("Segoe UI", 20)).pack(pady=10)
        ctk.CTkLabel(self.development,
                     text="Dự án đã được lưu. Không gian làm việc cho workflow này sẽ được bổ sung sau.",
                     wraplength=560, text_color=T.MUTED).pack(padx=30, pady=12)
        ctk.CTkButton(self.development, text="Quay về quản lý dự án", command=self._show_home,
                      fg_color=T.LINE).pack(pady=22)

    def _build_center(self) -> None:
        box = self.col_center
        box.grid_columnconfigure(0, weight=1)
        box.grid_rowconfigure(1, weight=1)

        self.step_bar = StepBar(box)
        self.step_bar.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 8))

        self.center_content = ctk.CTkScrollableFrame(box, fg_color="transparent")
        self.center_content.grid(row=1, column=0, sticky="nsew", padx=8, pady=(4, 8))

        ctk.CTkLabel(self.center_content, text="Input theo từng shot", font=T.FONT_HEAD,
                     text_color=T.GOLD, anchor="w").pack(fill="x", padx=8, pady=(4, 6))
        self.input_area = ctk.CTkFrame(self.center_content, fg_color=T.PANEL, corner_radius=8)
        self.input_area.pack(fill="x", padx=6, pady=(0, 8))

        self.result_area = ctk.CTkFrame(self.center_content, fg_color=T.BG, corner_radius=8)
        self.result_area.pack(fill="x", padx=8, pady=(4, 8))
        self.result_area.grid_columnconfigure(0, weight=1)
        self.result_area.grid_rowconfigure(0, weight=0)
        self.result_area.grid_rowconfigure(1, weight=0)

        img_row = ctk.CTkFrame(self.result_area, fg_color=T.BG)
        img_row.grid(row=0, column=0, sticky="ew", padx=10, pady=(12, 6))
        img_row.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(img_row, text="Ảnh đầu ra", text_color=T.GOLD, font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, sticky="w", padx=(0, 10))
        self.img_scroll = ctk.CTkScrollableFrame(img_row, fg_color=T.PANEL, corner_radius=8,
                                                  height=180, orientation="horizontal")
        self.img_scroll.grid(row=0, column=1, sticky="ew")

        vid_row = ctk.CTkFrame(self.result_area, fg_color=T.BG)
        vid_row.grid(row=1, column=0, sticky="ew", padx=10, pady=(6, 14))
        vid_row.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(vid_row, text="Video đầu ra", text_color=T.GOLD, font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, sticky="w", padx=(0, 10))
        self.vid_scroll = ctk.CTkScrollableFrame(vid_row, fg_color=T.PANEL, corner_radius=8,
                                                  height=180, orientation="horizontal")
        self.vid_scroll.grid(row=0, column=1, sticky="ew")

    def _build_run(self) -> None:
        box = self.col_run
        self.run_title = self._label(box, "Cấu hình video")
        self.run_title.pack(anchor="w", padx=14, pady=(14, 6))

        form = ctk.CTkFrame(box, fg_color="transparent")
        form.pack(fill="x", padx=14)
        self.model_box = ctk.CTkComboBox(
            form, values=["2.6"], fg_color=T.BG, border_color=T.LINE,
            button_color=T.GOLD, text_color=T.CREAM, state="readonly",
            command=self._on_default_model,
        )
        self.duration = ctk.CTkComboBox(
            form, values=["5s", "10s"], fg_color=T.BG, border_color=T.LINE,
            button_color=T.GOLD, text_color=T.CREAM, state="readonly",
            command=lambda _: self._on_video_setting_change("duration"),
        )
        self.aspect = ctk.CTkComboBox(
            form, values=["16:9", "9:16", "1:1"], fg_color=T.BG, border_color=T.LINE,
            button_color=T.GOLD, text_color=T.CREAM, state="readonly",
            command=lambda _: self._on_video_setting_change("aspect"),
        )
        self.resolution = ctk.CTkComboBox(
            form, values=["720p", "1080p"], fg_color=T.BG, border_color=T.LINE,
            button_color=T.GOLD, text_color=T.CREAM, state="readonly",
            command=lambda _: self._on_video_setting_change("resolution"),
        )
        fields = (("Model", self.model_box), ("Thời lượng", self.duration),
                  ("Tỉ lệ", self.aspect), ("Độ phân giải", self.resolution))
        for lbl, w in fields:
            ctk.CTkLabel(form, text=lbl, text_color=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", pady=(6, 0))
            w.pack(fill="x")
        self.catalog_notice = ctk.CTkLabel(
            form, text="", text_color=T.WARN, font=T.FONT_SMALL,
            wraplength=210, justify="left",
        )
        self.catalog_notice.pack(fill="x", pady=(6, 0))

        self.btn_run = ctk.CTkButton(box, text="Chạy chuỗi", fg_color=T.GOLD, text_color=T.BG,
                                     hover_color="#d4b584", command=self._start_run)
        self.btn_run.pack(fill="x", padx=14, pady=(14, 4))
        self.btn_resume = ctk.CTkButton(box, text="Tiếp tục", fg_color=T.LINE,
                                        hover_color="#3a322c", command=self._resume)
        self.btn_resume.pack(fill="x", padx=14, pady=4)

        ctk.CTkLabel(box, text="Nhật ký", text_color=T.MUTED, font=T.FONT_SMALL).pack(
            anchor="w", padx=14, pady=(16, 4))
        self.log_box = ctk.CTkTextbox(box, fg_color=T.BG, font=T.FONT_LOG, height=200)
        self.log_box.pack(fill="x", padx=14, pady=(0, 14))

    # ── Shots ──────────────────────────────────────────────────────

    def _render_shot_inputs(self) -> None:
        for w in self.input_area.winfo_children():
            w.destroy()
        self.video_prompts = {}
        self.input_thumbs = {}
        self.shot_status_labels = []
        self.batch_run_buttons = {}
        project_dir = getattr(self, "project_dir", None)
        workflow = P.workflow(project_dir) if project_dir else "transition_video"
        is_video_project = workflow in P.VIDEO_WORKFLOWS
        mode = self.job.video_mode
        if is_video_project:
            ctk.CTkLabel(
                self.input_area, text=VIDEO_MODES.get(mode, VIDEO_MODES[DEFAULT_VIDEO_MODE]),
                text_color=T.GOLD, anchor="w", wraplength=800,
            ).pack(fill="x", padx=12, pady=(10, 4))
        colors = (
            "#33251d", "#273026", "#252b36", "#342530", "#323021",
            "#20302f", "#332822", "#29283a", "#36302a", "#203239",
        )
        for index, shot in enumerate(self.job.shots):
            card = ctk.CTkFrame(
                self.input_area, fg_color=colors[index % len(colors)],
                border_width=1, border_color=T.LINE, corner_radius=10,
            )
            card.pack(fill="x", padx=4, pady=5)
            heading = ctk.CTkFrame(card, fg_color="transparent")
            heading.pack(fill="x", padx=10, pady=(8, 4))
            ctk.CTkLabel(
                heading, text=f"{'Video' if workflow == 'batch_video' else 'Shot'} {index + 1}",
                font=("Georgia", 14),
                text_color=T.CREAM, anchor="w",
            ).pack(side="left")
            phase = shot.status if is_video_project and workflow == "batch_video" else (
                self.shot_phase[index] if index < len(self.shot_phase) else "chờ"
            )
            status_text = {
                "xong": "Đã hoàn thành",
                "đang chạy": "Đang xử lý",
                "lỗi": "Cần sửa",
                "success": "Đã hoàn thành",
                "running": "Đang xử lý",
                "failed": "Cần sửa",
                "needs_edit": "Cần chỉnh sửa",
            }.get(phase, "Chờ")
            status_color = T.OK if phase in {"xong", "success"} else T.GOLD if phase in {"đang chạy", "running"} else T.WARN if phase in {"lỗi", "failed", "needs_edit"} else T.MUTED
            status = ctk.CTkLabel(heading, text=status_text, text_color=status_color)
            status.pack(side="right")
            self.shot_status_labels.append(status)
            if workflow == "batch_video":
                button = ctk.CTkButton(
                    heading, text=self._batch_button_text(shot.status),
                    width=110, height=28, fg_color=T.GOLD, text_color=T.BG,
                    command=lambda i=index: self._start_batch_shot(i),
                )
                button.pack(side="right", padx=(0, 10))
                self.batch_run_buttons[index] = button

            columns = ctk.CTkFrame(card, fg_color="transparent")
            columns.pack(fill="x", padx=6, pady=(0, 8))
            for column in range(3):
                columns.grid_columnconfigure(column, weight=1, uniform="shot-input")
            if not is_video_project and index == 0:
                self._build_input_row(
                    columns, "Ảnh đầu", "start", shot, index, 0,
                    reference_suggestions=shot.reference_suggestions,
                )
            elif not is_video_project:
                self._build_linked_start_row(columns, index, 0)
            elif mode != "text_to_video":
                self._build_input_row(
                    columns, "Ảnh tham chiếu", "start", shot, index, 0,
                    show_prompt=mode == "edit_start_end_to_video",
                    reference_suggestions=shot.reference_suggestions,
                )
            if not is_video_project or mode in {"start_end_to_video", "edit_start_end_to_video"}:
                self._build_input_row(
                    columns, "Ảnh cuối", "end", shot, index, 1,
                    show_prompt=not is_video_project or mode == "edit_start_end_to_video",
                    reference_suggestions=shot.reference_suggestions,
                )
            prompt_column = 0 if is_video_project and mode == "text_to_video" else (
                1 if is_video_project and mode == "image_to_video" else 2
            )
            prompt_span = 3 if is_video_project and mode == "text_to_video" else (
                2 if is_video_project and mode == "image_to_video" else 1
            )
            self._build_prompt_row(columns, shot, index, prompt_column, prompt_span)

    def _build_linked_start_row(self, parent, shot_index, column):
        wrap = ctk.CTkFrame(parent, fg_color=T.PANEL, corner_radius=6)
        wrap.grid(row=0, column=column, sticky="nsew", padx=4, pady=4)
        ctk.CTkLabel(
            wrap, text="Ảnh đầu · tự động", text_color=T.GOLD,
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", padx=8, pady=(8, 2))
        ctk.CTkLabel(
            wrap, text=f"Dùng ảnh cuối Shot {shot_index}",
            text_color=T.CREAM, wraplength=220, justify="left",
        ).pack(anchor="w", padx=8, pady=(4, 8))

    def _build_input_row(
        self, parent, title, kind, shot, shot_index, column, show_prompt=True,
        reference_suggestions=None,
    ):
        spec = shot.start if kind == "start" else shot.end
        wrap = ctk.CTkFrame(parent, fg_color=T.PANEL, corner_radius=6)
        wrap.grid(row=0, column=column, sticky="nsew", padx=4, pady=4)
        ctk.CTkLabel(wrap, text=title, text_color=T.GOLD,
                     font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=8, pady=(8, 2))
        for suggestion in reference_suggestions or []:
            queries = " · ".join(suggestion.search_queries)
            details = [suggestion.name, suggestion.description]
            details = [item for item in details if item]
            text = " — ".join(details)
            if queries:
                text = f"{text}\nTừ khóa tìm kiếm: {queries}" if text else queries
            else:
                text = f"{text}\nChưa có từ khóa tìm kiếm." if text else "Chưa có từ khóa tìm kiếm."
            ctk.CTkLabel(
                wrap,
                text=f"Đề xuất tham chiếu · từ khóa, chưa có ảnh\n{text}",
                text_color=T.MUTED, anchor="w", justify="left", wraplength=220,
            ).pack(fill="x", padx=8, pady=(3, 5))
        if show_prompt:
            cards_frame = ctk.CTkFrame(wrap, fg_color="transparent")
            cards_frame.pack(fill="x", padx=4, pady=(0, 4))
            generating_frame = spec.mode == "generate"
            prompt_label = (
                "Prompt tạo khung ảnh"
                if generating_frame else
                "Prompt chỉnh (nếu bỏ trống giữ nguyên ảnh)"
            )
            prompt_placeholder = (
                "Nhập prompt tạo khung ảnh…"
                if generating_frame else
                "Nhập prompt chỉnh khung…"
            )
            ctk.CTkLabel(cards_frame, text=prompt_label,
                         text_color=T.MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=4)
            prompt = ctk.CTkEntry(cards_frame, placeholder_text=prompt_placeholder,
                                   fg_color=T.PANEL, text_color=T.CREAM, border_color=T.LINE)
            prompt.pack(fill="x", padx=4, pady=(2, 6))
            prompt.insert(0, spec.prompt)
            prompt.bind(
                "<KeyRelease>",
                lambda e, i=shot_index, k=kind: self._update_image_prompt(i, k, e.widget.get()),
            )
        imgs = ctk.CTkFrame(wrap, fg_color="transparent")
        imgs.pack(fill="x", padx=6, pady=(0, 4))
        ctk.CTkButton(
            imgs, text="+ Ảnh", width=70, fg_color=T.GOLD, text_color=T.BG,
            command=lambda k=kind, i=shot_index: self._pick_images(k, i),
        ).pack(side="left")
        ctk.CTkButton(
            imgs, text="Xóa", width=55, fg_color=T.WARN,
            command=lambda k=kind, i=shot_index: self._clear_images(k, i),
        ).pack(side="left", padx=6)
        thumb_box = ctk.CTkFrame(wrap, fg_color="transparent")
        thumb_box.pack(fill="x", padx=6, pady=(0, 8))
        self.input_thumbs[(shot_index, kind)] = thumb_box
        self._render_input_thumbs(thumb_box, spec)

    def _build_prompt_row(self, parent, shot, shot_index, column, columnspan=1):
        wrap = ctk.CTkFrame(parent, fg_color=T.PANEL, corner_radius=6)
        wrap.grid(row=0, column=column, columnspan=columnspan, sticky="nsew", padx=4, pady=4)
        ctk.CTkLabel(wrap, text="Prompt video", text_color=T.GOLD,
                     font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=8, pady=(8, 2))
        prompt = ctk.CTkTextbox(
            wrap, height=110, fg_color=T.BG, text_color=T.CREAM,
            border_color=T.LINE, border_width=1,
        )
        prompt.pack(fill="both", expand=True, padx=6, pady=(2, 8))
        prompt.insert("1.0", shot.video_prompt)
        self.video_prompts[shot_index] = prompt
        prompt.bind("<KeyRelease>", lambda _event, i=shot_index: self._save_prompt(i))

    def _render_input_thumbs(self, parent, spec):
        for w in parent.winfo_children():
            w.destroy()
        if not spec.paths:
            ctk.CTkLabel(parent, text="Chưa chọn ảnh", text_color=T.MUTED, font=("Segoe UI", 9)).pack(
                anchor="w")
            return
        for p in spec.paths[:4]:
            try:
                img = Image.open(p)
                img.thumbnail((T.THUMB_IN, T.THUMB_IN))
                ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
                self._thumbs.append(ctk_img)
                ctk.CTkLabel(parent, image=ctk_img, text="").pack(side="left", padx=3)
            except OSError:
                ctk.CTkLabel(parent, text=Path(p).name, text_color=T.MUTED,
                             font=("Segoe UI", 8)).pack(side="left", padx=3)

    # ── Output gallery ─────────────────────────────────────────────

    def _render_gallery(self) -> None:
        for w in self.img_scroll.winfo_children():
            w.destroy()
        for w in self.vid_scroll.winfo_children():
            w.destroy()
        folder = Path(self.job.output_dir) if self.job.output_dir else None
        if not folder or not folder.is_dir():
            return
        items = P.outputs(folder)
        if not items:
            ctk.CTkLabel(self.img_scroll, text="Chưa có ảnh đầu ra", text_color=T.MUTED).pack(padx=12)
            ctk.CTkLabel(self.vid_scroll, text="Chưa có video đầu ra", text_color=T.MUTED).pack(padx=12)
            return
        for path in items:
            sfx = path.suffix.lower()
            is_vid = sfx == ".mp4"
            box = self.vid_scroll if is_vid else self.img_scroll
            card = ctk.CTkFrame(box, fg_color=T.BG, corner_radius=6, width=(
                T.THUMB_OUT_VIDEO if is_vid else T.THUMB_OUT_IMG), height=120)
            card.pack(side="left", padx=6, pady=8)
            card.pack_propagate(False)
            if is_vid:
                try:
                    cap = None
                    try:
                        import cv2
                        cap = cv2.VideoCapture(str(path))
                        ret, frame = cap.read()
                        if ret:
                            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                            img = Image.fromarray(frame).resize((T.THUMB_OUT_VIDEO, 90))
                            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
                            self._media_refs.append(ctk_img)
                            ctk.CTkLabel(card, image=ctk_img, text="").pack(pady=4)
                    except Exception:
                        ctk.CTkLabel(card, text="▶ Video", text_color=T.GOLD).pack(pady=20)
                    finally:
                        if cap:
                            cap.release()
                except Exception:
                    ctk.CTkLabel(card, text="▶ Video", text_color=T.GOLD).pack(pady=20)
            else:
                try:
                    img = Image.open(path)
                    img.thumbnail((T.THUMB_OUT_IMG, 100))
                    ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
                    self._media_refs.append(ctk_img)
                    ctk.CTkLabel(card, image=ctk_img, text="").pack(pady=4)
                except OSError:
                    pass
            ctk.CTkLabel(card, text=path.name, text_color=T.MUTED, font=("Segoe UI", 9)).pack()
            ctk.CTkButton(card, text="Mở rộng", width=90, fg_color=T.LINE, height=26,
                          command=lambda p=path, v=is_vid: self._lightbox(p, v)).pack(pady=(2, 8))

    def _lightbox(self, path, is_video):
        _Lightbox(self, path, "video" if is_video else "image")

    # ── Progress / status ──────────────────────────────────────────

    def _paint_status(self) -> None:
        n = max(1, self.job.shot_count)
        done = self.shot_phase.count("xong")
        running = "đang chạy" in self.shot_phase
        frac = done / n
        if running:
            frac = min(0.95, (done + 0.4) / n)
        if self.job.status == "success":
            frac = 1
        self.step_bar.set(frac, self.job.status)
        self._update_shot_statuses()
        if self.job.status in {"success", "failed", "needs_edit"}:
            self.after(0, self._render_gallery)

    # ── Helpers ────────────────────────────────────────────────────

    def _label(self, parent, text, gold=False):
        return ctk.CTkLabel(parent, text=text, font=T.FONT_HEAD if gold else T.FONT_UI,
                            text_color=T.GOLD if gold else T.CREAM, anchor="w")

    def _update_shot_statuses(self) -> None:
        for index, label in enumerate(self.shot_status_labels):
            phase = self.shot_phase[index] if index < len(self.shot_phase) else "chờ"
            text = {
                "xong": "Đã hoàn thành",
                "đang chạy": "Đang xử lý",
                "lỗi": "Cần sửa",
            }.get(phase, "Chờ")
            color = T.OK if phase == "xong" else T.GOLD if phase == "đang chạy" else T.WARN if phase == "lỗi" else T.MUTED
            label.configure(text=text, text_color=color)

    def _spec(self, kind: str, shot_index: int):
        shot = self.job.shots[shot_index]
        return shot.start if kind == "start" else shot.end

    def _update_image_prompt(self, shot_index: int, kind: str, prompt: str) -> None:
        spec = self._spec(kind, shot_index)
        spec.prompt = prompt
        spec.mode = "generate" if prompt.strip() else "keep"

    def _save_prompt(self, shot_index: int) -> None:
        prompt = self.video_prompts.get(shot_index)
        if prompt:
            self.job.shots[shot_index].video_prompt = prompt.get("1.0", "end").strip()

    def _pick_images(self, kind: str, shot_index: int) -> None:
        paths = filedialog.askopenfilenames(title="Chọn ảnh",
                                            filetypes=[("Ảnh", "*.png;*.jpg;*.jpeg;*.webp;*.bmp"), ("Tất cả", "*.*")])
        if not paths:
            return
        spec = self._spec(kind, shot_index)
        spec.paths = list(paths)
        self._render_input_thumbs(self.input_thumbs[(shot_index, kind)], spec)

    def _clear_images(self, kind: str, shot_index: int) -> None:
        spec = self._spec(kind, shot_index)
        spec.paths = []
        self._render_input_thumbs(self.input_thumbs[(shot_index, kind)], spec)

    def _sync_settings(self, _=None) -> None:
        self.job.duration = self.duration.get()
        self.job.aspect = self.aspect.get()
        self.job.resolution = self.resolution.get()

    def _log(self, msg: str) -> None:
        self.job.log.append(msg)
        self._ingest_status(msg)
        self.after(0, self._paint_status)
        self.after(0, self._append_log, msg)

    def _append_log(self, msg):
        self.log_box.insert("end", f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n")
        self.log_box.see("end")

    def _ingest_status(self, msg: str) -> None:
        n = self.job.shot_count
        while len(self.shot_phase) < n:
            self.shot_phase.append("chờ")
        self.shot_phase = self.shot_phase[:n]
        low = msg.lower()
        for i in range(n):
            tag = f"shot {i + 1}"
            if tag in low:
                if "xong" in low or "đã tải" in low:
                    self.shot_phase[i] = "xong"
                elif "lỗi" in low or "cần sửa" in low:
                    self.shot_phase[i] = "lỗi"
                else:
                    self.shot_phase[i] = "đang chạy"
                    for j in range(i):
                        if self.shot_phase[j] == "đang chạy":
                            self.shot_phase[j] = "xong"
        if self.job.status == "success":
            self.shot_phase = ["xong"] * n
        elif self.job.status in {"failed", "needs_edit"}:
            if "đang chạy" in self.shot_phase:
                self.shot_phase = ["lỗi" if p == "đang chạy" else p for p in self.shot_phase]

    def _on_default_model(self, _=None) -> None:
        val = self.model_box.get().strip()
        if " — " in val:
            val = val.split(" — ", 1)[0].strip()
        self.job.model = val
        for sh in self.job.shots:
            sh.model = val
        self._apply_combos_for_model(val)

    def _flush_inputs(self) -> None:
        if not self.job.shots:
            return
        for shot_index in self.video_prompts:
            self._save_prompt(shot_index)
        self._sync_settings()
        if self.project_dir:
            self.job.output_dir = str(self.project_dir)
            with self._job_lock:
                save_job(self.job, self.project_dir)

    def _validate(self, shot_indexes: list[int] | None = None) -> str | None:
        workflow = P.workflow(self.project_dir) if self.project_dir else "transition_video"
        if workflow in P.VIDEO_WORKFLOWS and self.job.video_mode not in VIDEO_MODES:
            return "Chế độ tạo video của dự án không hợp lệ."
        if self.catalog_loaded and not self._rules_for(self.job.model):
            return "Không có mức giá hỗ trợ model và chế độ video này trong catalog máy chủ."
        indexes = shot_indexes if shot_indexes is not None else list(range(len(self.job.shots)))
        for i in indexes:
            shot = self.job.shots[i]
            if not shot.video_prompt.strip():
                return f"Video {i + 1}: nhập prompt video."
            if workflow in P.VIDEO_WORKFLOWS:
                mode = self.job.video_mode
                if mode != "text_to_video" and not shot.start.paths:
                    return f"Video {i + 1}: chọn ảnh tham chiếu đầu."
                if mode in {"start_end_to_video", "edit_start_end_to_video"} and not shot.end.paths:
                    return f"Video {i + 1}: chọn ảnh tham chiếu cuối."
                if mode == "edit_start_end_to_video":
                    if not shot.start.prompt.strip():
                        return f"Video {i + 1}: nhập prompt chỉnh ảnh đầu."
                    if not shot.end.prompt.strip():
                        return f"Video {i + 1}: nhập prompt chỉnh ảnh cuối."
        return None

    def _batch_button_text(self, status: str) -> str:
        if status in {"running", "queued"}:
            return "Tiếp tục"
        if status in {"success", "needs_edit"}:
            return "Tạo lại"
        return "Tạo video"

    def _start_batch_shot(self, shot_index: int) -> None:
        if not self.project_dir or P.workflow(self.project_dir) != "batch_video":
            return
        if shot_index in self.active_video_shots:
            return
        self._flush_inputs()
        err = self._validate([shot_index])
        if err:
            messagebox.showwarning("Thiếu dữ liệu", err)
            return
        self.cfg = S.load()
        if not (self.cfg.get("clientKey") or "").strip() or not (self.cfg.get("serverUrl") or "").strip():
            messagebox.showwarning(
                "Chưa kết nối",
                "Mở Kết nối máy chủ, điền URL và key client, rồi Lưu key.",
            )
            return
        shot = self.job.shots[shot_index]
        resume = shot.status in {"running", "queued"} and bool(shot.run_id)
        with self._job_lock:
            if not resume:
                shot.run_id = ""
            shot.status = "running"
            self.active_video_shots.add(shot_index)
            self.running = True
            self.shot_phase[shot_index] = "đang chạy"
            self.job.status = "running"
            save_job(self.job, self.project_dir)
            P.save_meta(self.project_dir, status="running")
        button = self.batch_run_buttons.get(shot_index)
        if button:
            button.configure(text="Đang chạy…", state="disabled")
        self._paint_status()
        cfg, parts = self._payload([shot_index])
        threading.Thread(
            target=self._run_remote_video,
            args=(shot_index, resume, cfg, parts),
            daemon=True,
        ).start()

    def _start_run(self) -> None:
        if self.running:
            return
        if not self.project_dir:
            messagebox.showinfo("Workflow", "Workflow này chưa có chức năng chạy video.")
            return
        workflow_id = P.workflow(self.project_dir)
        if workflow_id == "batch_video":
            messagebox.showinfo("Video song song", "Nhấn nút tạo video riêng trong từng khung.")
            return
        if workflow_id not in {"transition_video", "single_video"}:
            messagebox.showinfo("Workflow", "Workflow này chưa có chức năng chạy video.")
            return
        self._flush_inputs()
        err = self._validate()
        if err:
            messagebox.showwarning("Thiếu dữ liệu", err)
            return
        self.cfg = S.load()
        if not (self.cfg.get("clientKey") or "").strip() or not (self.cfg.get("serverUrl") or "").strip():
            messagebox.showwarning("Chưa kết nối",
                                   "Mở Kết nối máy chủ, điền URL và key client, rồi Lưu key.")
            return
        if not self.project_dir:
            messagebox.showwarning("Dự án", "Tạo hoặc chọn một dự án trước.")
            return

        win = ctk.CTkToplevel(self)
        win.title("Xác nhận tạo video")
        win.geometry("560x620")
        win.transient(self)
        win.grab_set()
        ctk.CTkLabel(
            win, text="Kiểm tra thông tin trước khi chạy", font=T.FONT_HEAD,
            text_color=T.GOLD,
        ).pack(anchor="w", padx=18, pady=(18, 8))
        workflow = P.WORKFLOWS.get(P.workflow(self.project_dir), "Workflow")
        summary = (
            f"Dự án: {self.project_name}\n"
            f"Workflow: {workflow}\n"
            f"Số lượng: {self.job.shot_count}\n"
            f"Chế độ: {VIDEO_MODES.get(self.job.video_mode, self.job.video_mode)}\n"
            f"Model: {self.model_box.get()}\n"
            f"Thời lượng: {self.job.duration}  ·  Tỉ lệ: {self.job.aspect}\n"
            f"Độ phân giải: {self.job.resolution}"
        )
        ctk.CTkLabel(
            win, text=summary, justify="left", anchor="w",
            text_color=T.CREAM,
        ).pack(fill="x", padx=18, pady=(0, 10))
        shot_summary = ctk.CTkScrollableFrame(win, fg_color=T.BG, corner_radius=8)
        shot_summary.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        for index, shot in enumerate(self.job.shots):
            ctk.CTkLabel(
                shot_summary, text=f"Video {index + 1}",
                text_color=T.GOLD, anchor="w", font=("Segoe UI", 11, "bold"),
            ).pack(fill="x", padx=10, pady=(8, 2))
            for label, prompt in (
                ("Prompt ảnh đầu", shot.start.prompt),
                ("Prompt ảnh cuối", shot.end.prompt),
                ("Prompt video", shot.video_prompt),
            ):
                if prompt.strip():
                    ctk.CTkLabel(
                        shot_summary, text=f"{label}: {prompt.strip()}",
                        text_color=T.CREAM, anchor="w", justify="left", wraplength=480,
                    ).pack(fill="x", padx=10, pady=(0, 4))

        buttons = ctk.CTkFrame(win, fg_color="transparent")
        buttons.pack(fill="x", padx=18, pady=(0, 16))
        ctk.CTkButton(
            buttons, text="Quay lại", fg_color=T.LINE,
            command=win.destroy,
        ).pack(side="right", padx=(8, 0))

        def confirm():
            win.destroy()
            self._run_confirmed()

        ctk.CTkButton(
            buttons, text="Xác nhận chạy", fg_color=T.GOLD, text_color=T.BG,
            command=confirm,
        ).pack(side="right")

    def _run_confirmed(self) -> None:
        if self.running or not self.project_dir:
            return
        out = self.project_dir
        out.mkdir(parents=True, exist_ok=True)
        self.job.output_dir = str(out)
        self.job.status = "running"
        self.job.log = []
        self.shot_phase = ["chờ"] * self.job.shot_count
        save_job(self.job, out)
        P.save_meta(out, status="running")
        self._paint_status()
        threading.Thread(target=self._run_remote, args=(False,), daemon=True).start()

    def _resume(self) -> None:
        if self.running:
            return
        if not self.project_dir:
            messagebox.showwarning("Dự án", "Chọn dự án có lượt dở.")
            return
        loaded = load_job(self.project_dir)
        if not loaded or not loaded.run_id:
            messagebox.showinfo("Không có lượt dở", "Dự án này chưa có lượt trên máy chủ.")
            return
        self.job = loaded
        self.job.output_dir = str(self.project_dir)
        self.job.status = "running"
        self._refresh_all()
        threading.Thread(target=self._run_remote, args=(True,), daemon=True).start()

    def _factory(self) -> Factory:
        self.cfg = S.load()
        return Factory(self.cfg["serverUrl"], self.cfg["clientKey"])

    def _payload(
        self,
        shot_indexes: list[int] | None = None,
    ) -> tuple[dict, list[tuple[str, Path]]]:
        project_dir = getattr(self, "project_dir", None)
        workflow = P.workflow(project_dir) if project_dir else "transition_video"
        video_project = workflow in P.VIDEO_WORKFLOWS
        mode = self.job.video_mode
        shots = []
        parts: list[tuple[str, Path]] = []
        indexes = shot_indexes if shot_indexes is not None else list(range(len(self.job.shots)))
        for request_index, shot_index in enumerate(indexes):
            shot = self.job.shots[shot_index]
            if video_project:
                use_start = mode != "text_to_video"
                use_end = mode in {"start_end_to_video", "edit_start_end_to_video"}
                edit_frames = mode == "edit_start_end_to_video"
                start = {
                    "mode": "generate" if edit_frames else "keep",
                    "prompt": shot.start.prompt if edit_frames else "",
                }
                end = {
                    "mode": "generate" if edit_frames else "keep",
                    "prompt": shot.end.prompt if edit_frames else "",
                }
            else:
                use_start = request_index == 0
                use_end = True
                start = (
                    {"mode": shot.start.mode, "prompt": shot.start.prompt}
                    if request_index == 0 else {"mode": "keep", "prompt": ""}
                )
                end = {"mode": shot.end.mode, "prompt": shot.end.prompt}
            item = {
                "start": start,
                "end": end,
                "videoPrompt": shot.video_prompt,
                "model": shot.model or self.job.model or "2.6",
            }
            shots.append(item)
            if use_start:
                for j, p in enumerate(shot.start.paths):
                    ident = f"s{request_index + 1}_start" if j == 0 else f"s{request_index + 1}_start_{j}"
                    parts.append((ident, Path(p)))
            if use_end:
                for j, p in enumerate(shot.end.paths):
                    ident = f"s{request_index + 1}_end" if j == 0 else f"s{request_index + 1}_end_{j}"
                    parts.append((ident, Path(p)))
        cfg = {
            "shotCount": len(indexes),
            "duration": self.job.duration,
            "aspectRatio": self.job.aspect,
            "resolution": self.job.resolution,
            "model": self.job.model or "2.6",
            "shots": shots,
        }
        if video_project:
            cfg["videoMode"] = mode
        return cfg, parts

    def _pull_files(self, api: Factory, run_id: str, st: dict, out: Path) -> None:
        names = st.get("files") or {}
        for key in names:
            dest = out / f"{key}.png"
            if key.endswith("_video") or key == "full":
                dest = out / ("full.mp4" if key == "full" else f"{key}.mp4")
            try:
                api.download(run_id, key, dest)
                self._log(f"Đã tải {dest.name}")
            except ApiError as e:
                self._log(f"Không tải {key}: {e}")

    def _run_remote(self, resume: bool) -> None:
        self.running = True
        out = Path(self.job.output_dir)
        try:
            api = self._factory()
            try:
                h = api.health()
                if not h.get("ready"):
                    self.job.status = "failed"
                    self.after(0, lambda: messagebox.showwarning("Máy chủ", "Máy chủ chưa sẵn sàng."))
                    return
            except Exception as e:
                self.job.status = "failed"
                self.after(0, lambda: messagebox.showwarning("Máy chủ", str(e)))
                return
            cfg, parts = self._payload()
            if resume and self.job.run_id:
                self._log("Tiếp tục lượt trên máy chủ.")
                api.resume_run(self.job.run_id, cfg, parts)
                run_id = self.job.run_id
            else:
                run_id = api.create_run(cfg, parts)
                self.job.run_id = run_id
                self._log("Đã gửi lượt lên máy chủ.")
            save_job(self.job, out)
            st = api.wait(run_id, lambda m: self._log(m))
            self.job.status = st.get("status") or "failed"
            self.job.current_step = st.get("step") or ""
            self._pull_files(api, run_id, st, out)
            save_job(self.job, out)
            P.save_meta(out, status=self.job.status)
            self.after(0, self._paint_status)
            self.after(0, self._render_gallery)
        except Exception as e:
            self.job.status = "failed"
            self._log(str(e))
            save_job(self.job, out)
            P.save_meta(out, status="failed")
            self.after(0, self._paint_status)
        finally:
            self.running = False

    def _run_remote_video(
        self,
        shot_index: int,
        resume: bool,
        cfg: dict,
        parts: list[tuple[str, Path]],
    ) -> None:
        out = Path(self.job.output_dir)
        run_id = self.job.shots[shot_index].run_id
        try:
            api = self._factory()
            health = api.health()
            if not health.get("ready"):
                raise ApiError("Máy chủ chưa sẵn sàng.")
            if not (resume and run_id):
                run_id = api.create_run(cfg, parts)
                with self._job_lock:
                    self.job.shots[shot_index].run_id = run_id
                    save_job(self.job, out)
            self._log(f"Video {shot_index + 1}: đã gửi lượt lên máy chủ.")
            state = api.wait(
                run_id,
                lambda message: self._log(f"Video {shot_index + 1}: {message}"),
            )
            video_status = state.get("status") or "failed"
            files = state.get("files") or {}
            destinations = {
                "shot1_start": out / f"shot{shot_index + 1}_start.png",
                "shot1_end": out / f"shot{shot_index + 1}_end.png",
                "shot1_video": out / f"shot{shot_index + 1}_video.mp4",
            }
            for key, dest in destinations.items():
                if key in files:
                    api.download(run_id, key, dest)
                    self._log(f"Video {shot_index + 1}: đã tải {dest.name}")
            with self._job_lock:
                self.job.shots[shot_index].run_id = run_id
                self.job.shots[shot_index].status = video_status
                self.shot_phase[shot_index] = (
                    "xong" if video_status == "success"
                    else "lỗi" if video_status in {"failed", "needs_edit"}
                    else "đang chạy"
                )
                statuses = [shot.status for shot in self.job.shots]
                if all(status == "success" for status in statuses):
                    self.job.status = "success"
                elif any(status in {"running", "queued"} for status in statuses):
                    self.job.status = "running"
                elif any(status == "needs_edit" for status in statuses):
                    self.job.status = "needs_edit"
                elif any(status == "failed" for status in statuses):
                    self.job.status = "failed"
                else:
                    self.job.status = "idle"
                save_job(self.job, out)
                P.save_meta(out, status=self.job.status)
        except Exception as exc:
            self._log(f"Video {shot_index + 1}: lỗi — {exc}")
            with self._job_lock:
                self.job.shots[shot_index].status = "failed"
                self.shot_phase[shot_index] = "lỗi"
                self.job.status = (
                    "running" if any(
                        i != shot_index and self.job.shots[i].status in {"running", "queued"}
                        for i in range(len(self.job.shots))
                    ) else "failed"
                )
                save_job(self.job, out)
                P.save_meta(out, status=self.job.status)
        finally:
            with self._job_lock:
                self.active_video_shots.discard(shot_index)
                self.running = bool(self.active_video_shots)
            self.after(0, self._batch_shot_finished, shot_index, out)

    def _batch_shot_finished(self, shot_index: int, project_dir: Path) -> None:
        if self.project_dir != project_dir:
            return
        button = self.batch_run_buttons.get(shot_index)
        if button:
            button.configure(
                text=self._batch_button_text(self.job.shots[shot_index].status),
                state="normal",
            )
        self._update_shot_statuses()
        self._paint_status()
        self._render_gallery()

    def _model_id(self, label: str) -> str:
        s = (label or "").strip()
        return s.split(" — ", 1)[0].strip() if " — " in s else s

    def _rule_supports_video_mode(self, rule: dict) -> bool:
        workflow = P.workflow(self.project_dir) if self.project_dir else "transition_video"
        operation = str(rule.get("operation") or "")
        if rule.get("audio") or rule.get("motionControl"):
            return False
        if workflow == "transition_video":
            return operation in {"image-to-video", "omni-reference"}
        if workflow not in P.VIDEO_WORKFLOWS:
            return True
        mode = self.job.video_mode
        if mode == "text_to_video":
            return (
                operation == "text-to-video" or bool(rule.get("textToVideo"))
            ) and not bool(rule.get("tailImage"))
        if operation not in {"image-to-video", "omni-reference", ""}:
            return False
        if mode in {"start_end_to_video", "edit_start_end_to_video"}:
            return bool(rule.get("tailImage"))
        return not bool(rule.get("tailImage"))

    def _rules_for(self, model: str) -> list[dict]:
        rules = [
            rule for rule in (self.catalog.get("rules") or [])
            if str(rule.get("model")) == model and self._rule_supports_video_mode(rule)
        ]
        workflow = P.workflow(self.project_dir) if self.project_dir else "transition_video"
        if workflow == "transition_video":
            tail_rules = [rule for rule in rules if rule.get("tailImage")]
            return tail_rules or rules
        return rules

    def _apply_combos_for_model(self, model: str, prefer: str | None = None) -> None:
        rules = self._rules_for(model)
        if not rules:
            return

        durations = sorted({int(r["durationSeconds"]) for r in rules if r.get("durationSeconds")})
        resolutions = list(dict.fromkeys(
            str(r.get("resolution") or "720p") for r in rules
        ))
        aspects: list[str] = []
        for rule in rules:
            aspect = rule.get("aspectRatio") or "*"
            candidates = ("16:9", "9:16", "1:1") if aspect == "*" else (str(aspect),)
            for value in candidates:
                if value not in aspects:
                    aspects.append(value)

        def duration_value() -> int:
            try:
                return int(str(self.duration.get()).lower().replace("s", "").strip())
            except ValueError:
                return 5

        desired_duration = duration_value()
        desired_resolution = self.resolution.get().strip().lower()
        if desired_resolution == "cao":
            desired_resolution = "1080p"
        desired_aspect = self.aspect.get().strip()

        def score(rule: dict) -> int:
            duration_weight = 100 if prefer == "duration" else 20
            resolution_weight = 100 if prefer == "resolution" else 20
            aspect_weight = 100 if prefer == "aspect" else 20
            score_value = 0
            if int(rule.get("durationSeconds") or 0) == desired_duration:
                score_value += duration_weight
            if str(rule.get("resolution") or "720p") == desired_resolution:
                score_value += resolution_weight
            rule_aspect = rule.get("aspectRatio") or "*"
            if rule_aspect in ("*", desired_aspect):
                score_value += aspect_weight
            return score_value

        rule = max(rules, key=score)
        self.duration.configure(values=[f"{duration}s" for duration in durations])
        self.resolution.configure(values=resolutions)
        self.aspect.configure(values=aspects)
        self.duration.set(f"{int(rule.get('durationSeconds') or 5)}s")
        self.resolution.set(str(rule.get("resolution") or "720p"))
        rule_aspect = rule.get("aspectRatio") or "*"
        if rule_aspect != "*":
            self.aspect.set(str(rule_aspect))
        elif desired_aspect in aspects:
            self.aspect.set(desired_aspect)
        else:
            self.aspect.set(aspects[0])
        self._sync_settings()

    def _apply_catalog(self, cat: dict) -> None:
        self.catalog = cat or {}
        self.catalog_loaded = True
        labels = list(cat.get("labels") or [])
        models = list(cat.get("models") or [])
        if not labels and models:
            labels = models
        compatible = {
            str(rule.get("model"))
            for rule in (cat.get("rules") or [])
            if rule.get("model") and self._rule_supports_video_mode(rule)
        }
        if "rules" in cat:
            labels = [label for label in labels if self._model_id(label) in compatible]
        if not labels:
            self.model_box.configure(values=[""])
            self.model_box.set("")
            self.job.model = ""
            self.catalog_notice.configure(
                text="Bảng giá hiện không có model hỗ trợ chế độ video này."
            )
            return
        self.model_box.configure(values=labels)
        want = self.job.model or (models[0] if models else labels[0])
        pick = next((x for x in labels if x == want or x.startswith(want + " ")), labels[0])
        self.model_box.set(pick)
        self.job.model = self._model_id(pick)
        for shot in self.job.shots:
            shot.model = self.job.model
        self.catalog_notice.configure(text="")
        self._apply_combos_for_model(self.job.model)

    def _on_video_setting_change(self, setting: str) -> None:
        model = self._model_id(self.model_box.get())
        self._apply_combos_for_model(model, prefer=setting)

    def _load_catalog(self) -> None:
        try:
            api = self._factory()
            if not api.token:
                return
            cat = api.catalog()
            self.after(0, lambda: self._apply_catalog(cat))
        except Exception:
            pass

    def _persist(self) -> None:
        if not self.project_dir:
            return
        self._flush_inputs()
        self.job.output_dir = str(self.project_dir)
        with self._job_lock:
            save_job(self.job, self.project_dir)
        P.save_meta(self.project_dir, status=self.job.status)

    def _refresh_all(self) -> None:
        self.duration.set(self.job.duration)
        if getattr(self, "model_box", None):
            labels = list(self.model_box.cget("values") or ["2.6"])
            mid = self.job.model or "2.6"
            pick = next((x for x in labels if x == mid or x.startswith(mid + " ")), mid)
            self.model_box.set(pick)
        self.aspect.set(self.job.aspect)
        self.resolution.set(self.job.resolution)
        n = self.job.shot_count
        workflow = P.workflow(self.project_dir) if self.project_dir else "transition_video"
        if workflow == "batch_video":
            phase_by_status = {
                "success": "xong",
                "running": "đang chạy",
                "queued": "đang chạy",
                "failed": "lỗi",
                "needs_edit": "lỗi",
            }
            self.shot_phase = [
                phase_by_status.get(shot.status, "chờ")
                for shot in self.job.shots
            ]
        else:
            self.shot_phase = (self.shot_phase + ["chờ"] * n)[:n]
        if self.job.status == "success" and workflow != "batch_video":
            self.shot_phase = ["xong"] * n
        self._render_shot_inputs()
        self._paint_status()
        self._render_gallery()
        self._refresh_projects()

    def _switch_project(self, folder: str) -> None:
        if self.running:
            messagebox.showinfo("Đang chạy", "Đợi lượt hiện tại kết thúc trước khi đổi dự án.")
            return
        if P.workflow(Path(folder)) == "youtube_production":
            messagebox.showinfo(
                "Workflow mới",
                "AI YouTube Production được mở trong giao diện VideoForge AI.",
            )
            return
        if self._ai_request_busy():
            if Path(folder) == self.project_dir:
                return
            messagebox.showinfo("Đang xử lý", "Đợi Gemini hoàn tất yêu cầu trước khi đổi dự án.")
            return
        if self.project_dir and P.workflow(self.project_dir) == "ai_video":
            self.ai_workspace.save_current()
        if not self.project_dir or Path(folder) != self.project_dir:
            self._open_project(Path(folder))
            self.shot_phase = ["chờ"] * self.job.shot_count
            self._refresh_all()
        self.project_home.grid_remove()
        self.development.grid_remove()
        self.ai_workspace.grid_remove()
        self.title(f"Studio — {self.project_name}")
        workflow = P.workflow(Path(folder))
        if workflow == "ai_video":
            self.col_center.grid_remove()
            self.col_run.grid_remove()
            metadata = json.loads(P.meta_path(Path(folder)).read_text(encoding="utf-8"))
            self.ai_workspace.load_project(
                Path(folder),
                int(metadata.get("shot_count") or 5),
                self._transition_video_models(),
            )
            self.ai_workspace.grid(
                row=0, column=1, columnspan=2, sticky="nsew", padx=10, pady=8,
            )
        elif workflow in P.SUPPORTED_WORKFLOWS:
            self.col_center.grid()
            self.col_run.grid()
            if workflow == "transition_video":
                self.btn_run.configure(text="Chạy chuỗi", state="normal")
                self.btn_resume.configure(text="Tiếp tục", state="normal")
                self.run_title.configure(text="Cấu hình chuỗi video")
            elif workflow == "single_video":
                self.btn_run.configure(text="Tạo video", state="normal")
                self.btn_resume.configure(text="Tiếp tục video", state="normal")
                self.run_title.configure(text="Cấu hình video đơn")
            else:
                self.btn_run.configure(text="Tạo từng video trong khung", state="disabled")
                self.btn_resume.configure(text="Mỗi video có lượt riêng", state="disabled")
                self.run_title.configure(text="Cấu hình video song song")
            if self.catalog.get("labels") or self.catalog.get("models"):
                self._apply_catalog(self.catalog)
        else:
            self.col_center.grid_remove()
            self.col_run.grid_remove()
            label = P.WORKFLOWS.get(P.workflow(Path(folder)), "Workflow")
            self.development_title.configure(text=label)
            self.development.grid(row=0, column=1, columnspan=2, sticky="nsew", padx=10, pady=8)

    def _show_home(self) -> None:
        if self._ai_request_busy():
            messagebox.showinfo("Đang xử lý", "Đợi Gemini hoàn tất yêu cầu trước khi rời dự án.")
            return
        if self.project_dir and not self.running:
            self._persist()
        if self.project_dir and P.workflow(self.project_dir) == "ai_video":
            self.ai_workspace.save_current()
        self.col_center.grid_remove()
        self.col_run.grid_remove()
        self.ai_workspace.grid_remove()
        self.development.grid_remove()
        self.project_home.refresh()
        self.project_home.grid(row=0, column=1, columnspan=2, sticky="nsew", padx=10, pady=8)
        self._refresh_projects()
        self.title("Studio — Quản lý dự án")

    def _new_project(self) -> None:
        if self.running:
            messagebox.showinfo("Đang chạy", "Đợi lượt hiện tại kết thúc trước khi tạo dự án.")
            return
        if self._ai_request_busy():
            messagebox.showinfo("Đang xử lý", "Đợi Gemini hoàn tất yêu cầu trước khi tạo dự án khác.")
            return
        CreateProjectDialog(self, self._switch_project)

    def _ai_request_busy(self) -> bool:
        return bool(
            self.project_dir
            and P.workflow(self.project_dir) == "ai_video"
            and self.ai_workspace._busy
        )

    def _delete_project_card(self, folder: str) -> None:
        if self.running:
            messagebox.showinfo("Đang chạy", "Không thể xóa dự án khi đang tạo video.")
            return
        if self._ai_request_busy() and Path(folder) == self.project_dir:
            messagebox.showinfo("Đang xử lý", "Đợi Gemini hoàn tất yêu cầu trước khi xóa dự án.")
            return
        if not messagebox.askyesno("Xóa dự án", "Xóa dự án và toàn bộ file trong thư mục dự án trên máy? Không thể hoàn tác."):
            return
        if self.project_dir == Path(folder):
            self.project_dir = None
            self.job = Job(output_dir=str(DEFAULT_OUT))
        P.delete(Path(folder))
        self._show_home()

    def _delete_project(self) -> None:
        if self.project_dir:
            self._delete_project_card(str(self.project_dir))

    def _project_results(self, folder: str) -> None:
        self._switch_project(folder)
        if not self.project_dir or self.project_dir != Path(folder):
            return
        self._render_gallery()

    def _project_settings(self, folder: str) -> None:
        if self.running:
            messagebox.showinfo("Đang chạy", "Đợi lượt kết thúc trước khi thay đổi dự án.")
            return
        if self._ai_request_busy() and Path(folder) == self.project_dir:
            messagebox.showinfo("Đang xử lý", "Đợi Gemini hoàn tất yêu cầu trước khi thay đổi dự án.")
            return
        self._switch_project(folder)
        win = ctk.CTkToplevel(self)
        win.title("Thiết lập dự án")
        win.geometry("460x240")
        win.transient(self)
        win.grab_set()
        ctk.CTkLabel(win, text=self.project_name, font=T.FONT_HEAD).pack(pady=18)
        ctk.CTkLabel(win, text="Dữ liệu được lưu trên máy này.", text_color=T.MUTED).pack()
        ctk.CTkButton(win, text="Mở thư mục dự án",
                      command=lambda: self._open_file(Path(folder)), fg_color=T.LINE).pack(fill="x", padx=24, pady=12)
        def remove():
            win.destroy()
            self._delete_project()
        ctk.CTkButton(win, text="Xóa dự án…", command=remove, fg_color=T.WARN).pack(fill="x", padx=24)

    def _connection_tick(self) -> None:
        self._check_connection()
        self.after(30000, self._connection_tick)

    def _check_connection(self) -> None:
        if getattr(self, "_connection_busy", False):
            return
        self.cfg = S.load()
        url = self.cfg.get("serverUrl", "")
        key = self.cfg.get("clientKey", "")
        if not key:
            self.col_shots.set_connection("Chưa nhập key", T.MUTED, url)
            return
        self._connection_busy = True
        self.col_shots.set_connection("Đang kiểm tra…", T.GOLD, url)
        def check():
            cat = None
            try:
                api = Factory(url, key)
                health = api.health()
                cat = api.catalog()
                text, color = ("Sẵn sàng", T.OK) if health.get("ready") else ("Server chưa sẵn sàng", T.GOLD)
            except Exception as exc:
                detail = str(exc).lower()
                if "401" in detail or "key client" in detail or "unauthorized" in detail:
                    text, color = "Key chưa hợp lệ", T.WARN
                else:
                    text, color = "Không kết nối được", T.WARN
            def apply():
                self._connection_busy = False
                self.col_shots.set_connection(text, color, url)
                if cat is not None:
                    if not self.catalog.get("models"):
                        self._apply_catalog(cat)
                    if self.project_dir and P.workflow(self.project_dir) == "ai_video":
                        self.ai_workspace.update_models(self._transition_video_models())
            self.after(0, apply)
        threading.Thread(target=check, daemon=True).start()

    def _close_app(self) -> None:
        if not self.running:
            self._persist()
            if self.project_dir and P.workflow(self.project_dir) == "ai_video":
                self.ai_workspace.save_current()
        self.destroy()

    def _transition_video_models(self) -> list[str]:
        supported = {
            str(rule.get("model"))
            for rule in (self.catalog.get("rules") or [])
            if rule.get("model")
            and rule.get("operation") in {"image-to-video", "omni-reference"}
            and not rule.get("audio")
            and not rule.get("motionControl")
        }
        catalog_models = [str(model) for model in self.catalog.get("models") or []]
        models = [model for model in catalog_models if model in supported]
        if not models:
            models = sorted(supported)
        return models or ["2.6"]

    def _create_production_project(
        self, title: str, storyboard: dict, settings: dict,
    ) -> None:
        shot_count = len(storyboard.get("shots") or [])
        if not 1 <= shot_count <= P.MAX_SHOTS:
            messagebox.showwarning(
                "Storyboard không hợp lệ",
                f"Số shot phải từ 1 đến {P.MAX_SHOTS}.",
            )
            return
        name = f"{title} - sản xuất"
        if (
            settings.get("duration_seconds") not in {5, 10}
            or settings.get("aspect_ratio") not in {"16:9", "9:16", "1:1"}
        ):
            messagebox.showwarning("Thiết lập không hợp lệ", "Thời lượng hoặc tỉ lệ khung hình không hợp lệ.")
            return
        try:
            folder = P.create(name, "transition_video", shot_count)
            job = video_job_from_storyboard(
                storyboard,
                folder,
                int(settings["duration_seconds"]),
                str(settings["aspect_ratio"]),
                str(settings.get("video_model") or "2.6"),
            )
            save_job(job, folder)
        except (KeyError, TypeError, ValueError) as exc:
            messagebox.showerror("Không tạo được dự án video", str(exc))
            return
        self._switch_project(str(folder))

    def _open_connect(self) -> None:
        win = ctk.CTkToplevel(self)
        win.title("Kết nối máy chủ")
        win.geometry("520x260")
        win.configure(fg_color=T.BG)
        win.transient(self)
        win.grab_set()
        ctk.CTkLabel(win, text="Địa chỉ máy chủ và key client", font=T.FONT_HEAD, text_color=T.GOLD).pack(
            anchor="w", padx=16, pady=(16, 6))
        ctk.CTkLabel(win, text="Lưu trên máy này (AppData). Không phải key nhà cung cấp.",
                     text_color=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", padx=16)
        url = ctk.CTkEntry(win, fg_color=T.PANEL, text_color=T.CREAM, border_color=T.LINE)
        url.pack(fill="x", padx=16, pady=(12, 4))
        url.insert(0, self.cfg.get("serverUrl") or "http://127.0.0.1:8787")
        key = ctk.CTkEntry(win, fg_color=T.PANEL, text_color=T.CREAM, border_color=T.LINE, show="*")
        key.pack(fill="x", padx=16, pady=4)
        key.insert(0, self.cfg.get("clientKey") or "")
        ctk.CTkLabel(win, text="Ô 1: URL  ·  Ô 2: key client (trùng STUDIO_TOKEN trên server)",
                     text_color=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", padx=16)
        msg = ctk.CTkLabel(win, text="", text_color=T.GOLD, font=T.FONT_SMALL)
        msg.pack(anchor="w", padx=16, pady=4)
        def persist():
            path = S.save(url.get(), key.get())
            self.cfg = S.load()
            msg.configure(text="Đã lưu · " + str(path))
            self._check_connection()
        ctk.CTkButton(win, text="Lưu key", fg_color=T.GOLD, text_color=T.BG, command=persist).pack(
            padx=16, pady=12, anchor="e")

    def _open_file(self, path: Path) -> None:
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except Exception:
            messagebox.showinfo("File", str(path))

    def _open_latest_or_create(self) -> None:
        all_rows = P.list_projects()
        rows = [
            row for row in all_rows
            if row.get("workflow") != "youtube_production"
        ]
        if rows:
            self._open_project(Path(rows[0]["folder"]))
        elif not all_rows:
            self._open_project(P.create("Dự án 1"))

    def _open_project(self, folder: Path) -> None:
        folder = Path(folder)
        if P.workflow(folder) == "youtube_production":
            messagebox.showinfo(
                "Workflow mới",
                "AI YouTube Production được mở trong giao diện VideoForge AI.",
            )
            return
        self._persist() if self.project_dir else None
        loaded = load_job(folder)
        self.project_dir = folder
        self.job = loaded or Job(output_dir=str(folder))
        self.job.output_dir = str(folder)
        name = "Dự án"
        try:
            import json as _json
            meta = _json.loads((folder / "project.json").read_text(encoding="utf-8"))
            name = meta.get("name") or name
            mode = meta.get("video_mode")
            if mode in VIDEO_MODES:
                self.job.video_mode = mode
        except Exception:
            name = folder.name
        self.project_name = name
        self.title(f"Studio — {name}")

    def _refresh_projects(self) -> None:
        self.col_shots.update_projects(P.list_projects(), self.project_dir)
