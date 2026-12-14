from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk
import httpx

from studio import theme as T
from studio.api import ApiError
from studio.job import FrameSpec, Job, ReferenceSuggestion, save_job
from studio import projects as P


def video_job_from_storyboard(
    storyboard: dict,
    output_dir: Path,
    duration_seconds: int,
    aspect_ratio: str,
    model: str,
) -> Job:
    shots = storyboard.get("shots") or []
    if not 1 <= len(shots) <= P.MAX_SHOTS:
        raise ValueError(f"Số shot phải từ 1 đến {P.MAX_SHOTS}.")
    job = Job(
        shot_count=len(shots),
        output_dir=str(output_dir),
        duration=f"{duration_seconds}s",
        aspect=aspect_ratio,
        model=model or "2.6",
    )
    assets = {
        str(asset.get("id")): asset
        for asset in storyboard.get("assets") or []
        if isinstance(asset, dict) and asset.get("id")
    }
    for index, planned in enumerate(shots):
        shot = job.shots[index]
        for asset_id in planned.get("asset_ids") or []:
            asset = assets.get(str(asset_id))
            if asset is None:
                continue
            queries = asset.get("search_queries") or []
            if not isinstance(queries, list):
                queries = []
            shot.reference_suggestions.append(
                ReferenceSuggestion(
                    name=str(asset.get("name") or ""),
                    description=str(asset.get("description") or ""),
                    search_queries=[
                        str(query).strip() for query in queries if str(query).strip()
                    ],
                )
            )
        shot.start = FrameSpec(
            mode="generate" if index == 0 else "keep",
            prompt=planned.get("start_frame_prompt", "") if index == 0 else "",
        )
        shot.end = FrameSpec(
            mode="generate",
            prompt=planned.get("end_frame_prompt", ""),
        )
        shot.video_prompt = planned.get("video_prompt", "")
        shot.model = job.model
    return job


class AIPlannerPage(ctk.CTkFrame):
    def __init__(self, parent, api_factory, on_export):
        super().__init__(parent, fg_color=T.BG)
        self.api_factory = api_factory
        self.on_export = on_export
        self.project_dir: Path | None = None
        self.models = ["2.6"]
        self.ideas: list[dict] = []
        self.ideas_source: dict | None = None
        self.storyboard: dict | None = None
        self.storyboard_source: dict | None = None
        self._idea_labels: dict[str, dict] = {}
        self._selected_idea_id = ""
        self._prompt_widgets: dict[tuple[int, str], ctk.CTkTextbox] = {}
        self._busy = False
        self._build()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(
            self, text="Trợ lý lập kế hoạch video",
            font=T.FONT_HEAD, text_color=T.GOLD, anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 2))
        ctk.CTkLabel(
            self,
            text="Chủ đề và kịch bản được gửi qua server của bạn tới Google Gemini. "
                 "Ảnh/video vẫn do workflow hiện có tạo.",
            text_color=T.MUTED, anchor="w", wraplength=950,
        ).grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 2))
        self.content = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.content.grid(row=2, column=0, sticky="nsew", padx=8, pady=(2, 8))
        self.content.grid_columnconfigure(0, weight=1)

        inputs = ctk.CTkFrame(self.content, fg_color=T.PANEL, corner_radius=8)
        inputs.grid(row=0, column=0, sticky="ew", padx=6, pady=6)
        inputs.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(inputs, text="Chủ đề / ý tưởng", text_color=T.GOLD).grid(
            row=0, column=0, sticky="w", padx=10, pady=(10, 4))
        self.topic = ctk.CTkEntry(
            inputs, placeholder_text="Ví dụ: hành trình một hạt cà phê từ nông trại đến tách cà phê",
            fg_color=T.BG, border_color=T.LINE,
        )
        self.topic.grid(row=0, column=1, sticky="ew", padx=10, pady=(10, 4))
        ctk.CTkLabel(inputs, text="Đối tượng xem", text_color=T.MUTED).grid(
            row=1, column=0, sticky="w", padx=10, pady=4)
        self.audience = ctk.CTkEntry(
            inputs, placeholder_text="Người xem phổ thông",
            fg_color=T.BG, border_color=T.LINE,
        )
        self.audience.insert(0, "Người xem phổ thông")
        self.audience.grid(row=1, column=1, sticky="ew", padx=10, pady=4)
        ctk.CTkLabel(inputs, text="Định hướng thêm", text_color=T.MUTED).grid(
            row=2, column=0, sticky="w", padx=10, pady=4)
        self.creative_notes = ctk.CTkEntry(
            inputs,
            placeholder_text="Ví dụ: nhịp nhanh, tránh lời thoại, kết thúc có lời kêu gọi hành động",
            fg_color=T.BG, border_color=T.LINE,
        )
        self.creative_notes.grid(row=2, column=1, sticky="ew", padx=10, pady=4)

        choices = ctk.CTkFrame(inputs, fg_color="transparent")
        choices.grid(row=3, column=0, columnspan=2, sticky="ew", padx=10, pady=6)
        self.platform = ctk.StringVar(value="youtube")
        self.aspect = ctk.StringVar(value="16:9")
        self.duration = ctk.StringVar(value="5")
        self.shot_count = ctk.StringVar(value="5")
        self.model = ctk.StringVar(value=self.models[0])
        for label, variable, values in (
            ("Nền tảng", self.platform, ["youtube", "tiktok", "instagram", "other"]),
            ("Tỉ lệ", self.aspect, ["16:9", "9:16", "1:1"]),
            ("Giây / shot", self.duration, ["5", "10"]),
            ("Số shot", self.shot_count, [str(n) for n in range(1, P.MAX_SHOTS + 1)]),
        ):
            cell = ctk.CTkFrame(choices, fg_color="transparent")
            cell.pack(side="left", padx=(0, 12))
            ctk.CTkLabel(cell, text=label, text_color=T.MUTED).pack(anchor="w")
            ctk.CTkOptionMenu(
                cell, variable=variable, values=values, width=115,
                fg_color=T.LINE, button_color=T.GOLD, text_color=T.CREAM,
            ).pack(anchor="w", pady=(2, 0))
        self.model_cell = ctk.CTkFrame(choices, fg_color="transparent")
        self.model_cell.pack(side="left", padx=(0, 8))
        ctk.CTkLabel(self.model_cell, text="Model video", text_color=T.MUTED).pack(anchor="w")
        self.model_menu = ctk.CTkOptionMenu(
            self.model_cell, variable=self.model, values=self.models, width=150,
            fg_color=T.LINE, button_color=T.GOLD, text_color=T.CREAM,
        )
        self.model_menu.pack(anchor="w", pady=(2, 0))

        actions = ctk.CTkFrame(inputs, fg_color="transparent")
        actions.grid(row=4, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 10))
        self.ideas_button = ctk.CTkButton(
            actions, text="1. Đề xuất kịch bản", command=self._request_ideas,
            fg_color=T.GOLD, text_color=T.BG,
        )
        self.ideas_button.pack(side="left", padx=(0, 8))
        self.storyboard_button = ctk.CTkButton(
            actions, text="2. Lập storyboard", command=self._request_storyboard,
            fg_color=T.LINE, state="disabled",
        )
        self.storyboard_button.pack(side="left")
        self.status = ctk.CTkLabel(inputs, text="", text_color=T.MUTED, anchor="w")
        self.status.grid(row=5, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 8))

        self.idea_area = ctk.CTkFrame(self.content, fg_color=T.PANEL, corner_radius=8)
        self.idea_area.grid(row=1, column=0, sticky="ew", padx=6, pady=6)
        self.idea_area.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self.idea_area, text="Ý tưởng", text_color=T.GOLD).grid(
            row=0, column=0, sticky="w", padx=10, pady=10)
        self.idea_menu = ctk.CTkOptionMenu(
            self.idea_area, values=["Chưa có ý tưởng"], command=self._select_idea,
            fg_color=T.LINE, button_color=T.GOLD, text_color=T.CREAM,
        )
        self.idea_menu.grid(row=0, column=1, sticky="ew", padx=10, pady=10)
        self.idea_detail = ctk.CTkLabel(
            self.idea_area, text="Tạo ý tưởng để bắt đầu.", text_color=T.MUTED,
            justify="left", anchor="w", wraplength=800,
        )
        self.idea_detail.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 10))
        ctk.CTkLabel(
            self.idea_area, text="Kịch bản có thể chỉnh sửa",
            text_color=T.GOLD, anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 2))
        self.script_editor = ctk.CTkTextbox(self.idea_area, height=100, fg_color=T.BG)
        self.script_editor.grid(row=3, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 10))

        self.asset_area = ctk.CTkFrame(self.content, fg_color=T.PANEL, corner_radius=8)
        self.asset_area.grid(row=2, column=0, sticky="ew", padx=6, pady=6)
        self.plan_area = ctk.CTkFrame(self.content, fg_color="transparent")
        self.plan_area.grid(row=3, column=0, sticky="ew", padx=6, pady=6)
        self.export_button = ctk.CTkButton(
            self.content, text="Tạo dự án video từ storyboard",
            command=self._export, fg_color=T.GOLD, text_color=T.BG,
            state="disabled",
        )
        self.export_button.grid(row=4, column=0, sticky="e", padx=8, pady=12)

    def load_project(self, folder: Path, shot_count: int, models: list[str]) -> None:
        self.project_dir = Path(folder)
        self.update_models(models)
        self.shot_count.set(str(max(1, min(P.MAX_SHOTS, shot_count))))
        self.ideas = []
        self.ideas_source = None
        self.storyboard = None
        self.storyboard_source = None
        self._selected_idea_id = ""
        state_path = self.project_dir / "ai_plan.json"
        load_error = ""
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            state = {}
        except (OSError, ValueError) as exc:
            state = {}
            load_error = f"Không đọc được bản kế hoạch đã lưu: {exc}"
        if not isinstance(state, dict):
            state = {}
            load_error = "File kế hoạch có định dạng không hợp lệ."
        inputs = state.get("inputs") or {}
        self.topic.delete(0, "end")
        self.topic.insert(0, inputs.get("topic", ""))
        self.audience.delete(0, "end")
        self.audience.insert(0, inputs.get("audience", "Người xem phổ thông"))
        self.creative_notes.delete(0, "end")
        self.creative_notes.insert(0, inputs.get("creative_notes", ""))
        self.platform.set(inputs.get("platform", "youtube"))
        self.aspect.set(inputs.get("aspect_ratio", "16:9"))
        self.duration.set(str(inputs.get("duration_seconds", 5)))
        self.shot_count.set(str(inputs.get("shot_count", shot_count)))
        saved_model = inputs.get("video_model")
        if saved_model in self.models:
            self.model.set(saved_model)
        self.ideas = state.get("ideas") or []
        self.ideas_source = state.get("ideas_source")
        self.storyboard = state.get("storyboard")
        self.storyboard_source = state.get("storyboard_source")
        self._set_idea_choices(state.get("selected_idea_id", ""))
        self._render_storyboard()
        self.storyboard_button.configure(state="normal" if self.ideas else "disabled")
        self.export_button.configure(state="normal" if self.storyboard else "disabled")
        self.status.configure(text=load_error, text_color=T.WARN if load_error else T.MUTED)

    def update_models(self, models: list[str]) -> None:
        self.models = models or ["2.6"]
        current = self.model.get()
        self.model_menu.configure(values=self.models)
        self.model.set(current if current in self.models else self.models[0])

    def _input_payload(self) -> dict:
        try:
            shot_count = int(self.shot_count.get())
            duration_seconds = int(self.duration.get())
        except ValueError as exc:
            raise ValueError("Số shot hoặc thời lượng không hợp lệ.") from exc
        if not 1 <= shot_count <= P.MAX_SHOTS or duration_seconds not in {5, 10}:
            raise ValueError("Số shot hoặc thời lượng nằm ngoài giới hạn.")
        topic = self.topic.get().strip()
        if len(topic) < 3:
            raise ValueError("Nhập chủ đề có ít nhất 3 ký tự.")
        return {
            "topic": topic,
            "audience": self.audience.get().strip() or "Người xem phổ thông",
            "platform": self.platform.get(),
            "aspect_ratio": self.aspect.get(),
            "duration_seconds": duration_seconds,
            "shot_count": shot_count,
            "idea_count": 3,
        }

    def _request_ideas(self) -> None:
        try:
            payload = self._input_payload()
        except ValueError as exc:
            messagebox.showwarning("Thiếu dữ liệu", str(exc))
            return
        self._request(
            "Đang nhờ Gemini đề xuất kịch bản…",
            lambda: self.api_factory().generate_ideas(payload),
            lambda result: self._ideas_ready(result, payload),
        )

    def _ideas_ready(self, result: dict, source: dict) -> None:
        self.ideas = result.get("ideas") or []
        self.ideas_source = copy.deepcopy(source)
        self.storyboard = None
        self.storyboard_source = None
        self._set_idea_choices(self.ideas[0].get("id", "") if self.ideas else "")
        self.storyboard_button.configure(state="normal" if self.ideas else "disabled")
        self.export_button.configure(state="disabled")
        self._render_storyboard()
        self.save_current()

    def _set_idea_choices(self, selected_id: str) -> None:
        self._idea_labels = {}
        for index, idea in enumerate(self.ideas, start=1):
            label = f"{index}. {idea.get('title') or 'Ý tưởng'}"
            self._idea_labels[label] = idea
        labels = list(self._idea_labels) or ["Chưa có ý tưởng"]
        self.idea_menu.configure(values=labels)
        selected = next(
            (label for label, idea in self._idea_labels.items() if idea.get("id") == selected_id),
            labels[0],
        )
        self.idea_menu.set(selected)
        self._select_idea(selected)

    def _selected_idea(self) -> dict | None:
        return self._idea_labels.get(self.idea_menu.get())

    def _select_idea(self, label: str) -> None:
        idea = self._idea_labels.get(label)
        if not idea:
            self.idea_detail.configure(text="Tạo ý tưởng để bắt đầu.")
            self.script_editor.delete("1.0", "end")
            return
        idea_id = idea.get("id", "")
        if self._selected_idea_id and self._selected_idea_id != idea_id:
            previous = next(
                (item for item in self.ideas if item.get("id") == self._selected_idea_id),
                None,
            )
            if previous:
                previous["script"] = self.script_editor.get("1.0", "end").strip()
        if self._selected_idea_id and self._selected_idea_id != idea_id and self.storyboard:
            self.storyboard = None
            self.storyboard_source = None
            self.export_button.configure(state="disabled")
            self._render_storyboard()
        self._selected_idea_id = idea_id
        self.idea_detail.configure(
            text=(
                f"Hook: {idea.get('hook', '')}\n\n"
                f"Tóm tắt: {idea.get('synopsis', '')}\n\n"
                f"Kịch bản: {idea.get('script', '')}\n\n"
                f"Phong cách: {idea.get('visual_style', '')}"
            )
        )
        self.script_editor.delete("1.0", "end")
        self.script_editor.insert("1.0", idea.get("script", ""))

    def _request_storyboard(self) -> None:
        try:
            current_inputs = self._input_payload()
            if not self.ideas_source or any(
                current_inputs[key] != self.ideas_source.get(key)
                for key in ("topic", "audience", "platform")
            ):
                raise ValueError(
                    "Chủ đề, đối tượng hoặc nền tảng đã đổi. Hãy đề xuất kịch bản mới trước."
                )
            payload = self._storyboard_payload()
        except ValueError as exc:
            messagebox.showwarning("Thiếu dữ liệu", str(exc))
            return
        self._request(
            "Gemini đang phân tích kịch bản thành storyboard…",
            lambda: self.api_factory().generate_storyboard(payload),
            lambda result: self._storyboard_ready(result, payload),
        )

    def _storyboard_payload(self) -> dict:
        idea = self._selected_idea()
        if not idea:
            raise ValueError("Hãy tạo và chọn một ý tưởng trước.")
        payload = self._input_payload()
        edited_script = self.script_editor.get("1.0", "end").strip()
        if not edited_script:
            raise ValueError("Hãy bổ sung kịch bản cho ý tưởng đã chọn.")
        payload["selected_idea"] = {**idea, "script": edited_script}
        payload["video_model"] = self.model.get()
        payload["creative_notes"] = self.creative_notes.get().strip()
        return payload

    def _storyboard_ready(self, result: dict, source: dict) -> None:
        self.storyboard = result
        self.storyboard_source = copy.deepcopy(source)
        self._render_storyboard()
        self.export_button.configure(state="normal")
        self.save_current()

    def _render_storyboard(self) -> None:
        self._prompt_widgets = {}
        for child in self.asset_area.winfo_children():
            child.destroy()
        for child in self.plan_area.winfo_children():
            child.destroy()
        if not self.storyboard:
            ctk.CTkLabel(
                self.plan_area, text="Storyboard sẽ xuất hiện ở đây sau khi được tạo.",
                text_color=T.MUTED,
            ).pack(anchor="w", padx=8, pady=10)
            return

        ctk.CTkLabel(
            self.asset_area, text="Continuity bible và ảnh tham chiếu",
            font=T.FONT_HEAD, text_color=T.GOLD, anchor="w",
        ).pack(fill="x", padx=10, pady=(10, 4))
        for item in self.storyboard.get("continuity_bible") or []:
            ctk.CTkLabel(
                self.asset_area,
                text=f"{item.get('name', '')} · {item.get('kind', '')}: {item.get('description', '')}",
                text_color=T.CREAM, justify="left", anchor="w", wraplength=900,
            ).pack(fill="x", padx=12, pady=2)
        for asset in self.storyboard.get("assets") or []:
            queries = " · ".join(asset.get("search_queries") or [])
            ctk.CTkLabel(
                self.asset_area,
                text=f"{asset.get('name', '')} — {asset.get('description', '')}\n"
                     f"Tìm ảnh: {queries}\nPrompt ảnh tham chiếu: {asset.get('image_prompt', '')}",
                text_color=T.MUTED, justify="left", anchor="w", wraplength=900,
            ).pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(
            self.plan_area, text=self.storyboard.get("title", "Storyboard"),
            font=T.FONT_HEAD, text_color=T.GOLD, anchor="w",
        ).pack(fill="x", pady=(4, 2))
        ctk.CTkLabel(
            self.plan_area, text=self.storyboard.get("logline", ""),
            text_color=T.MUTED, anchor="w", wraplength=900, justify="left",
        ).pack(fill="x", pady=(0, 8))
        for index, shot in enumerate(self.storyboard.get("shots") or []):
            card = ctk.CTkFrame(self.plan_area, fg_color=T.PANEL, corner_radius=8)
            card.pack(fill="x", pady=5)
            ctk.CTkLabel(
                card,
                text=f"Shot {index + 1} · {shot.get('summary', '')}",
                font=("Segoe UI", 13, "bold"), text_color=T.GOLD, anchor="w",
                wraplength=900, justify="left",
            ).pack(fill="x", padx=10, pady=(8, 3))
            ctk.CTkLabel(
                card,
                text=f"Hành động: {shot.get('action', '')}\nCamera: {shot.get('camera', '')}\n"
                     f"Bối cảnh: {shot.get('location', '')}",
                text_color=T.CREAM, anchor="w", wraplength=900, justify="left",
            ).pack(fill="x", padx=10, pady=(0, 6))
            for key, label in (
                (
                    "start_frame_prompt",
                    "Prompt khung đầu" if index == 0 else
                    "Prompt khung đầu (tham khảo; shot sẽ nối từ ảnh cuối trước)",
                ),
                ("end_frame_prompt", "Prompt khung cuối"),
                ("video_prompt", "Prompt chuyển động video"),
            ):
                ctk.CTkLabel(card, text=label, text_color=T.MUTED, anchor="w").pack(
                    fill="x", padx=10, pady=(4, 0))
                editor = ctk.CTkTextbox(card, height=64, fg_color=T.BG)
                editor.pack(fill="x", padx=10, pady=(2, 4))
                editor.insert("1.0", shot.get(key, ""))
                self._prompt_widgets[(index, key)] = editor

    def _request(self, status: str, action, on_success) -> None:
        if self._busy:
            return
        self._busy = True
        self.status.configure(text=status, text_color=T.GOLD)
        self.ideas_button.configure(state="disabled")
        self.storyboard_button.configure(state="disabled")

        def work():
            result = None
            error = None
            try:
                result = action()
            except (ApiError, httpx.HTTPError, ValueError) as exc:
                error = str(exc)

            def finish():
                if not self.winfo_exists():
                    return
                self._busy = False
                self.ideas_button.configure(state="normal")
                self.storyboard_button.configure(
                    state="normal" if self.ideas else "disabled",
                )
                if error:
                    self.status.configure(text=error, text_color=T.WARN)
                    return
                self.status.configure(text="Hoàn tất · hãy xem và chỉnh sửa trước khi áp dụng.", text_color=T.OK)
                on_success(result or {})

            self.after(0, finish)

        threading.Thread(target=work, daemon=True).start()

    def _edited_storyboard(self) -> dict | None:
        if not self.storyboard:
            return None
        result = copy.deepcopy(self.storyboard)
        for (index, key), editor in self._prompt_widgets.items():
            result["shots"][index][key] = editor.get("1.0", "end").strip()
        return result

    def save_current(self) -> None:
        if not self.project_dir:
            return
        selected_idea = self._selected_idea()
        if selected_idea:
            selected_idea["script"] = self.script_editor.get("1.0", "end").strip()
        try:
            inputs = self._input_payload()
        except ValueError:
            inputs = {
                "topic": self.topic.get().strip(),
                "audience": self.audience.get().strip(),
                "platform": self.platform.get(),
                "aspect_ratio": self.aspect.get(),
                "duration_seconds": self.duration.get(),
                "shot_count": self.shot_count.get(),
                "idea_count": 3,
            }
        inputs["video_model"] = self.model.get()
        inputs["creative_notes"] = self.creative_notes.get().strip()
        state = {
            "inputs": inputs,
            "ideas": self.ideas,
            "ideas_source": self.ideas_source,
            "selected_idea_id": (selected_idea or {}).get("id", ""),
            "storyboard": self._edited_storyboard(),
            "storyboard_source": self.storyboard_source,
        }
        path = self.project_dir / "ai_plan.json"
        temp = path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(path)
        except OSError as exc:
            self.status.configure(text=f"Không lưu được kế hoạch trên máy: {exc}", text_color=T.WARN)

    def _export(self) -> None:
        if not self.project_dir or not self.storyboard:
            return
        storyboard = self._edited_storyboard()
        if not storyboard:
            return
        try:
            current_source = self._storyboard_payload()
        except ValueError as exc:
            messagebox.showwarning("Thiếu dữ liệu", str(exc))
            return
        if current_source != self.storyboard_source:
            messagebox.showwarning(
                "Kế hoạch đã thay đổi",
                "Chủ đề, kịch bản hoặc thông số đã thay đổi sau khi lập storyboard. "
                "Hãy lập storyboard lại trước khi chuyển.",
            )
            return
        if any(
            not (shot.get("video_prompt") or "").strip()
            or not (shot.get("end_frame_prompt") or "").strip()
            for shot in storyboard.get("shots") or []
        ):
            messagebox.showwarning(
                "Thiếu prompt",
                "Mỗi shot cần có prompt khung cuối và prompt video trước khi chuyển.",
            )
            return
        if not (storyboard["shots"][0].get("start_frame_prompt") or "").strip():
            messagebox.showwarning(
                "Thiếu prompt",
                "Shot đầu tiên cần có prompt khung đầu trước khi chuyển.",
            )
            return
        self.save_current()
        try:
            settings = self._input_payload()
        except ValueError as exc:
            messagebox.showwarning("Thiếu dữ liệu", str(exc))
            return
        settings["video_model"] = self.model.get()
        self.on_export(
            storyboard.get("title") or self.project_dir.name,
            storyboard,
            settings,
        )
