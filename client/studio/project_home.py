"""Project management landing page with workflow and shot count fixed at creation."""
from datetime import datetime
import customtkinter as ctk
from studio import projects as P, theme as T
from studio.job import DEFAULT_VIDEO_MODE, MAX_SHOTS, VIDEO_MODES


def status_label(status):
    if status == "success":
        return "Đã hoàn thành", T.OK
    if status in {"queued", "running"}:
        return "Đang tạo video", T.GOLD
    return "Đang chỉnh sửa", T.MUTED


class ProjectHome(ctk.CTkFrame):
    def __init__(self, parent, on_open, on_delete, on_create):
        super().__init__(parent, fg_color=T.BG)
        self.on_open, self.on_delete = on_open, on_delete
        ctk.CTkLabel(self, text="Dự án của bạn", font=("Georgia", 28), text_color=T.CREAM).pack(pady=(28, 4))
        ctk.CTkLabel(self, text="Mỗi dự án là một workflow riêng. Dữ liệu được lưu trên máy này.",
                     text_color=T.MUTED).pack(pady=(0, 16))
        ctk.CTkButton(self, text="+  Tạo dự án mới", command=on_create, height=42,
                      width=220, fg_color=T.GOLD, text_color=T.BG).pack(pady=(0, 24))
        self.grid_box = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.grid_box.pack(fill="both", expand=True, padx=22, pady=(0, 20))
        for col in range(3):
            self.grid_box.grid_columnconfigure(col, weight=1, uniform="projects")

    def refresh(self):
        for w in self.grid_box.winfo_children():
            w.destroy()
        rows = P.list_projects()
        if not rows:
            ctk.CTkLabel(self.grid_box, text="Chưa có dự án. Bấm Tạo dự án mới để bắt đầu.",
                         text_color=T.MUTED).grid(row=0, column=0, columnspan=3, pady=50)
        for index, item in enumerate(rows):
            card = ctk.CTkFrame(self.grid_box, fg_color=T.PANEL, border_width=1,
                               border_color=T.LINE, corner_radius=10)
            card.grid(row=index // 3, column=index % 3, sticky="nsew", padx=8, pady=8)
            name = item.get("name") or "Dự án"
            ctk.CTkLabel(card, text=name, font=("Segoe UI", 17, "bold"), anchor="w",
                         wraplength=230, justify="left").pack(fill="x", padx=18, pady=(18, 10))
            label = P.WORKFLOWS.get(item["workflow"], item["workflow"])
            ctk.CTkLabel(card, text=label, text_color=T.GOLD, anchor="w").pack(fill="x", padx=18)
            try:
                created = datetime.fromisoformat(item["created"]).strftime("%d/%m/%Y · %H:%M")
            except (ValueError, KeyError):
                created = "—"
            ctk.CTkLabel(card, text="Ngày tạo: " + created, text_color=T.MUTED, anchor="w").pack(fill="x", padx=18, pady=5)
            state, color = status_label(item.get("status"))
            ctk.CTkLabel(card, text="●  " + state, text_color=color, anchor="w").pack(fill="x", padx=18, pady=(2, 16))
            buttons = ctk.CTkFrame(card, fg_color="transparent")
            buttons.pack(fill="x", padx=18, pady=(0, 18))
            ctk.CTkButton(buttons, text="Xem dự án", width=120, fg_color=T.LINE,
                          command=lambda f=item["folder"]: self.on_open(f)).pack(side="left")
            ctk.CTkButton(buttons, text="Xóa", width=55, fg_color=T.WARN,
                          command=lambda f=item["folder"]: self.on_delete(f)).pack(side="right")


class CreateProjectDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_created):
        super().__init__(parent)
        self.title("Tạo dự án mới")
        self.geometry("640x760")
        self.transient(parent)
        self.grab_set()
        self.configure(fg_color=T.BG)
        ctk.CTkLabel(self, text="Chọn workflow cho dự án", font=("Georgia", 24),
                     text_color=T.GOLD).pack(pady=(24, 10))
        self.name = ctk.CTkEntry(self, placeholder_text="Tên dự án", height=38)
        self.name.pack(fill="x", padx=28, pady=8)
        ctk.CTkLabel(self, text="Workflow, số lượng và chế độ tạo video được cố định sau khi tạo.",
                     wraplength=540, text_color=T.MUTED).pack(padx=28, pady=8)
        self.choice = ctk.StringVar(value="transition_video")
        for key, label in P.WORKFLOWS.items():
            if key == "youtube_production":
                continue
            text = label if key in P.SUPPORTED_WORKFLOWS else label + "  —  Đang phát triển"
            ctk.CTkRadioButton(self, text=text, variable=self.choice, value=key,
                               fg_color=T.GOLD).pack(fill="x", padx=40, pady=12)
        self.shot_count_row = ctk.CTkFrame(self, fg_color="transparent")
        self.shot_count_label = ctk.CTkLabel(self.shot_count_row, text="", text_color=T.MUTED)
        self.shot_count_label.pack(side="left")
        self.shot_count = ctk.CTkEntry(self.shot_count_row, width=80)
        self.shot_count.pack(side="right")
        self.shot_count.insert(0, "1")
        self.single_video_note = ctk.CTkLabel(
            self, text="Video đơn luôn gồm 1 video.", text_color=T.MUTED,
        )
        self.video_mode = ctk.StringVar(value=DEFAULT_VIDEO_MODE)
        self.video_mode_frame = ctk.CTkFrame(self, fg_color="transparent")
        ctk.CTkLabel(
            self.video_mode_frame, text="Cách tạo video",
            text_color=T.GOLD, font=T.FONT_HEAD,
        ).pack(anchor="w", pady=(4, 2))
        for key, label in VIDEO_MODES.items():
            ctk.CTkRadioButton(
                self.video_mode_frame, text=label, variable=self.video_mode,
                value=key, fg_color=T.GOLD,
            ).pack(fill="x", pady=4)
        self.error = ctk.CTkLabel(self, text="", text_color="#e3a69a")
        self.error.pack()
        self.choice.trace_add("write", lambda *_: self._update_project_options())
        self._update_project_options()

        def create():
            name = self.name.get().strip()
            if not name:
                self.error.configure(text="Nhập tên dự án trước khi tạo.")
                return
            workflow = self.choice.get()
            try:
                shot_count = 1 if workflow == "single_video" else int(self.shot_count.get())
            except ValueError:
                self.error.configure(text=f"Số lượng phải là số từ 1 đến {MAX_SHOTS}.")
                return
            if not 1 <= shot_count <= MAX_SHOTS:
                self.error.configure(text=f"Số lượng phải từ 1 đến {MAX_SHOTS}.")
                return
            folder = P.create(name, workflow, shot_count, self.video_mode.get())
            self.destroy()
            on_created(str(folder))

        ctk.CTkButton(self, text="Tạo dự án", command=create, fg_color=T.GOLD,
                      text_color=T.BG, height=40).pack(pady=12)

    def _update_project_options(self):
        self.shot_count_row.pack_forget()
        self.single_video_note.pack_forget()
        self.video_mode_frame.pack_forget()
        workflow = self.choice.get()
        if workflow == "single_video":
            self.shot_count.delete(0, "end")
            self.shot_count.insert(0, "1")
            self.single_video_note.pack(before=self.error, padx=40, pady=8, anchor="w")
        else:
            label = "Số video song song" if workflow == "batch_video" else "Số shot"
            self.shot_count_label.configure(text=f"{label} (1–{MAX_SHOTS})")
            if workflow == "ai_video" and self.shot_count.get() == "1":
                self.shot_count.delete(0, "end")
                self.shot_count.insert(0, "5")
            self.shot_count_row.pack(before=self.error, fill="x", padx=40, pady=8)
        if workflow in P.VIDEO_WORKFLOWS:
            self.video_mode_frame.pack(before=self.error, fill="x", padx=40, pady=(4, 8))
