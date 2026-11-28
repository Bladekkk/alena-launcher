#!/usr/bin/env python3
"""Лаунчер для Алёны — минималистичный запуск Minecraft (Vanilla/Forge/Fabric/NeoForge) со сборками."""

import ctypes
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import uuid
from pathlib import Path
from typing import Any

import customtkinter as ctk
import minecraft_launcher_lib as mll
from PIL import Image, ImageDraw

APP_NAME = "alena-launcher"
APP_VERSION = "1.1"
DEFAULT_NICK = "misaxqz"
VERSIONS = ["26.3", "1.21.1", "1.20.1", "1.16.5"]
ENGINES = ["Vanilla", "Forge", "Fabric", "NeoForge"]
ENGINE_IDS = {"Vanilla": "vanilla", "Forge": "forge", "Fabric": "fabric", "NeoForge": "neoforge"}

BG = "#0A0B0D"
CARD = "#101216"
FIELD = "#0B0D11"
STROKE = "#20242B"
TEXT = "#EDEFF2"
MUTED = "#7A828F"
ACCENT = "#F5B47E"
ACCENT_HOVER = "#FFC79A"
ACCENT_DARK = "#16110D"

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
MC_DIR = BASE_DIR / "minecraft"
CONFIG_FILE = BASE_DIR / "launcher_config.json"
LOG_FILE = BASE_DIR / "launcher.log"
BUILDS_FILE = BASE_DIR / "builds.json"


def _normalize_neoforge_version(self, minecraft_version: str) -> str:
    minecraft_version = minecraft_version.removesuffix(".0")
    return minecraft_version if int(minecraft_version.split(".")[0]) >= 26 else f"1.{minecraft_version}"


mll.mod_loader.Neoforge._normalize_minecraft_version = _normalize_neoforge_version


def total_ram_gb() -> int:
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return int(status.ullTotalPhys / (1024 ** 3))


def recommended_ram_gb(total: int) -> int:
    if total <= 4:
        return 1
    if total <= 8:
        return 2
    if total <= 16:
        return 4
    return 6


def offline_uuid(name: str) -> str:
    return str(uuid.UUID(bytes=hashlib.md5(f"OfflinePlayer:{name}".encode()).digest(), version=3))


def folder_icon(color: str, size: int = 20) -> ctk.CTkImage:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 22, 60, 56), radius=9, fill=color)
    d.rounded_rectangle((4, 12, 32, 30), radius=7, fill=color)
    return ctk.CTkImage(img, size=(size, size))


def play_icon(color: str, size: int = 18) -> ctk.CTkImage:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(img).polygon([(22, 12), (52, 32), (22, 52)], fill=color)
    return ctk.CTkImage(img, size=(size, size))


def app_icon() -> Path | None:
    try:
        path = Path(tempfile.gettempdir()) / "alena-launcher.ico"
        if path.exists():
            return path
        img = Image.new("RGBA", (256, 256), (10, 11, 13, 255))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((6, 6, 250, 250), radius=58, fill=(16, 18, 22, 255))
        d.ellipse((72, 80, 184, 192), fill=(245, 180, 126, 255))
        d.rectangle((50, 136, 206, 250), fill=(16, 18, 22, 255))
        d.line((62, 136, 194, 136), fill=(245, 180, 126, 255), width=5)
        img.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return path
    except Exception:
        return None


class BuildManager:
    def __init__(self):
        self.builds: list[dict[str, Any]] = []
        self.load()

    def load(self):
        try:
            if BUILDS_FILE.exists():
                with open(BUILDS_FILE, "r", encoding="utf-8") as f:
                    self.builds = json.load(f)
        except Exception:
            self.builds = []

    def save(self):
        try:
            with open(BUILDS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.builds, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def add(self, name: str, version: str, engine: str) -> None:
        build_id = f"{name}_{int(time.time())}"
        self.builds.append({"id": build_id, "name": name, "version": version, "engine": engine})
        self.save()

    def remove(self, build_id: str) -> None:
        self.builds = [b for b in self.builds if b["id"] != build_id]
        self.save()

    def get_names(self) -> list[str]:
        return [b["name"] for b in self.builds]

    def get_by_name(self, name: str) -> dict | None:
        for b in self.builds:
            if b["name"] == name:
                return b
        return None


class Launcher(ctk.CTk):
    W, H = 1000, 620
    DRAWER_W = 392

    def __init__(self) -> None:
        super().__init__(fg_color=BG)
        self.title("лаунчер для алены")
        self.geometry(f"{self.W}x{self.H}")
        self.resizable(False, False)
        if (icon := app_icon()) is not None:
            try:
                self.iconbitmap(str(icon))
            except tk.TclError:
                pass

        self.events: queue.Queue = queue.Queue()
        self.running = False
        self.drawer_open = False
        self._drawer_x = self.W + 20
        self._log_buffer = []
        self.builds = BuildManager()

        self._build()
        self._load_config()
        self.after(0, self._dark_titlebar)
        self.after(80, self._pump)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _dark_titlebar(self) -> None:
        if os.name != "nt":
            return
        try:
            from ctypes import byref, c_int
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            dwm = ctypes.windll.dwmapi
            for attr, value in ((20, 1), (35, 0x000D0B0A), (36, 0x00F2EFED), (34, 0x002B2420)):
                dwm.DwmSetWindowAttribute(hwnd, attr, byref(c_int(value)), ctypes.sizeof(c_int))
        except Exception:
            pass

    def _build(self) -> None:
        horizon = tk.Canvas(self, width=self.W, height=230, bg=BG, highlightthickness=0)
        horizon.place(x=0, y=self.H - 230)
        for i in range(230):
            t = (i / 229) ** 2.1
            color = "#%02x%02x%02x" % (
                int(0x0A + (0x2A - 0x0A) * t),
                int(0x0B + (0x17 - 0x0B) * t),
                int(0x0D + (0x0E - 0x0D) * t),
            )
            horizon.create_line(0, i, self.W, i, fill=color)

        ctk.CTkFrame(self, width=7, height=7, corner_radius=4, fg_color=ACCENT).place(x=36, y=33)
        ctk.CTkLabel(self, text="лаунчер для алены", text_color=MUTED,
                     font=ctk.CTkFont("Segoe UI", 13)).place(x=52, y=27)

        tabs_frame = ctk.CTkFrame(self, fg_color="transparent", height=34)
        tabs_frame.place(x=self.W - 36 - 240, y=24)
        
        self.tab_play = ctk.CTkButton(tabs_frame, text="играть", width=74, height=34, corner_radius=10,
                                      fg_color="#12151A", hover_color="#1A1E25", border_width=1, border_color=STROKE,
                                      text_color=TEXT, font=ctk.CTkFont("Segoe UI", 12),
                                      command=lambda: self._switch_tab("play"))
        self.tab_play.pack(side="left")

        self.tab_builds = ctk.CTkButton(tabs_frame, text="сборки", width=74, height=34, corner_radius=10,
                                        fg_color="#12151A", hover_color="#1A1E25", border_width=1, border_color=STROKE,
                                        text_color=TEXT, font=ctk.CTkFont("Segoe UI", 12),
                                        command=lambda: self._switch_tab("builds"))
        self.tab_builds.pack(side="left", padx=(8, 0))

        self.logs_button = ctk.CTkButton(tabs_frame, text="логи  ›", width=74, height=34, corner_radius=10,
                                         fg_color="#12151A", hover_color="#1A1E25", border_width=1, border_color=STROKE,
                                         text_color=TEXT, font=ctk.CTkFont("Segoe UI", 12),
                                         command=lambda: self._slide_drawer(not self.drawer_open))
        self.logs_button.pack(side="left", padx=(8, 0))

        self.play_card = ctk.CTkFrame(self, width=520, fg_color=CARD, corner_radius=18,
                                      border_width=1, border_color=STROKE)
        self._build_play_card()

        self.builds_card = ctk.CTkFrame(self, width=520, fg_color=CARD, corner_radius=18,
                                        border_width=1, border_color=STROKE)
        self._build_builds_card()

        self._build_drawer()
        self._switch_tab("play")

    def _build_play_card(self) -> None:
        card = self.play_card

        ctk.CTkLabel(card, text="ник", text_color=MUTED,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", padx=28, pady=(24, 6))
        self.nick = ctk.CTkEntry(card, width=464, height=42, corner_radius=10, border_width=1,
                                 fg_color=FIELD, border_color=STROKE, text_color=TEXT,
                                 font=ctk.CTkFont("Segoe UI", 14))
        self.nick.pack(fill="x", padx=28)

        ctk.CTkLabel(card, text="сборка", text_color=MUTED,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", padx=28, pady=(18, 6))
        self.build_select = ctk.CTkOptionMenu(
            card, values=["<создать новую>"], width=464, height=40, corner_radius=10,
            fg_color=FIELD, button_color="#191D24", button_hover_color="#20252D",
            dropdown_fg_color="#12151A", dropdown_hover_color="#1E2229",
            text_color=TEXT, dropdown_text_color=TEXT, font=ctk.CTkFont("Segoe UI", 13),
            command=self._on_build_select
        )
        self.build_select.pack(fill="x", padx=28)

        ram = ctk.CTkFrame(card, fg_color="transparent")
        ram.pack(fill="x", padx=28, pady=(18, 0))
        ram_head = ctk.CTkFrame(ram, fg_color="transparent")
        ram_head.pack(fill="x")
        ctk.CTkLabel(ram_head, text="оперативка", text_color=MUTED,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(side="left")
        self.ram_label = ctk.CTkLabel(ram_head, text="2 ГБ", text_color=TEXT,
                                      font=ctk.CTkFont("Segoe UI", 12, "bold"))
        self.ram_label.pack(side="right")

        total = total_ram_gb()
        max_ram = max(2, min(total - 1, 16))
        self._ram_total = total
        self._ram_max = max_ram
        self.ram = ctk.CTkSlider(ram, from_=1, to=max_ram, number_of_steps=max_ram - 1,
                                 height=16, progress_color=ACCENT, button_color=ACCENT,
                                 button_hover_color=ACCENT_HOVER)
        self.ram.pack(fill="x", pady=(6, 0))
        self.ram.configure(command=self._on_ram_change)

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=28, pady=(22, 0))
        self.play_button = ctk.CTkButton(
            actions, text="играть", height=52, corner_radius=12,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ACCENT_DARK,
            text_color_disabled="#8A674B", font=ctk.CTkFont("Segoe UI", 16, "bold"),
            image=play_icon(ACCENT_DARK), compound="left", command=self.start,
        )
        self.play_button.pack(side="left", fill="x", expand=True)
        self.mods_button = ctk.CTkButton(
            actions, text="моды", width=126, height=52, corner_radius=12,
            fg_color="#181C23", hover_color="#20252D", border_width=1, border_color=STROKE,
            text_color=TEXT, font=ctk.CTkFont("Segoe UI", 13),
            image=folder_icon(ACCENT), compound="left", command=self.open_mods,
        )
        self.mods_button.pack(side="left", padx=(12, 0))

        self.progress = ctk.CTkProgressBar(card, height=3, corner_radius=2,
                                           fg_color="#1B1F26", progress_color=ACCENT)
        self.progress.pack(fill="x", padx=28, pady=(24, 8))
        self.progress.set(0)

        self.status = ctk.CTkLabel(card, text="готов к запуску", anchor="w", justify="left",
                                   text_color=MUTED, font=ctk.CTkFont("Segoe UI", 11),
                                   wraplength=462)
        self.status.pack(fill="x", padx=28, pady=(0, 24))

    def _build_builds_card(self) -> None:
        card = self.builds_card

        ctk.CTkLabel(card, text="создать сборку", text_color=TEXT,
                     font=ctk.CTkFont("Segoe UI", 15, "bold")).pack(anchor="w", padx=28, pady=(24, 16))

        ctk.CTkLabel(card, text="название", text_color=MUTED,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", padx=28, pady=(0, 6))
        self.new_build_name = ctk.CTkEntry(card, width=464, height=40, corner_radius=10, border_width=1,
                                           fg_color=FIELD, border_color=STROKE, text_color=TEXT,
                                           font=ctk.CTkFont("Segoe UI", 13))
        self.new_build_name.pack(fill="x", padx=28)

        selects = ctk.CTkFrame(card, fg_color="transparent")
        selects.pack(fill="x", padx=28, pady=(18, 0))

        left = ctk.CTkFrame(selects, fg_color="transparent")
        left.pack(side="left")
        ctk.CTkLabel(left, text="версия", text_color=MUTED,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", pady=(0, 6))
        self.new_build_version = ctk.CTkOptionMenu(
            left, values=VERSIONS, width=210, height=40, corner_radius=10,
            fg_color=FIELD, button_color="#191D24", button_hover_color="#20252D",
            dropdown_fg_color="#12151A", dropdown_hover_color="#1E2229",
            text_color=TEXT, dropdown_text_color=TEXT, font=ctk.CTkFont("Segoe UI", 13),
        )
        self.new_build_version.pack()
        self.new_build_version.set(VERSIONS[0])

        right = ctk.CTkFrame(selects, fg_color="transparent")
        right.pack(side="left", padx=(18, 0))
        ctk.CTkLabel(right, text="движок", text_color=MUTED,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", pady=(0, 6))
        self.new_build_engine = ctk.CTkOptionMenu(
            right, values=ENGINES, width=236, height=40, corner_radius=10,
            fg_color=FIELD, button_color="#191D24", button_hover_color="#20252D",
            dropdown_fg_color="#12151A", dropdown_hover_color="#1E2229",
            text_color=TEXT, dropdown_text_color=TEXT, font=ctk.CTkFont("Segoe UI", 13),
        )
        self.new_build_engine.pack()
        self.new_build_engine.set("NeoForge")

        ctk.CTkButton(card, text="создать", height=46, corner_radius=12,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ACCENT_DARK,
                      font=ctk.CTkFont("Segoe UI", 14, "bold"),
                      command=self._create_build).pack(fill="x", padx=28, pady=(22, 0))

        ctk.CTkLabel(card, text="существующие сборки", text_color=TEXT,
                     font=ctk.CTkFont("Segoe UI", 13, "bold")).pack(anchor="w", padx=28, pady=(28, 12))

        self.builds_scroll = ctk.CTkScrollableFrame(card, width=464, height=160, fg_color="#0D0F12",
                                                     corner_radius=10, border_width=1, border_color=STROKE)
        self.builds_scroll.pack(fill="both", padx=28, pady=(0, 24))
        self._refresh_builds_list()

    def _refresh_builds_list(self) -> None:
        for w in self.builds_scroll.winfo_children():
            w.destroy()

        if not self.builds.builds:
            ctk.CTkLabel(self.builds_scroll, text="нет сборок", text_color=MUTED,
                         font=ctk.CTkFont("Segoe UI", 12)).pack(pady=20)
            return

        for build in self.builds.builds:
            row = ctk.CTkFrame(self.builds_scroll, fg_color="transparent")
            row.pack(fill="x", pady=4)
            
            info = ctk.CTkLabel(row, text=f"{build['name']} · {build['version']} · {build['engine']}",
                               text_color=TEXT, font=ctk.CTkFont("Segoe UI", 12), anchor="w")
            info.pack(side="left", fill="x", expand=True)

            ctk.CTkButton(row, text="удалить", width=70, height=28, corner_radius=8,
                         fg_color="#1A1416", hover_color="#251A1C", text_color="#E89B9B",
                         font=ctk.CTkFont("Segoe UI", 11),
                         command=lambda bid=build["id"]: self._delete_build(bid)).pack(side="right")

        self._update_build_select()

    def _create_build(self) -> None:
        name = self.new_build_name.get().strip()
        if not name or len(name) < 2:
            self.log("название сборки: минимум 2 символа")
            return
        if self.builds.get_by_name(name):
            self.log(f"сборка '{name}' уже существует")
            return

        version = self.new_build_version.get()
        engine = self.new_build_engine.get()
        self.builds.add(name, version, engine)
        self.log(f"создана сборка '{name}' ({version} · {engine})")
        self.new_build_name.delete(0, "end")
        self._refresh_builds_list()

    def _delete_build(self, build_id: str) -> None:
        self.builds.remove(build_id)
        self.log("сборка удалена")
        self._refresh_builds_list()

    def _update_build_select(self) -> None:
        names = self.builds.get_names() + ["<создать новую>"]
        self.build_select.configure(values=names)

    def _on_build_select(self, choice: str) -> None:
        if choice == "<создать новую>":
            self._switch_tab("builds")

    def _switch_tab(self, tab: str) -> None:
        self.play_card.place_forget()
        self.builds_card.place_forget()

        if tab == "play":
            self.play_card.place(x=36, y=88)
            self.tab_play.configure(fg_color=ACCENT, text_color=ACCENT_DARK)
            self.tab_builds.configure(fg_color="#12151A", text_color=TEXT)
        else:
            self.builds_card.place(x=36, y=88)
            self.tab_builds.configure(fg_color=ACCENT, text_color=ACCENT_DARK)
            self.tab_play.configure(fg_color="#12151A", text_color=TEXT)

    def _build_drawer(self) -> None:
        self.drawer = ctk.CTkFrame(self, width=self.DRAWER_W, height=self.H - 48,
                                   fg_color="#0E1014", corner_radius=16,
                                   border_width=1, border_color=STROKE)
        self.drawer.pack_propagate(False)

        head = ctk.CTkFrame(self.drawer, fg_color="transparent", height=32)
        head.pack(fill="x", padx=18, pady=(16, 10))
        ctk.CTkLabel(head, text="логи", text_color=TEXT,
                     font=ctk.CTkFont("Segoe UI", 14, "bold")).pack(side="left")
        ctk.CTkButton(head, text="✕", width=30, height=28, corner_radius=8,
                      fg_color="transparent", hover_color="#1B1F26", text_color=MUTED,
                      font=ctk.CTkFont("Segoe UI", 13),
                      command=lambda: self._slide_drawer(False)).pack(side="right")
        ctk.CTkButton(head, text="копировать", width=90, height=28, corner_radius=8,
                      fg_color="transparent", hover_color="#1B1F26", text_color=MUTED,
                      font=ctk.CTkFont("Segoe UI", 11),
                      command=self._copy_logs).pack(side="right", padx=(0, 4))
        ctk.CTkButton(head, text="сохранить", width=84, height=28, corner_radius=8,
                      fg_color="transparent", hover_color="#1B1F26", text_color=MUTED,
                      font=ctk.CTkFont("Segoe UI", 11),
                      command=self._save_logs).pack(side="right", padx=(0, 4))
        ctk.CTkButton(head, text="очистить", width=72, height=28, corner_radius=8,
                      fg_color="transparent", hover_color="#1B1F26", text_color=MUTED,
                      font=ctk.CTkFont("Segoe UI", 11),
                      command=self._clear_logs).pack(side="right", padx=(0, 4))

        self.logbox = ctk.CTkTextbox(self.drawer, fg_color="#090B0E", corner_radius=10,
                                     border_width=1, border_color="#191D23", text_color="#A7B0BE",
                                     font=ctk.CTkFont("Consolas", 11), wrap="word",
                                     scrollbar_button_color="#242A33",
                                     scrollbar_button_hover_color="#303742")
        self.logbox.pack(fill="both", expand=True, padx=16, pady=(0, 16))

    def _slide_drawer(self, show: bool) -> None:
        if show == self.drawer_open:
            return
        self.drawer_open = show
        start = self._drawer_x
        target = self.W - self.DRAWER_W - 24 if show else self.W + 20
        if show:
            self.drawer.place(x=start, y=24)
        steps = 12

        def step(i: int) -> None:
            p = i / steps
            p = 1 - (1 - p) ** 3
            self._drawer_x = int(start + (target - start) * p)
            self.drawer.place(x=self._drawer_x, y=24)
            if i < steps:
                self.after(11, lambda: step(i + 1))
            elif not show:
                self.drawer.place_forget()

        step(1)

    def _clear_logs(self) -> None:
        self._log_buffer.clear()
        self.logbox.delete("1.0", "end")

    def _copy_logs(self) -> None:
        try:
            text = "\n".join(self._log_buffer)
            self.clipboard_clear()
            self.clipboard_append(text)
            self.log("логи скопированы в буфер обмена")
        except Exception as exc:
            self.log(f"не удалось скопировать логи: {exc}")

    def _save_logs(self) -> None:
        try:
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.write("\n".join(self._log_buffer))
            self.log(f"логи сохранены в {LOG_FILE.name}")
        except Exception as exc:
            self.log(f"не удалось сохранить логи: {exc}")

    def _pump(self) -> None:
        try:
            while True:
                handler = self.events.get_nowait()
                try:
                    handler()
                except Exception:
                    pass
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def ui(self, fn) -> None:
        self.events.put(fn)

    def log(self, text: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {text}"
        self._log_buffer.append(line)
        def show() -> None:
            self.logbox.insert("end", line + "\n")
            if int(self.logbox.index("end-1c").split(".")[0]) > 2000:
                self.logbox.delete("1.0", "200.0")
                self._log_buffer = self._log_buffer[-2000:]
            self.logbox.see("end")
        self.ui(show)

    def set_status(self, text: str) -> None:
        self.ui(lambda: self.status.configure(text=text))

    def callback(self) -> dict:
        state = {"max": 1}

        def on_status(text: str) -> None:
            self.log(text)
            self.set_status(text)

        def on_progress(current: int) -> None:
            maximum = state["max"] or 1
            self.ui(lambda: self.progress.set(min(current / maximum, 1.0)))

        def on_max(maximum: int) -> None:
            state["max"] = maximum or 1
            self.ui(lambda: self.progress.set(0))

        return {"setStatus": on_status, "setProgress": on_progress, "setMax": on_max}

    def _load_config(self) -> None:
        try:
            if CONFIG_FILE.exists():
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                self.nick.insert(0, cfg.get("nick", DEFAULT_NICK))
                
                last_build = cfg.get("last_build")
                if last_build and self.builds.get_by_name(last_build):
                    self.build_select.set(last_build)
                
                ram_val = cfg.get("ram")
                if ram_val is None:
                    ram_val = recommended_ram_gb(self._ram_total)
                ram_val = max(1, min(int(ram_val), self._ram_max))
                self.ram.set(ram_val)
                self._on_ram_change(ram_val)
            else:
                self.nick.insert(0, DEFAULT_NICK)
                rec = recommended_ram_gb(self._ram_total)
                self.ram.set(rec)
                self._on_ram_change(rec)
        except Exception:
            self.nick.insert(0, DEFAULT_NICK)
            rec = recommended_ram_gb(self._ram_total)
            self.ram.set(rec)
            self._on_ram_change(rec)

        self._update_build_select()

    def _save_config(self) -> None:
        try:
            cfg = {
                "nick": self.nick.get().strip(),
                "last_build": self.build_select.get() if self.build_select.get() != "<создать новую>" else None,
                "ram": int(self.ram.get()),
            }
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _on_ram_change(self, value) -> None:
        gb = int(round(float(value)))
        self.ram_label.configure(text=f"{gb} ГБ")

    def _on_close(self) -> None:
        self._save_config()
        self.destroy()

    def _instance_dir(self, build_name: str) -> Path:
        safe_name = re.sub(r'[^\w\-]', '_', build_name)
        return MC_DIR / "builds" / safe_name

    def open_mods(self) -> None:
        build_name = self.build_select.get()
        if build_name == "<создать новую>":
            self.log("выберите сборку")
            return
        folder = self._instance_dir(build_name) / "mods"
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def start(self) -> None:
        if self.running:
            return
        
        nick = self.nick.get().strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", nick):
            self.set_status("ник: 3–16 символов, латиница, цифры и _")
            return

        build_name = self.build_select.get()
        if build_name == "<создать новую>":
            self.set_status("выберите сборку или создайте новую")
            return

        build = self.builds.get_by_name(build_name)
        if not build:
            self.set_status("сборка не найдена")
            return

        version = build["version"]
        engine_name = build["engine"]
        engine_id = ENGINE_IDS[engine_name]

        self.running = True
        self.play_button.configure(state="disabled", text="запуск…")
        self.progress.set(0)
        if not self.drawer_open:
            self._slide_drawer(True)
        threading.Thread(target=self._work, args=(nick, version, engine_name, engine_id, build_name), daemon=True).start()

    def _ensure_java(self, version: str, callback: dict) -> str:
        info = mll.runtime.get_version_runtime_information(version, MC_DIR)
        if info:
            self.log(f"нужна java {info['javaMajorVersion']}")
            java = mll.runtime.get_executable_path(info["name"], MC_DIR)
            if not java:
                self.set_status("скачивание java…")
                try:
                    mll.runtime.install_jvm_runtime(info["name"], MC_DIR, callback=callback)
                    java = mll.runtime.get_executable_path(info["name"], MC_DIR)
                except Exception as exc:
                    self.log(f"не удалось скачать java: {exc}")
            if java:
                return java
        java = mll.utils.get_java_executable()
        self.log(f"использую системную java: {java}")
        return java

    def _work(self, nick: str, version: str, engine_name: str, engine_id: str, build_name: str) -> None:
        instance = self._instance_dir(build_name)
        mods = instance / "mods"
        mods.mkdir(parents=True, exist_ok=True)
        try:
            self.log(f"=== {build_name} · {version} · {engine_name} · {nick} ===")
            callback = self.callback()

            self.set_status("проверка файлов игры…")
            mll.install.install_minecraft_version(version, MC_DIR, callback=callback)

            java = self._ensure_java(version, callback)

            if engine_id == "vanilla":
                installed = version
                self.log(f"запуск ванилы {version}")
            else:
                self.set_status(f"установка {engine_name}…")
                loader = mll.mod_loader.get_mod_loader(engine_id)
                installed = loader.install(version, MC_DIR, callback=callback, java=java)
                self.log(f"установлено: {installed}")

            ram_gb = int(round(self.ram.get()))
            options = {
                "username": nick,
                "uuid": offline_uuid(nick),
                "token": "",
                "executablePath": java,
                "gameDirectory": str(instance),
                "jvmArguments": ["-Xms1G", f"-Xmx{ram_gb}G"],
                "launcherName": APP_NAME,
                "launcherVersion": APP_VERSION,
            }
            command = mll.command.get_minecraft_command(installed, MC_DIR, options)

            self.log("запуск minecraft…")
            self.set_status("игра запущена")
            self.ui(lambda: self.progress.set(1.0))

            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            proc = subprocess.Popen(
                command, cwd=str(instance), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", creationflags=flags,
            )
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    self.log(line)
            code = proc.wait()
            self.log(f"игра закрыта (код {code})")
            self.set_status("готов к запуску" if code == 0 else f"игра завершилась с кодом {code}")
        except Exception as exc:
            self.log(f"ошибка: {exc}")
            self.set_status("ошибка — подробности в логах")
        finally:
            self.ui(lambda: self.progress.set(0))
            self.running = False
            self.ui(lambda: self.play_button.configure(state="normal", text="играть"))


def self_test() -> None:
    assert offline_uuid("misaxqz") == "f2c60167-7d34-3566-ae02-a413cb9561d9"
    base = mll.mod_loader.get_mod_loader("neoforge")._base
    assert base._normalize_minecraft_version("26.3") == "26.3"
    assert base._normalize_minecraft_version("21.1") == "1.21.1"
    print("self-test ok")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
        raise SystemExit(0)
    ctk.set_appearance_mode("dark")
    MC_DIR.mkdir(parents=True, exist_ok=True)
    try:
        Launcher().mainloop()
    except KeyboardInterrupt:
        pass
