"""Tk widgets live on the UI thread. Scans and batches publish immutable events."""
import ctypes
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import ImageTk
from tkinterdnd2 import DND_FILES, TkinterDnD

from batch import display, error_text, run, scan
from brand import mark
from compressor import EDGES, Settings, size_text
from presets import BUILT_INS, delete_preset, load_presets, save_preset

BG, CARD, FIELD = "#121417", "#1C1F26", "#272C36"
INK, MUTED, BLUE, GREEN = "#F3F6FB", "#A3AEC1", "#3B82F6", "#10B981"
ERROR, BORDER = "#FF948D", "#333945"
FORMATS = ["Keep Original", "Convert All to WebP", "Convert All to AVIF", "Convert All to JPG"]
FORMAT_KEYS = ("keep", "webp", "avif", "jpg")
WINDOWS = sys.platform == "win32"


def open_directory(path):
    name = display(path)
    if sys.platform == "win32":
        os.startfile(name)
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", name], check=True)


def ui_font(size, bold=False):
    if WINDOWS:
        return ("Segoe UI Semibold" if bold else "Segoe UI", size)
    family = "Helvetica Neue" if sys.platform == "darwin" else "DejaVu Sans"
    return family, -px(size * 1.3), "bold" if bold else "normal"


class Button(tk.Canvas):
    def __init__(self, parent, text, command, width, height=36, primary=False, icon="", **kwargs):
        self.command, self.text, self.icon = command, text, icon
        self.primary, self.enabled, self.hot = primary, True, False
        super().__init__(parent, width=px(width), height=px(height), bg=parent["bg"],
                         highlightthickness=0, bd=0, takefocus=1, cursor="hand2", **kwargs)
        for event in ("<Configure>", "<FocusIn>", "<FocusOut>"):
            self.bind(event, self.draw)
        self.bind("<Enter>", lambda _: self.hover(True))
        self.bind("<Leave>", lambda _: self.hover(False))
        self.bind("<ButtonRelease-1>", lambda _: self.invoke() if self.hot else None)
        self.bind("<Return>", lambda _: self.invoke())
        self.bind("<space>", lambda _: self.invoke())

    def invoke(self):
        if self.enabled:
            self.command()

    def hover(self, active):
        self.hot = active
        self.draw()

    def update_button(self, enabled=True, text=None, icon=None):
        self.enabled = enabled
        if text is not None:
            self.text = text
        if icon is not None:
            self.icon = icon
        self.configure(cursor="hand2" if enabled else "arrow", takefocus=int(enabled))
        self.draw()

    def draw(self, _=None):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        color = BLUE if self.primary else FIELD
        if self.text == "Stop":
            color = "#BE4148"
        if not self.enabled:
            color = "#223654" if self.primary else FIELD
        elif self.hot:
            color = "#D25056" if self.text == "Stop" else "#2874ED" if self.primary else "#343D4D"
        outline = "#94C2FF" if self.focus_get() == self else color
        r = px(9)
        self.create_polygon(1, r, 1, 1, r, 1, w-r, 1, w-1, 1, w-1, r, w-1, h-r,
                            w-1, h-1, w-r, h-1, r, h-1, 1, h-1, 1, h-r, smooth=True,
                            fill=color, outline=outline)
        fg = "#FFFFFF" if self.enabled else "#8C9DB4"
        text = self.create_text(w/2 + (px(12) if WINDOWS and self.icon else 0), h/2, text=self.text,
                                fill=fg, font=ui_font(11 if self.primary else 10, True))
        if WINDOWS and self.icon:
            self.create_text(self.bbox(text)[0]-px(14), h/2, text=self.icon, fill=fg,
                             font=("Segoe MDL2 Assets", 12))


def label(parent, text, size=10, color=INK, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w", bd=0,
                    padx=0, pady=0, font=ui_font(size, bold),
                    **kwargs)


def block(parent, bg=CARD, pad=0):
    return tk.Frame(parent, bg=bg, padx=px(pad), pady=px(pad))


def style_widgets(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=CARD, foreground=INK, font=ui_font(10), focuscolor=BLUE)
    style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, arrowcolor=MUTED,
                    bordercolor=BORDER, darkcolor=FIELD, lightcolor=FIELD, padding=px(6))
    style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", INK)],
              background=[("active", BORDER)], bordercolor=[("focus", BLUE)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", BLUE)
    root.option_add("*TCombobox*Listbox.font", ui_font(10))
    style.configure("TCheckbutton", indicatorbackground=FIELD, indicatorforeground=INK)
    style.map("TCheckbutton", background=[("active", CARD)], indicatorbackground=[("selected", BLUE)])
    style.configure("Horizontal.TProgressbar", background=BLUE, troughcolor=BORDER,
                    darkcolor=BLUE, lightcolor=BLUE, borderwidth=0, thickness=px(6))
    style.configure("Vertical.TScrollbar", background=BORDER, troughcolor=CARD,
                    borderwidth=0, arrowcolor=MUTED, arrowsize=px(12))


class App:
    def __init__(self, root, inputs, settings):
        self.root, self.compact, self.settings = root, bool(inputs), settings
        self.messages = queue.Queue()
        self.stop = threading.Event()
        self.inputs, self.selection, self.folders = [], None, []
        self.pending_documents = []
        self.finder_batch = False
        self.state, self.code, self.closing = "idle", 0, False
        self.controls, self.pickers, self.active = [], [], []
        self.count, self.total = 0, 0
        root.withdraw()
        root.configure(bg=BG)
        root.title("ImageShrink" if not self.compact else "ImageShrink • Quick compression")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.logo = ImageTk.PhotoImage(mark(px(36)))
        if sys.platform != "darwin":  # Finder and the Dock use the bundle's .icns.
            root.iconphoto(True, self.logo)
        style_widgets(root)
        self.body = block(root, BG)
        self.body.pack(fill="both", expand=True, padx=px(24), pady=px(18))
        header = block(self.body, BG)
        header.pack(fill="x", pady=(0, px(16)))
        tk.Label(header, image=self.logo, bg=BG, bd=0).pack(side="left", padx=(0, px(11)))
        label(header, "ImageShrink", 17, bold=True).pack(side="left")
        label(header, "Local processing", 9, MUTED).pack(side="right")
        if WINDOWS:
            tk.Label(header, text="\uE72E", bg=BG, fg=GREEN, font=("Segoe MDL2 Assets", 10)).pack(side="right")
        else:
            label(header, "● ", 10, GREEN).pack(side="right")
        if not self.compact:
            self.source_panel()
            self.options_panel()
        self.action = Button(self.body, "Stop" if self.compact else "Compress Images",
                             self.action_clicked, 140, 44, True, "\uE71A" if self.compact else "\uE73F")
        if self.compact:
            self.action.pack(side="bottom", fill="x", pady=(px(12), 0))
        else:
            self.action.pack(fill="x", pady=px(14))
            self.action.update_button(False)
        self.results_panel()
        if not self.compact and self.preset_error:
            self.write(self.preset_error, "error")
        self.center()
        root.deiconify()
        self.timer = root.after(40, self.poll)
        if inputs:
            self.select(inputs)

    def center(self):
        root = self.root
        root.update_idletasks()
        w, h = (px(580), px(345)) if self.compact else (px(760), px(670))
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        h = min(h, sh-px(84))
        w = min(w, sw)
        root.minsize(min(w, px(550 if self.compact else 700)), min(h, px(310 if self.compact else 605)))
        root.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2-px(20))}")

    def source_panel(self):
        panel = block(self.body, "#182231", 16)
        panel.configure(highlightbackground="#33537D", highlightthickness=1)
        panel.pack(fill="x", pady=(0, px(14)))
        self.source = label(panel, "Drop images or a folder here", 13, bold=True)
        self.source.pack()
        self.description = label(panel, "JPG, PNG, WebP and AVIF", 10, "#B1C4DD")
        self.description.pack(pady=(px(3), px(12)))
        buttons = block(panel, panel["bg"])
        buttons.pack()
        for text, fn, width, icon in [("Select Folder", self.folder, 155, "\uE838"),
                                      ("Select Specific Files", self.files, 197, "\uE8B9")]:
            button = Button(buttons, text, fn, width, icon=icon)
            button.pack(side="left", padx=px(5))
            self.pickers.append(button)
        for widget in (panel, self.source, self.description, buttons, *self.pickers):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", lambda e: self.drop(panel, e))
            widget.dnd_bind("<<DropEnter>>", lambda _: panel.configure(highlightbackground=BLUE) or "copy")
            widget.dnd_bind("<<DropLeave>>", lambda _: panel.configure(highlightbackground="#33537D"))

    def drop(self, panel, event):
        panel.configure(highlightbackground="#33537D")
        return self.select(self.root.tk.splitlist(event.data))

    def combo(self, parent, choices, col, title, index=0):
        cell = block(parent)
        cell.grid(row=0, column=col, sticky="ew", padx=(0 if not col else px(8), px(8) if not col else 0))
        parent.columnconfigure(col, weight=1, uniform="options")
        label(cell, title, 9, MUTED, True).pack(anchor="w", pady=(0, px(5)))
        box = ttk.Combobox(cell, values=choices, state="readonly", width=10, font=ui_font(10))
        box.current(index)
        box.pack(fill="x")
        self.controls.append(box)
        return box

    def options_panel(self):
        panel = block(self.body, CARD, 14)
        panel.pack(fill="x")
        row = block(panel)
        row.pack(fill="x")
        self.preset_error = ""
        try:
            self.saved_presets = load_presets()
        except ValueError as exc:
            self.saved_presets = {}
            self.preset_error = str(exc)
        self.preset = self.combo(row, (*BUILT_INS, *sorted(self.saved_presets, key=str.casefold)),
                                 0, "Compression preset")
        self.fmt = self.combo(row, FORMATS, 1, "Output format")
        self.preset.bind("<<ComboboxSelected>>", self.preset_changed)
        actions = block(panel)
        actions.pack(fill="x", pady=(px(7), 0))
        self.expand = tk.Button(actions, text="▸   Advanced Options", command=self.toggle, bg=CARD,
                                fg="#8EBBFF", bd=0, activebackground=CARD, activeforeground=INK,
                                font=ui_font(10, True), cursor="hand2", padx=0, pady=0)
        self.expand.pack(side="left")
        self.delete_button = Button(actions, "Delete Preset", self.remove_saved_preset, 116, height=28)
        self.delete_button.pack(side="right")
        self.delete_button.update_button(False)
        self.save_button = Button(actions, "Save Preset...", self.save_current_preset, 116, height=28)
        self.save_button.pack(side="right", padx=(0, px(6)))
        self.advanced = block(panel)
        row = block(self.advanced)
        row.pack(fill="x", pady=(px(8), px(5)))
        self.edge = tk.StringVar(value="2560")
        label(row, "Max edge (px)", 9, MUTED).pack(side="left")
        box = tk.Entry(row, textvariable=self.edge, width=7, bg=FIELD, fg=INK, insertbackground=INK,
                       font=ui_font(11), bd=0, justify="center")
        box.pack(side="left", ipady=px(3), padx=px(8))
        label(row, "Quality", 9, MUTED).pack(side="left", padx=px(5))
        self.q = tk.IntVar(value=82)
        self.manual_q = False
        self.q.trace_add("write", self.quality_changed)
        slider = tk.Scale(row, from_=50, to=95, variable=self.q, showvalue=False,
                          orient="horizontal", bg=CARD, troughcolor=FIELD, fg=INK, bd=0,
                          highlightthickness=0, activebackground=BLUE, sliderlength=px(14),
                          width=px(14), length=px(112))
        slider.pack(side="left", fill="x", expand=True)
        self.q_label = label(row, "82", 10, bold=True, width=3)
        self.q_label.pack(side="left", padx=px(5))
        label(row, "Target", 9, MUTED).pack(side="left", padx=px(6))
        self.target = tk.StringVar()
        target_box = tk.Entry(row, textvariable=self.target, width=8, bg=FIELD, fg=INK,
                              insertbackground=INK, font=ui_font(11), bd=0, justify="center")
        target_box.pack(side="left", ipady=px(3))
        self.target_unit = ttk.Combobox(row, values=("KB", "MB"), state="readonly", width=4)
        self.target_unit.current(0)
        self.target_unit.pack(side="left", padx=(px(4), 0))
        row = block(self.advanced)
        row.pack(fill="x", pady=(px(4), 0))
        self.lossless, self.recursive = tk.BooleanVar(), tk.BooleanVar()
        self.loss = ttk.Checkbutton(row, text="Lossless PNG", variable=self.lossless)
        recurse = ttk.Checkbutton(row, text="Include subfolders", variable=self.recursive,
                                  command=self.rescan)
        self.loss.pack(side="left")
        recurse.pack(side="left", padx=px(16))
        self.collision = ttk.Combobox(row, values=["Overwrite", "Auto-rename"], width=13, state="readonly")
        self.collision.current(0)
        self.collision.pack(side="right")
        label(row, "Existing files", 9, MUTED).pack(side="right", padx=px(8))
        self.controls.extend([box, slider, self.loss, recurse, target_box, self.target_unit, self.collision])

    def results_panel(self):
        panel = block(self.body, CARD, 13)
        panel.pack(fill="both", expand=True)
        row = block(panel)
        row.pack(fill="x")
        self.status = label(row, "Ready", 10, bold=True)
        self.status.pack(side="left", fill="x", expand=True)
        self.percent = label(row, "0%", 10, MUTED, True)
        self.percent.pack(side="right")
        self.progress = ttk.Progressbar(panel, maximum=100)
        self.progress.pack(fill="x", pady=px(9))
        self.footer = block(panel)
        self.banner = label(self.footer, "", 10, GREEN, True, justify="left")
        self.open_btn = Button(self.footer, "Open Output Folder", self.open_folder, 182, icon="\uE8A7")
        self.open_btn.pack(side="right")
        self.banner.pack(side="left", fill="x", expand=True)
        area = block(panel)
        area.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(area, orient="vertical")
        def scroll_range(start, end):
            if float(start) == 0 and float(end) == 1:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side="right", fill="y", before=self.log)
            scroll.set(start, end)

        self.log = tk.Text(area, height=2, bg=CARD, fg=MUTED, selectbackground=BLUE, padx=0,
                           font=ui_font(10), wrap="word", bd=0, spacing3=px(4),
                           highlightthickness=0, yscrollcommand=scroll_range, state="disabled")
        scroll.configure(command=self.log.yview)
        scroll.pack(side="right", fill="y")
        self.log.pack(side="left", expand=True, fill="both")
        for tag, color in (("error", ERROR), ("saved", "#50D7AD"), ("normal", MUTED)):
            self.log.tag_configure(tag, foreground=color)
        self.write("Choose images to see file sizes and savings here.")

    def toggle(self):
        if self.advanced.winfo_manager():
            self.advanced.pack_forget()
            self.expand.configure(text="▸   Advanced Options")
        else:
            self.advanced.pack(fill="x")
            self.expand.configure(text="▾   Advanced Options")

    def quality_changed(self, *_):
        self.manual_q = True
        self.q_label.configure(text=str(self.q.get()))

    def preset_changed(self, _=None):
        index = self.preset.current()
        saved = self.saved_presets.get(self.preset.get())
        if saved is not None:
            previous_recursive = self.recursive.get()
            self.edge.set(str(saved.edge))
            self.q.set(saved.quality or 82)
            self.manual_q = saved.quality is not None
            self.fmt.current(FORMAT_KEYS.index(saved.format))
            self.set_target(saved)
            self.lossless.set(saved.lossless_png)
            self.recursive.set(saved.recursive)
        elif index != 3:
            self.edge.set(str(list(EDGES.values())[index]))
            self.q.set(82)
            self.manual_q = False
            self.set_target(Settings(preset=list(EDGES)[index]))
            self.lossless.set(index == 2)
        elif not self.advanced.winfo_manager():
            self.toggle()
        self.loss.configure(state="disabled" if index == 2 or (saved and saved.preset == "original")
                            else "normal")
        self.delete_button.update_button(saved is not None)
        if saved is not None and previous_recursive != saved.recursive:
            self.rescan()

    def set_target(self, settings):
        if settings.target_kb is not None:
            self.target_unit.current(0)
            self.target.set(str(settings.target_kb))
        elif settings.target_mb is not None or settings.preset == "ultra":
            self.target_unit.current(1)
            self.target.set(str(settings.target_mb if settings.target_mb is not None else 1.0))
        else:
            self.target_unit.current(0)
            self.target.set("")

    def refresh_presets(self, presets, selection):
        self.saved_presets = presets
        self.preset.configure(values=(*BUILT_INS, *sorted(presets, key=str.casefold)))
        self.preset.set(selection)
        self.preset_changed()

    def save_current_preset(self):
        try:
            settings = self.read_settings()
            selected = self.preset.get()
            name = simpledialog.askstring("Save Preset", "Preset name", parent=self.root,
                                          initialvalue=selected if selected in self.saved_presets else "")
            if name is None:
                return
            name = name.strip()
            if name in self.saved_presets and not messagebox.askyesno(
                    "Replace Preset", f'Replace "{name}"?', parent=self.root):
                return
            self.refresh_presets(save_preset(name, settings), name)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cannot save preset", str(exc), parent=self.root)

    def remove_saved_preset(self):
        name = self.preset.get()
        if not messagebox.askyesno("Delete Preset", f'Delete "{name}"?', parent=self.root):
            return
        try:
            self.refresh_presets(delete_preset(name), BUILT_INS[0])
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cannot delete preset", str(exc), parent=self.root)

    def read_settings(self):
        if self.compact:
            return self.settings
        if not self.edge.get().strip().isdecimal():
            raise ValueError("Enter a positive max edge in pixels, or 0 to keep the original size.")
        saved = self.saved_presets.get(self.preset.get())
        base = saved.preset if saved is not None else list(EDGES)[self.preset.current()]
        amount = self.target.get().strip()
        try:
            target = ({"target_kb": int(amount or "0")} if self.target_unit.get() == "KB"
                      else {"target_mb": float(amount or "0")})
        except ValueError as exc:
            raise ValueError("Enter a whole number for KB or a decimal number for MB.") from exc
        return Settings(preset=base, format=FORMAT_KEYS[self.fmt.current()],
                        max_size=int(self.edge.get()), quality=self.q.get() if self.manual_q else None,
                        lossless_png=self.lossless.get(), recursive=self.recursive.get(),
                        rename=bool(self.collision.current()), **target)

    def folder(self):
        path = filedialog.askdirectory(title="Select a source folder", mustexist=True)
        if path:
            self.select([path])

    def files(self):
        paths = filedialog.askopenfilenames(title="Select images", filetypes=[
            ("Images", "*.jpg *.jpeg *.webp *.png *.avif"), ("All files", "*.*")])
        if paths:
            self.select(paths)

    def set_state(self, state):
        self.state = state
        idle = state == "idle"
        for widget in self.controls:
            normal = "readonly" if isinstance(widget, ttk.Combobox) else "normal"
            widget.configure(state=normal if idle else "disabled")
        if not self.compact:
            saved = self.saved_presets.get(self.preset.get())
            if idle and (self.preset.current() == 2 or (saved and saved.preset == "original")):
                self.loss.configure(state="disabled")
            self.save_button.update_button(idle)
            self.delete_button.update_button(idle and saved is not None)
        for button in self.pickers:
            button.update_button(idle)
        if not idle:
            self.action.update_button(True, "Stop", "\uE71A")
        elif self.compact:
            self.action.update_button(True, "Close", "")
        else:
            self.action.update_button(bool(self.selection and self.selection.items),
                                      "Compress Images", "\uE73F")

    def write(self, text, tag="normal", clear=False):
        self.log.configure(state="normal")
        if clear:
            self.log.delete("1.0", "end")
        if text:
            self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def rescan(self):
        if self.inputs:
            self.select(self.inputs)

    def select(self, paths, *, finder=False):
        if not paths or self.state != "idle":
            return "refuse_drop"
        self.inputs = paths
        self.finder_batch = finder
        self.selection = None
        self.stop.clear()
        self.footer.pack_forget()
        self.progress["value"] = 0
        self.percent.configure(text="0%")
        self.status.configure(text="Scanning…")
        self.write("", clear=True)
        self.set_state("scan")
        if finder:
            settings = Settings()
        else:
            settings = self.settings if self.compact else Settings(recursive=self.recursive.get())
        self.background("scanned", scan, paths, settings, self.stop)
        return "copy"

    def background(self, kind, fn, *args):
        def worker():
            try:
                self.messages.put((kind, fn(*args)))
            except Exception as exc:
                self.messages.put(("failure", error_text(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def action_clicked(self):
        if self.state != "idle":
            self.pending_documents.clear()
            self.stop.set()
            self.action.update_button(False, "Stopping…", "")
            self.status.configure(text="Finishing active images…")
        elif self.compact:
            self.close()
        else:
            self.begin()

    def begin(self):
        try:
            settings = Settings() if self.finder_batch else self.read_settings()
            self.finder_batch = False
        except ValueError as exc:
            messagebox.showerror("Check advanced options", str(exc), parent=self.root)
            return
        self.stop.clear()
        self.active.clear()
        self.count, self.total = 0, len(self.selection.items)
        self.footer.pack_forget()
        self.write("", clear=True)
        for error in self.selection.errors:
            self.write(error, "error")
        self.set_state("running")
        self.show_progress()
        self.background("finished", run, self.selection, settings, self.stop,
                        lambda k, v: self.messages.put((k, v)))

    def show_progress(self):
        pct = 100 * self.count / max(1, self.total)
        self.progress["value"] = pct
        self.percent.configure(text=f"{int(pct)}%")
        if not self.stop.is_set():
            filename = self.active[0].source.name if self.active else ""
            self.status.configure(text=f"Processing {min(self.count+1,self.total)} / {self.total}   {short(filename, 46)}")

    def handle(self, kind, value):
        if kind == "scanned":
            if self.stop.is_set():
                self.fail("Scan stopped.")
                return
            self.selection = value
            self.total = len(value.items)
            if not self.compact:
                self.source.configure(text=short(Path(self.inputs[0]).name or str(self.inputs[0]), 52)
                                      if len(self.inputs) == 1 else f"{len(self.inputs)} selected items")
                self.description.configure(text=value.summary())
            if (self.compact or self.finder_batch) and self.total:
                self.begin()
                return
            self.code = int(bool(value.errors))
            self.status.configure(text="Ready to compress" if self.total else value.summary())
            self.write("Outputs will be saved in compressed_output. Originals stay in place."
                       if self.total else "Choose a folder or files containing JPG, PNG, WebP or AVIF images.")
            for error in value.errors:
                self.write(error, "error")
            self.set_state("idle")
        elif kind == "start":
            self.active.append(value)
            self.show_progress()
        elif kind == "result":
            self.active.remove(value.item)
            self.count += 1
            self.show_progress()
            self.write(value.line(), "error" if value.error else "saved" if value.saved > 0 else "normal")
        elif kind == "finished":
            self.code = value.status
            self.folders = list(value.folders)
            self.status.configure(text=value.summary().splitlines()[0])
            self.banner.configure(text=f"{size_text(value.before)} → {size_text(value.after)}\n{value.savings}",
                                  fg=GREEN if value.before >= value.after else MUTED)
            if self.folders:
                self.footer.pack(side="bottom", fill="x", pady=(px(7), 0), before=self.log.master)
            if value.errors:
                self.write("Errors\n" + "\n".join(value.errors), "error")
            self.set_state("idle")
        elif kind == "failure":
            self.fail(value)

    def fail(self, text):
        self.code = 1
        self.status.configure(text="Stopped")
        self.write(text, "error")
        self.set_state("idle")

    def poll(self):
        for _ in range(50):
            try:
                event = self.messages.get_nowait()
            except queue.Empty:
                break
            self.handle(*event)
        if self.closing and self.state == "idle":
            self.root.destroy()
        else:
            if self.state == "idle" and self.pending_documents:
                paths, self.pending_documents = self.pending_documents, []
                self.root.deiconify()
                self.select(paths, finder=True)
            self.timer = self.root.after(40, self.poll)

    def open_folder(self):
        def show(path):
            try:
                open_directory(path)
            except (OSError, subprocess.CalledProcessError) as exc:
                messagebox.showerror("Cannot open folder", str(exc))
        if len(self.folders) == 1:
            show(self.folders[0])
        else:
            menu = tk.Menu(self.root, tearoff=0, bg=FIELD, fg=INK)
            for folder in self.folders:
                menu.add_command(label=display(folder), command=lambda f=folder: show(f))
            menu.tk_popup(self.open_btn.winfo_rootx(), self.open_btn.winfo_rooty())

    def close(self):
        if self.state != "idle":
            self.closing = True
            self.action_clicked()
        else:
            self.root.after_cancel(self.timer)
            self.root.destroy()


def short(name, n):
    return name if len(name) <= n else name[:n-14] + "…" + name[-13:]


def px(n):
    return round(n * SCALE)


SCALE = 1.0


def create_window():
    global SCALE
    if WINDOWS:
        ctypes.windll.user32.SetProcessDPIAware()
    root = TkinterDnD.Tk()
    SCALE = 1.0 if sys.platform == "darwin" else root.winfo_fpixels("1i") / 96
    return root


def launch(inputs, settings):
    root = create_window()
    documents = []
    if sys.platform == "darwin":
        # Install the Apple Event handler before pumping Tk. It receives each
        # Finder path as a separate argument, even for a running app.
        root.withdraw()
        root.createcommand("::tk::mac::OpenDocument", lambda *paths: documents.extend(paths))
        if not inputs:
            ready = tk.BooleanVar(root)
            root.after(150, ready.set, True)
            root.wait_variable(ready)
            inputs, documents = documents, []
    app = App(root, inputs, settings)
    if sys.platform == "darwin":
        app.pending_documents = documents
        root.createcommand("::tk::mac::Quit", app.close)
    root.mainloop()
    return app.code if app.compact else 0

