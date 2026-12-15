"""不依赖浏览器的原生兜底界面（tkinter）。

只有在所有浏览器窗口都打不开时才会用到；功能和网页版一致：
连接设备（USB / 无线）、输入经纬度、应用 / 还原、查看日志。
"""
from __future__ import annotations

import json
import queue
import threading
import time
import tkinter as tk
import urllib.request
from tkinter import ttk

BG = "#0d1219"
BG2 = "#121a26"
FG = "#e8eef8"
MUTED = "#8b98ab"
ACCENT = "#3d8bff"


class TkApp:
    def __init__(self, root: tk.Tk, base_url: str) -> None:
        self.root = root
        self.base = base_url.rstrip("/")
        self.cmds: "queue.Queue[tuple[str, dict]]" = queue.Queue()
        self.updates: "queue.Queue[dict]" = queue.Queue()
        self.last_log = 0

        root.title("iPhone 位置工作室")
        root.geometry("560x620")
        root.minsize(480, 520)
        root.configure(bg=BG)

        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TButton", padding=6)
        style.configure("Accent.TButton", foreground="#ffffff", background=ACCENT)

        # 状态
        self.status = tk.Label(root, text="正在连接本地服务…", bg=BG, fg=FG, anchor="w",
                               font=("Microsoft YaHei UI", 11, "bold"))
        self.status.pack(fill="x", padx=14, pady=(14, 6))

        # 设备操作
        row1 = tk.Frame(root, bg=BG)
        row1.pack(fill="x", padx=14, pady=4)
        for text, cmd in (("扫描设备", ("/api/refresh", {})),
                          ("连接 USB", ("/api/connect", {"wireless": False})),
                          ("连接无线", ("/api/connect", {"wireless": True})),
                          ("断开", ("/api/disconnect", {}))):
            ttk.Button(row1, text=text, command=lambda c=cmd: self.post(*c)).pack(side="left", padx=(0, 6))

        # 坐标
        box = tk.LabelFrame(root, text=" 目标位置（WGS-84） ", bg=BG, fg=MUTED, bd=1, relief="solid")
        box.pack(fill="x", padx=14, pady=10)
        line = tk.Frame(box, bg=BG)
        line.pack(fill="x", padx=8, pady=8)
        tk.Label(line, text="纬度", bg=BG, fg=MUTED).pack(side="left")
        self.lat = tk.Entry(line, width=14, bg=BG2, fg=FG, insertbackground=FG, relief="flat")
        self.lat.pack(side="left", padx=(6, 14), ipady=4)
        tk.Label(line, text="经度", bg=BG, fg=MUTED).pack(side="left")
        self.lon = tk.Entry(line, width=14, bg=BG2, fg=FG, insertbackground=FG, relief="flat")
        self.lon.pack(side="left", padx=(6, 0), ipady=4)

        line2 = tk.Frame(box, bg=BG)
        line2.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(line2, text="应用到手机", style="Accent.TButton",
                   command=self.apply_point).pack(side="left")
        ttk.Button(line2, text="还原真实位置",
                   command=lambda: self.post("/api/clear", {})).pack(side="left", padx=6)

        # 日志
        self.log = tk.Text(root, bg="#080c12", fg="#8b98ab", relief="flat", height=12,
                           font=("Consolas", 9), state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        threading.Thread(target=self._worker, daemon=True).start()
        root.after(300, self._drain)

    # ---------------------------------------------------------------- 网络
    def post(self, path: str, payload: dict) -> None:
        self.cmds.put((path, payload))

    def _request(self, path: str, payload: dict | None = None) -> dict:
        url = self.base + path
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if payload is not None else "GET")
        with urllib.request.urlopen(req, timeout=6) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _worker(self) -> None:
        while True:
            try:
                while True:
                    path, payload = self.cmds.get_nowait()
                    try:
                        self._request(path, payload)
                    except Exception:
                        pass
            except queue.Empty:
                pass
            try:
                self.updates.put(self._request("/api/state?since=0"))
            except Exception:
                self.updates.put({})
            time.sleep(1.2)

    # ---------------------------------------------------------------- 界面
    def _drain(self) -> None:
        try:
            while True:
                data = self.updates.get_nowait()
                self._render(data)
        except queue.Empty:
            pass
        self.root.after(300, self._drain)

    def _render(self, data: dict) -> None:
        st = (data or {}).get("state") or {}
        device = st.get("device") or {}
        session = st.get("session") or {}
        if session.get("active"):
            via = {"wifi": "Wi-Fi", "rsd": "USB"}.get(session.get("transport"), "USB")
            self.status.config(text=f"已连接：{device.get('name') or 'iPhone'} · iOS {device.get('version') or '?'} · {via}",
                               fg="#7ee2b8")
        elif st.get("busy"):
            self.status.config(text=f"处理中：{st.get('phase') or ''}", fg="#f5b544")
        else:
            self.status.config(text="未连接（插线后点「连接 USB」，或先做无线配对）", fg=MUTED)

        for entry in (data or {}).get("logs") or []:
            if entry.get("id", 0) <= self.last_log:
                continue
            self.last_log = entry.get("id", 0)
            self.log.configure(state="normal")
            self.log.insert("end", f"[{time.strftime('%H:%M:%S', time.localtime(entry.get('t', 0)))}] {entry.get('msg', '')}\n")
            self.log.see("end")
            self.log.configure(state="disabled")

    def apply_point(self) -> None:
        try:
            lat = float(self.lat.get().strip())
            lon = float(self.lon.get().strip())
        except ValueError:
            self.status.config(text="请输入有效的经纬度", fg="#f87171")
            return
        self.post("/api/set", {"lat": lat, "lon": lon})


def run(base_url: str) -> None:
    root = tk.Tk()
    TkApp(root, base_url)
    root.mainloop()
