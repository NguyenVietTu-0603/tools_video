"""Project-tree navigation and connection controls."""
from urllib.parse import urlsplit

import customtkinter as ctk
from studio import projects as P
from studio import theme as T


class ProjectSidebar(ctk.CTkFrame):
    def __init__(self, parent, *, on_create, on_select, on_settings, on_results, on_connect, on_check):
        super().__init__(parent, fg_color=T.PANEL, corner_radius=10)
        self.on_select = on_select
        self.on_settings = on_settings
        self.on_results = on_results
        self.rows = []
        self.current = ""
        self.expanded = set()
        self.search = ctk.StringVar()
        self.search.trace_add("write", lambda *_: self.render())
        ctk.CTkLabel(self, text="Không gian dự án", font=T.FONT_HEAD, text_color=T.GOLD,
                     anchor="w").pack(fill="x", padx=12, pady=(12, 2))
        ctk.CTkLabel(self, text="Chọn dự án, rồi chọn workflow", text_color=T.MUTED,
                     font=T.FONT_SMALL, anchor="w").pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkButton(self, text="+  Tạo dự án", command=on_create,
                      fg_color=T.GOLD, text_color=T.BG, hover_color="#d4b584",
                      height=34, font=("Segoe UI", 12)).pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkEntry(self, textvariable=self.search, placeholder_text="Tìm dự án…",
                     fg_color=T.BG, border_color=T.LINE, height=28).pack(fill="x", padx=10, pady=(0, 6))
        footer = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=8)
        footer.pack(side="bottom", fill="x", padx=8, pady=8)
        self.connection = ctk.CTkLabel(footer, text="●  Chưa kiểm tra kết nối",
                                       text_color=T.MUTED, anchor="w", font=("Segoe UI", 10))
        self.connection.pack(fill="x", padx=8, pady=(6, 0))
        self.host = ctk.CTkLabel(footer, text="", text_color=T.MUTED, anchor="w", font=("Segoe UI", 10))
        self.host.pack(fill="x", padx=8, pady=(0, 4))
        ctk.CTkButton(footer, text="Kết nối & key", command=on_connect,
                      fg_color=T.LINE, hover_color="#3a322c", height=28).pack(fill="x", padx=6, pady=(0, 3))
        ctk.CTkButton(footer, text="Kiểm tra", command=on_check,
                      fg_color="transparent", border_width=1, border_color=T.LINE,
                      hover_color=T.LINE, text_color=T.CREAM, height=28, font=("Segoe UI", 10)).pack(fill="x", padx=6, pady=(0, 6))

        self.tree = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.tree.pack(fill="both", expand=True, padx=4, pady=(0, 4))

    def update_projects(self, rows, current):
        changed = self.current != str(current or "")
        self.rows = rows
        self.current = str(current or "")
        if changed and self.current:
            self.expanded.add(self.current)
        self.render()

    def toggle(self, folder):
        if folder in self.expanded:
            self.expanded.remove(folder)
        else:
            self.expanded.add(folder)
        self.render()

    def render(self):
        for child in self.tree.winfo_children():
            child.destroy()
        query = self.search.get().strip().casefold()
        rows = [r for r in self.rows if query in r.get("name", "").casefold()]
        if not rows:
            ctk.CTkLabel(self.tree, text="Không tìm thấy dự án" if query else "Chưa có dự án",
                         text_color=T.MUTED).pack(pady=16)
        for row in rows:
            folder = row["folder"]
            active = folder == self.current
            opened = folder in self.expanded
            node = ctk.CTkFrame(self.tree, fg_color=T.BG if active else "transparent", corner_radius=6)
            node.pack(fill="x", pady=2)
            head = ctk.CTkFrame(node, fg_color="transparent")
            head.pack(fill="x")
            ctk.CTkButton(head, text="▾" if opened else "▸", width=22,
                          fg_color="transparent", hover_color=T.LINE, font=("Segoe UI", 10),
                          command=lambda f=folder: self.toggle(f)).pack(side="left")
            name = row.get("name") or "Dự án"
            ctk.CTkButton(head, text=name if len(name) < 22 else name[:20] + "…", anchor="w",
                          fg_color="transparent", hover_color=T.LINE, text_color=T.GOLD if active else T.CREAM,
                          font=("Segoe UI", 11), height=26,
                          command=lambda f=folder: self.on_select(f)).pack(side="left", fill="x", expand=True)
            if not opened:
                continue
            branches = ctk.CTkFrame(node, fg_color="transparent", border_width=0)
            branches.pack(fill="x", padx=(22, 4), pady=(0, 4))
            workflow = row.get("workflow") or "transition_video"
            label = P.WORKFLOWS.get(workflow, workflow)
            ctk.CTkButton(branches, text=label, anchor="w", height=30,
                          fg_color=T.LINE if active else "transparent", text_color=T.CREAM,
                          hover_color=T.LINE, font=("Segoe UI", 10),
                          command=lambda f=folder: self.on_select(f)).pack(fill="x", pady=2)
            if workflow not in P.SUPPORTED_WORKFLOWS:
                ctk.CTkLabel(branches, text="Đang phát triển", text_color=T.MUTED,
                             font=("Segoe UI", 9), anchor="w").pack(fill="x", padx=8)
            ctk.CTkFrame(branches, height=1, fg_color=T.LINE).pack(fill="x", pady=4)
            ctk.CTkButton(branches, text="Kết quả", anchor="w", height=28, fg_color="transparent",
                          hover_color=T.LINE, text_color=T.MUTED, font=("Segoe UI", 10),
                          command=lambda f=folder: self.on_results(f)).pack(fill="x", pady=1)
            ctk.CTkButton(branches, text="Thiết lập", anchor="w", height=28, fg_color="transparent",
                          hover_color=T.LINE, text_color=T.MUTED, font=("Segoe UI", 10),
                          command=lambda f=folder: self.on_settings(f)).pack(fill="x", pady=1)

    def set_connection(self, text, color, url):
        self.connection.configure(text="●  " + text, text_color=color)
        parsed = urlsplit(url)
        host = parsed.netloc or "Chưa đặt máy chủ"
        self.host.configure(text=host[:28])
