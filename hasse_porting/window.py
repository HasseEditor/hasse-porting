"""A small window, for people who do not use an MCP client."""
import locale
import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, ttk

from . import __version__, engine, library, unreal

BG, CARD, SOFT, TEXT = "#17181C", "#222328", "#A6AAC1", "#FFFFFF"
SITE = "https://github.com/HasseEditor/hasse-porting"
PT = {
    "Search": "Buscar", "All": "Tudo", "Export": "Exportar", "Install the extractor (65 MB)": "Instalar o extrator (65 MB)",
    "No supported game was found in your Steam.": "Não achei nenhum jogo compatível na sua Steam.",
    "The extractor is a free program made by other people. It is downloaded from its official page, once.":
        "O extrator é um programa livre, feito por outras pessoas. Ele é baixado da página oficial, uma vez só.",
    "Downloading: %d%%": "Baixando: %d%%", "Reading the game…": "Lendo o jogo…", "Exporting…": "Exportando…",
    "%d models": "%d modelos", "Saved in %s": "Salvo em %s", "Choose a model in the list.": "Escolha um modelo na lista.",
    "Where to save": "Onde salvar", "Use only in fan work, without commercial purpose.": "Use só em trabalho de fã, sem fim comercial.",
    "Saved, but %d textures were not found in the game.": "Salvo, mas %d texturas não estavam no jogo.",
}


def _portuguese():
    if sys.platform == "win32":
        import ctypes
        return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x16
    return (locale.getlocale()[0] or "").lower().startswith("pt")


class Window(tk.Tk):
    def __init__(self):
        super().__init__()
        pt = _portuguese()
        self.t = lambda s: PT.get(s, s) if pt else s
        self.title("Hasse Porting " + __version__)
        self.configure(bg=BG)
        self.geometry("860x600")
        self.minsize(640, 440)
        self.jobs, self.rows, self.ask, self.busy = queue.Queue(), [], 0, False
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD, bordercolor=CARD, lightcolor=CARD, darkcolor=CARD,
                        font=("Segoe UI", 10))
        style.configure("TButton", background=TEXT, foreground="#000000", padding=(16, 8), borderwidth=0)
        style.map("TButton", background=[("disabled", CARD), ("active", SOFT)], foreground=[("disabled", SOFT)])
        style.configure("TCombobox", arrowcolor=TEXT, padding=6)
        style.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", TEXT)])
        style.configure("Treeview", background=CARD, rowheight=26, borderwidth=0)
        style.map("Treeview", background=[("selected", SOFT)], foreground=[("selected", "#000000")])
        style.configure("Vertical.TScrollbar", background="#3A3C44", troughcolor=CARD, arrowcolor=SOFT, borderwidth=0)
        style.map("Vertical.TScrollbar", background=[("disabled", CARD), ("active", SOFT)])
        style.configure("Soft.TLabel", foreground=SOFT)
        self.option_add("*TCombobox*Listbox.background", CARD)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)

        top = ttk.Frame(self, padding=(16, 16, 16, 8))
        top.pack(fill="x")
        self.game = ttk.Combobox(top, state="readonly", width=24)
        self.shelf = ttk.Combobox(top, state="readonly", width=18)
        self.find = tk.StringVar()
        entry = tk.Entry(top, textvariable=self.find, bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat", font=("Segoe UI", 11))
        self.game.pack(side="left")
        self.shelf.pack(side="left", padx=8)
        ttk.Label(top, text=self.t("Search")).pack(side="left", padx=(8, 8))
        entry.pack(side="left", fill="x", expand=True, ipady=6)

        bottom = ttk.Frame(self, padding=(16, 8, 16, 14))
        bottom.pack(side="bottom", fill="x")
        self.go = ttk.Button(bottom, text=self.t("Export"), command=self.export)
        self.go.pack(side="right")
        self.say = ttk.Label(bottom, text="", wraplength=600)
        self.say.pack(anchor="w")
        rule = ttk.Label(bottom, text=self.t("Use only in fan work, without commercial purpose."), style="Soft.TLabel", cursor="hand2")
        rule.pack(anchor="w")
        rule.bind("<Button-1>", lambda _e: webbrowser.open(SITE + "#rules"))

        middle = ttk.Frame(self, padding=(16, 0))
        middle.pack(fill="both", expand=True)
        self.list = ttk.Treeview(middle, columns=("id",), show="tree", selectmode="browse")
        self.list.column("#0", width=260, stretch=False)
        self.list.column("id", stretch=True)
        bar = ttk.Scrollbar(middle, command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(fill="both", expand=True)

        self.game.bind("<<ComboboxSelected>>", lambda _e: self.open_game())
        self.shelf.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        self.find.trace_add("write", lambda *_a: self.refresh())
        self.list.bind("<Double-1>", lambda _e: self.export())
        self.after(60, self.pump)
        self.start()

    # work outside the screen's thread; the answer comes back through the queue
    def work(self, job, done):
        self.busy = True
        self.go.state(["disabled"])

        def run():
            try:
                self.jobs.put((done, job(), None))
            except Exception as ex:
                self.jobs.put((done, None, ex))
        threading.Thread(target=run, daemon=True).start()

    def pump(self):
        try:
            while True:
                done, result, error = self.jobs.get_nowait()
                if done is None:
                    self.say["text"] = result
                    continue
                self.busy = False
                self.go.state(["!disabled"])
                if error is not None:
                    self.say["text"] = str(error)
                else:
                    done(result)
        except queue.Empty:
            pass
        self.after(60, self.pump)

    def start(self):
        self.ready = [g for g in library.games() if g["status"] == "ready"]
        if not self.ready:
            self.say["text"] = self.t("No supported game was found in your Steam.")
            self.go.state(["disabled"])
            return
        self.game["values"] = [g["name"] for g in self.ready]
        self.game.current(0)
        self.open_game()

    def has_reader(self):
        return bool(unreal.program() if self.key() in unreal.GAMES else engine.path())

    def install(self):
        tell = lambda done, total: self.jobs.put((None, self.t("Downloading: %d%%") % (done * 100 // total), None))
        get = engine.install_unreal if self.key() in unreal.GAMES else engine.install
        self.work(lambda: get(tell), lambda _r: self.open_game())

    def key(self):
        return self.ready[self.game.current()]["key"]

    def open_game(self):
        if self.busy:
            return
        if not self.has_reader():
            self.go.configure(text=self.t("Install the extractor (65 MB)"), command=self.install)
            self.say["text"] = self.t("The extractor is a free program made by other people. It is downloaded from its official page, once.")
            return
        self.go.configure(text=self.t("Export"), command=self.export)
        key = self.key()
        self.say["text"] = self.t("Reading the game…")

        def ready(shelves):
            self.shelves = [""] + [s["name"] for s in shelves]
            self.shelf["values"] = [self.t("All")] + ["%s (%d)" % (s["name"], s["models"]) for s in shelves]
            self.shelf.current(0)
            self.refresh()
        self.work(lambda: library.shelves(key), ready)

    def refresh(self):
        if self.busy or not getattr(self, "shelves", None):
            return
        total, self.rows = library.search(self.key(), self.find.get(), self.shelves[self.shelf.current()], 0, 200)
        self.list.delete(*self.list.get_children())
        for n, m in enumerate(self.rows):
            self.list.insert("", "end", iid=str(n), text=m["name"], values=(m["id"],))
        self.say["text"] = self.t("%d models") % total

    def export(self):
        if self.busy:
            return
        chosen = self.list.selection()
        if not chosen:
            self.say["text"] = self.t("Choose a model in the list.")
            return
        folder = filedialog.askdirectory(parent=self, title=self.t("Where to save"))
        if not folder:
            return
        key, model = self.key(), self.rows[int(chosen[0])]["id"]
        self.say["text"] = self.t("Exporting…")

        def ready(r):
            self.say["text"] = self.t("Saved, but %d textures were not found in the game.") % len(r["missing"]) if r["missing"] else \
                self.t("Saved in %s") % os.path.dirname(r["file"])
        self.work(lambda: library.export(key, model, os.path.normpath(folder)), ready)


def main():
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except OSError:
            pass
    Window().mainloop()
    return 0
