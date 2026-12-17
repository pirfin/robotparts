from __future__ import annotations

import asyncio
import ctypes
import os
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import httpx
import uvicorn

SERVER_DIR = Path(__file__).parent
PROJECT_ROOT = SERVER_DIR.parent
DATA_GDK_DIR = PROJECT_ROOT / "datos" / "valery_gdk"
DATA_GLOSSARY_DIR = PROJECT_ROOT / "datos" / "glosario"
DATA_SUPPLIERS_DIR = PROJECT_ROOT / "datos" / "proveedores"

if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import ai_employee
import database
import exporter
import importer
import slang_glossary
import suppliers
from discovery import DISCOVERY_PORT, get_local_ipv4_addresses
from main import app as fastapi_app
from tunnel import QuickTunnel

API_PORT = 8000


class _ThreadedUvicornServer(uvicorn.Server):
    """Uvicorn server safe to run inside a background thread on Windows."""

    def install_signal_handlers(self) -> None:
        pass


class ServerThread(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.server: _ThreadedUvicornServer | None = None
        self.error: str | None = None

    def run(self) -> None:
        try:
            config = uvicorn.Config(
                fastapi_app,
                host="0.0.0.0",
                port=API_PORT,
                log_level="warning",
                log_config=None,
            )
            self.server = _ThreadedUvicornServer(config)
            self.server.run()
        except Exception as exc:
            self.error = str(exc)

    def stop(self) -> None:
        if self.server:
            self.server.should_exit = True


class RobotPartsPCApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("RobotParts Pesados — PC (Chat + Inventario)")
        self.root.geometry("1020x680")
        self.root.minsize(860, 560)
        self.root.configure(bg="#F4F6FA")
        ico_path = SERVER_DIR / "robotparts_icon.ico"
        if ico_path.exists():
            try:
                self.root.iconbitmap(str(ico_path))
            except Exception:
                pass

        database.init_db()
        self.server_thread = ServerThread()
        self.server_thread.start()
        self.tunnel = QuickTunnel(port=API_PORT)
        self._sending_chat = False

        self._configure_styles()
        self._install_context_menus()
        self._build_ui()
        self.refresh_inventory()
        self.refresh_clients()
        self.refresh_knowledge()
        self._sync_folders_silent()
        self._append_bot_message(
            "¡Hola! Soy tu asistente de RobotParts Pesados. Puedes preguntarme por piezas o entrenarme aquí mismo:\n"
            "• 'Recuerda que abrimos de lunes a sábado de 8am a 6pm'\n"
            "• 'Agrega pieza: Turbo Holset HX40, marca Holset, para Cummins ISM, precio $650, stock 3'\n"
            "• 'Cambia el precio de FLT-CUM-FS19765 a $42'"
        )
        self.root.after(1200, self._poll_status)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Treeview", rowheight=28, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        style.configure("TNotebook.Tab", font=("Segoe UI", 10, "bold"), padding=(16, 8))

    @staticmethod
    def _get_system_clipboard() -> str | None:
        """Reads text directly from the Windows clipboard (CF_UNICODETEXT), bypassing Tcl/Tk's stale cache."""
        if os.name != "nt":
            return None
        import ctypes
        import time

        CF_UNICODETEXT = 13
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_bool
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        user32.GetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = ctypes.c_bool
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_bool

        for _ in range(5):
            if user32.OpenClipboard(None):
                try:
                    handle = user32.GetClipboardData(CF_UNICODETEXT)
                    if not handle:
                        return ""
                    ptr = kernel32.GlobalLock(handle)
                    if not ptr:
                        return ""
                    try:
                        return ctypes.wstring_at(ptr)
                    finally:
                        kernel32.GlobalUnlock(handle)
                finally:
                    user32.CloseClipboard()
            time.sleep(0.02)
        return None

    @staticmethod
    def _set_system_clipboard(text: str) -> bool:
        """Writes Unicode text directly to the Windows clipboard (CF_UNICODETEXT)."""
        if os.name != "nt":
            return False
        import ctypes
        import time

        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_bool
        user32.EmptyClipboard.argtypes = []
        user32.EmptyClipboard.restype = ctypes.c_bool
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = ctypes.c_bool
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_bool

        data = (text + "\0").encode("utf-16-le")
        for _ in range(5):
            if user32.OpenClipboard(None):
                try:
                    user32.EmptyClipboard()
                    hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                    if not hmem:
                        return False
                    ptr = kernel32.GlobalLock(hmem)
                    if not ptr:
                        return False
                    try:
                        ctypes.memmove(ptr, data, len(data))
                    finally:
                        kernel32.GlobalUnlock(hmem)
                    user32.SetClipboardData(CF_UNICODETEXT, hmem)
                    return True
                finally:
                    user32.CloseClipboard()
            time.sleep(0.02)
        return False

    def _install_context_menus(self) -> None:
        """Enables reliable Cut/Copy/Paste/Select All (right-click & Ctrl+C/X/V) using the real Windows clipboard."""
        menu = tk.Menu(self.root, tearoff=0)

        def _is_editable(w: tk.Widget) -> bool:
            try:
                return str(w.cget("state")) not in ("disabled", "readonly")
            except Exception:
                return True

        def do_copy(w: tk.Widget) -> str:
            selected = ""
            try:
                if isinstance(w, tk.Text):
                    if w.tag_ranges(tk.SEL):
                        selected = w.get(tk.SEL_FIRST, tk.SEL_LAST)
                else:
                    if w.selection_present():
                        selected = w.selection_get()
            except Exception:
                try:
                    selected = w.selection_get()
                except Exception:
                    selected = ""
            if selected:
                if not self._set_system_clipboard(selected):
                    try:
                        self.root.clipboard_clear()
                        self.root.clipboard_append(selected)
                    except Exception:
                        pass
            return "break"

        def do_paste(w: tk.Widget) -> str:
            if not _is_editable(w):
                return "break"
            text = self._get_system_clipboard()
            if text is None:
                try:
                    text = self.root.clipboard_get()
                except Exception:
                    text = ""
            if not text:
                return "break"
            try:
                if isinstance(w, tk.Text):
                    if w.tag_ranges(tk.SEL):
                        w.delete(tk.SEL_FIRST, tk.SEL_LAST)
                    w.insert(tk.INSERT, text)
                else:
                    clean = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
                    try:
                        if w.selection_present():
                            w.delete(tk.SEL_FIRST, tk.SEL_LAST)
                    except Exception:
                        pass
                    w.insert(tk.INSERT, clean)
            except Exception:
                pass
            return "break"

        def do_cut(w: tk.Widget) -> str:
            do_copy(w)
            if not _is_editable(w):
                return "break"
            try:
                if isinstance(w, tk.Text):
                    if w.tag_ranges(tk.SEL):
                        w.delete(tk.SEL_FIRST, tk.SEL_LAST)
                elif w.selection_present():
                    w.delete(tk.SEL_FIRST, tk.SEL_LAST)
            except Exception:
                pass
            return "break"

        def select_all(w: tk.Widget) -> str:
            try:
                if isinstance(w, tk.Text):
                    w.tag_add(tk.SEL, "1.0", tk.END)
                    w.mark_set(tk.INSERT, "1.0")
                else:
                    w.selection_range(0, tk.END)
                    w.icursor(tk.END)
            except Exception:
                pass
            return "break"

        def show_menu(event: tk.Event) -> str:
            widget = event.widget
            try:
                widget.focus_set()
            except Exception:
                pass
            editable = _is_editable(widget)

            menu.delete(0, tk.END)
            if editable:
                menu.add_command(label="Cortar", command=lambda w=widget: do_cut(w))
            menu.add_command(label="Copiar", command=lambda w=widget: do_copy(w))
            if editable:
                menu.add_command(label="Pegar", command=lambda w=widget: do_paste(w))
            menu.add_separator()
            menu.add_command(label="Seleccionar todo", command=lambda w=widget: select_all(w))
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"

        for cls in ("Entry", "TEntry", "TCombobox", "Text"):
            self.root.bind_class(cls, "<Button-3>", show_menu)
            self.root.bind_class(cls, "<Control-v>", lambda e: do_paste(e.widget))
            self.root.bind_class(cls, "<Control-V>", lambda e: do_paste(e.widget))
            self.root.bind_class(cls, "<Shift-Insert>", lambda e: do_paste(e.widget))
            self.root.bind_class(cls, "<Control-c>", lambda e: do_copy(e.widget))
            self.root.bind_class(cls, "<Control-C>", lambda e: do_copy(e.widget))
            self.root.bind_class(cls, "<Control-x>", lambda e: do_cut(e.widget))
            self.root.bind_class(cls, "<Control-X>", lambda e: do_cut(e.widget))

    def _build_ui(self) -> None:
        # Top banner
        header = tk.Frame(self.root, bg="#1565C0", padx=20, pady=14)
        header.pack(fill=tk.X)

        left = tk.Frame(header, bg="#1565C0")
        left.pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Label(
            left,
            text="RobotParts Pesados",
            font=("Segoe UI", 18, "bold"),
            fg="white",
            bg="#1565C0",
        ).pack(anchor="w")

        self.subtitle_var = tk.StringVar(value="Iniciando servidor local e IA...")
        tk.Label(
            left,
            textvariable=self.subtitle_var,
            font=("Segoe UI", 10),
            fg="#DCEBFF",
            bg="#1565C0",
        ).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(header, bg="#1565C0")
        right.pack(side=tk.RIGHT)

        self.status_badge = tk.Label(
            right,
            text="● INICIANDO...",
            font=("Segoe UI", 10, "bold"),
            fg="#92400E",
            bg="#FEF3C7",
            padx=12,
            pady=5,
        )
        self.status_badge.pack(anchor="e")

        # Connection strip
        info_card = tk.Frame(
            self.root,
            bg="white",
            padx=16,
            pady=10,
            highlightbackground="#DCE3EE",
            highlightthickness=1,
        )
        info_card.pack(fill=tk.X, padx=16, pady=(12, 8))

        info_left = tk.Frame(info_card, bg="white")
        info_left.pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Label(
            info_left,
            text="Conexión automática con el teléfono activada (mismo Wi-Fi o Hotspot de Windows)",
            font=("Segoe UI", 10, "bold"),
            fg="#0F172A",
            bg="white",
        ).pack(anchor="w")

        self.ip_var = tk.StringVar(value="Detectando dirección local...")
        tk.Label(
            info_left,
            textvariable=self.ip_var,
            font=("Segoe UI", 9),
            fg="#475569",
            bg="white",
        ).pack(anchor="w", pady=(2, 0))

        tk.Button(
            info_card,
            text="Permitir Wi-Fi (Firewall)",
            command=self._configure_firewall,
            bg="#E8EEF6",
            fg="#0F172A",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        self.tunnel_btn = tk.Button(
            info_card,
            text="Enlace Internet (4G)",
            command=self._toggle_tunnel,
            bg="#7C3AED",
            fg="white",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        self.tunnel_btn.pack(side=tk.RIGHT, padx=(0, 8))

        # Notebook tabs: Chat + Inventory + Suppliers + Clients + Memory
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=16, pady=(4, 14))

        chat_tab = tk.Frame(notebook, bg="#F4F6FA")
        inv_tab = tk.Frame(notebook, bg="#F4F6FA")
        sup_tab = tk.Frame(notebook, bg="#F4F6FA")
        cli_tab = tk.Frame(notebook, bg="#F4F6FA")
        mem_tab = tk.Frame(notebook, bg="#F4F6FA")
        notebook.add(chat_tab, text="  Chat con Empleado IA  ")
        notebook.add(inv_tab, text="  Inventario de Camiones  ")
        notebook.add(sup_tab, text="  Proveedores (Por Encargo)  ")
        notebook.add(cli_tab, text="  Clientes y Crédito  ")
        notebook.add(mem_tab, text="  Memoria y Carpetas  ")

        self._build_chat_tab(chat_tab)
        self._build_inventory_tab(inv_tab)
        self._build_suppliers_tab(sup_tab)
        self._build_clients_tab(cli_tab)
        self._build_memory_tab(mem_tab)

    def _build_chat_tab(self, parent: tk.Frame) -> None:
        # Chat history box
        chat_frame = tk.Frame(parent, bg="white", padx=12, pady=12)
        chat_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 6))

        self.chat_text = tk.Text(
            chat_frame,
            wrap=tk.WORD,
            height=8,
            state=tk.DISABLED,
            bg="white",
            fg="#0F172A",
            font=("Segoe UI", 10),
            relief=tk.FLAT,
            padx=8,
            pady=6,
        )
        chat_scroll = ttk.Scrollbar(chat_frame, orient="vertical", command=self.chat_text.yview)
        self.chat_text.configure(yscrollcommand=chat_scroll.set)
        self.chat_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        chat_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.chat_text.tag_configure("user_label", foreground="#1565C0", font=("Segoe UI", 10, "bold"))
        self.chat_text.tag_configure("bot_label", foreground="#15803D", font=("Segoe UI", 10, "bold"))
        self.chat_text.tag_configure("part_info", foreground="#334155", font=("Segoe UI", 9), lmargin1=16, lmargin2=16)
        self.chat_text.tag_configure("system_info", foreground="#64748B", font=("Segoe UI", 9, "italic"))

        # Quick suggestion buttons
        quick_bar = tk.Frame(parent, bg="#F4F6FA", padx=8)
        quick_bar.pack(fill=tk.X, pady=(0, 6))
        for prompt in ["Conchas Mack 673", "Frenos de aire", "Caja Fuller", "Filtro de gasoil Iveco"]:
            tk.Button(
                quick_bar,
                text=prompt,
                command=lambda p=prompt: self._send_chat(p),
                bg="#E8EEF6",
                fg="#0F172A",
                relief=tk.FLAT,
                padx=10,
                pady=4,
                font=("Segoe UI", 9),
                cursor="hand2",
            ).pack(side=tk.LEFT, padx=(0, 6))

        # Input row
        input_bar = tk.Frame(parent, bg="#F4F6FA", padx=8, pady=6)
        input_bar.pack(fill=tk.X, pady=(0, 6))

        self.chat_input = tk.StringVar()
        entry = ttk.Entry(input_bar, textvariable=self.chat_input, font=("Segoe UI", 11))
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=6)
        entry.bind("<Return>", lambda _: self._send_chat())

        self.send_btn = tk.Button(
            input_bar,
            text="Enviar",
            command=self._send_chat,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=18,
            pady=7,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self.send_btn.pack(side=tk.LEFT, padx=(8, 0))

        tk.Button(
            input_bar,
            text="Limpiar",
            command=self._clear_chat,
            bg="#E2E8F0",
            fg="#0F172A",
            relief=tk.FLAT,
            padx=12,
            pady=7,
            font=("Segoe UI", 10),
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(6, 0))

    def _build_inventory_tab(self, parent: tk.Frame) -> None:
        toolbar = tk.Frame(parent, bg="#F4F6FA", padx=8, pady=8)
        toolbar.pack(fill=tk.X)

        tk.Label(
            toolbar,
            text="Buscar:",
            font=("Segoe UI", 10, "bold"),
            fg="#0F172A",
            bg="#F4F6FA",
        ).pack(side=tk.LEFT)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh_inventory())
        ttk.Entry(toolbar, textvariable=self.search_var, width=32, font=("Segoe UI", 10)).pack(
            side=tk.LEFT, padx=(8, 8)
        )

        tk.Button(
            toolbar,
            text="+ Agregar pieza",
            command=self._open_add_dialog,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            toolbar,
            text="Exportar .gdk",
            command=self._export_gdk_dialog,
            bg="#0F766E",
            fg="white",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            toolbar,
            text="Importar (.gdk / .csv)",
            command=self._import_file_dialog,
            bg="#15803D",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            toolbar,
            text="Editar precio / stock",
            command=self._open_edit_dialog,
            bg="#D97706",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        table_frame = tk.Frame(parent, bg="white", padx=8, pady=8)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        columns = ("sku", "name", "brand", "price", "stock", "shelf", "compatible")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        self.tree.heading("sku", text="Código Valery")
        self.tree.heading("name", text="Repuesto")
        self.tree.heading("brand", text="Marca")
        self.tree.heading("price", text="Precio")
        self.tree.heading("stock", text="Stock")
        self.tree.heading("shelf", text="Estantería")
        self.tree.heading("compatible", text="Modelo / Compatibilidad")

        self.tree.column("sku", width=120, anchor="w")
        self.tree.column("name", width=310, anchor="w")
        self.tree.column("brand", width=100, anchor="w")
        self.tree.column("price", width=85, anchor="e")
        self.tree.column("stock", width=65, anchor="center")
        self.tree.column("shelf", width=90, anchor="center")
        self.tree.column("compatible", width=230, anchor="w")

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<Double-1>", lambda _: self._open_edit_dialog())

    def _open_folder(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(folder))
        except Exception as exc:
            messagebox.showerror("Error", f"No se pudo abrir la carpeta: {exc}", parent=self.root)

    def _sync_folders_silent(self) -> None:
        def worker() -> None:
            slang_glossary.reload_glossary()
            suppliers.sync_suppliers_folder()
            self.root.after(0, self.refresh_suppliers)

        threading.Thread(target=worker, daemon=True).start()

    def _sync_folders_with_alert(self) -> None:
        def worker() -> None:
            g_count = slang_glossary.reload_glossary()
            s_res = suppliers.sync_suppliers_folder()

            def on_done() -> None:
                self.refresh_suppliers()
                err_txt = ("\nAvisos: " + "; ".join(s_res["errors"])) if s_res["errors"] else ""
                messagebox.showinfo(
                    "Carpetas sincronizadas",
                    f"Glosario cargado: {g_count} grupos de términos.\n"
                    f"Proveedores cargados: {s_res['suppliers_count']} ({s_res['items_count']} piezas en {s_res['files_loaded']} archivos).{err_txt}",
                    parent=self.root,
                )

            self.root.after(0, on_done)

        threading.Thread(target=worker, daemon=True).start()

    def _build_suppliers_tab(self, parent: tk.Frame) -> None:
        toolbar = tk.Frame(parent, bg="#F4F6FA", padx=8, pady=8)
        toolbar.pack(fill=tk.X)

        tk.Label(
            toolbar,
            text="Buscar en proveedores:",
            font=("Segoe UI", 10, "bold"),
            fg="#0F172A",
            bg="#F4F6FA",
        ).pack(side=tk.LEFT)

        self.sup_search_var = tk.StringVar()
        self.sup_search_var.trace_add("write", lambda *_: self.refresh_suppliers())
        ttk.Entry(toolbar, textvariable=self.sup_search_var, width=28, font=("Segoe UI", 10)).pack(
            side=tk.LEFT, padx=(8, 8)
        )

        tk.Button(
            toolbar,
            text="Recargar listas",
            command=self._sync_folders_with_alert,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            toolbar,
            text="Abrir carpeta Proveedores",
            command=lambda: self._open_folder(DATA_SUPPLIERS_DIR),
            bg="#15803D",
            fg="white",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            toolbar,
            text="Subir catálogo...",
            command=self._upload_supplier_dialog,
            bg="#7C3AED",
            fg="white",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        hint = tk.Label(
            parent,
            text="Suelta listas en cualquier formato con texto (PDF, Word .docx/.doc, Excel .xlsx/.xls, Bloc de notas .txt, .rtf, .odt, .csv, .md, .json, HTML, WhatsApp) en 'datos/proveedores' y pulsa Recargar listas.",
            font=("Segoe UI", 9),
            fg="#475569",
            bg="#F4F6FA",
            anchor="w",
        )
        hint.pack(fill=tk.X, padx=10, pady=(0, 6))

        table_frame = tk.Frame(parent, bg="white", padx=8, pady=8)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        cols = ("supplier", "code", "name", "brand", "price", "contact", "file")
        self.sup_tree = ttk.Treeview(table_frame, columns=cols, show="headings")
        self.sup_tree.heading("supplier", text="Proveedor")
        self.sup_tree.heading("code", text="Código")
        self.sup_tree.heading("name", text="Repuesto / Mercancía")
        self.sup_tree.heading("brand", text="Marca")
        self.sup_tree.heading("price", text="Precio Ref.")
        self.sup_tree.heading("contact", text="Contacto")
        self.sup_tree.heading("file", text="Archivo")

        self.sup_tree.column("supplier", width=160, anchor="w")
        self.sup_tree.column("code", width=110, anchor="w")
        self.sup_tree.column("name", width=270, anchor="w")
        self.sup_tree.column("brand", width=90, anchor="w")
        self.sup_tree.column("price", width=80, anchor="e")
        self.sup_tree.column("contact", width=120, anchor="w")
        self.sup_tree.column("file", width=130, anchor="w")

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.sup_tree.yview)
        self.sup_tree.configure(yscrollcommand=vsb.set)
        self.sup_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

    def refresh_suppliers(self) -> None:
        if not hasattr(self, "sup_tree"):
            return
        q = self.sup_search_var.get().strip() if hasattr(self, "sup_search_var") else ""
        items = suppliers.search_suppliers(q, limit=40) if q else suppliers.list_supplier_items(limit=300)
        for row in self.sup_tree.get_children():
            self.sup_tree.delete(row)
        for it in items:
            price_str = f"${it['price']:.2f}" if it["price"] > 0 else "-"
            self.sup_tree.insert(
                "",
                tk.END,
                values=(
                    it["supplier_name"],
                    it["code"],
                    it["name"],
                    it["brand"],
                    price_str,
                    it["contact"],
                    it["source_file"],
                ),
            )

    def _build_clients_tab(self, parent: tk.Frame) -> None:
        # Row 1: Summary + Action buttons
        top_bar = tk.Frame(parent, bg="#F4F6FA", padx=8, pady=6)
        top_bar.pack(fill=tk.X)

        self.cli_summary_var = tk.StringVar(value="0 clientes · 0 con crédito")
        tk.Label(
            top_bar,
            textvariable=self.cli_summary_var,
            font=("Segoe UI", 10, "bold"),
            fg="#15803D",
            bg="#F4F6FA",
        ).pack(side=tk.LEFT)

        tk.Button(
            top_bar,
            text="Importar (.gdk)",
            command=self._import_clients_dialog,
            bg="#0F766E",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            top_bar,
            text="Editar crédito",
            command=self._edit_selected_client_credit,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            top_bar,
            text="+ Nota / Piezas",
            command=self._open_client_notes_dialog,
            bg="#15803D",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            top_bar,
            text="+ Nuevo cliente",
            command=self._new_client_dialog,
            bg="#7C3AED",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        # Row 2: Dedicated Search & Filter bar
        filter_bar = tk.Frame(parent, bg="white", padx=10, pady=8, highlightbackground="#E2E8F0", highlightthickness=1)
        filter_bar.pack(fill=tk.X, padx=8, pady=(0, 6))

        tk.Label(
            filter_bar,
            text="Buscar:",
            font=("Segoe UI", 9, "bold"),
            fg="#0F172A",
            bg="white",
        ).pack(side=tk.LEFT)

        self.cli_search_var = tk.StringVar()
        self.cli_search_var.trace_add("write", lambda *_: self.refresh_clients())
        ttk.Entry(filter_bar, textvariable=self.cli_search_var, width=26, font=("Segoe UI", 10)).pack(
            side=tk.LEFT, padx=(6, 12)
        )

        tk.Label(filter_bar, text="En:", font=("Segoe UI", 9, "bold"), fg="#475569", bg="white").pack(side=tk.LEFT)
        self._cli_field_map = {
            "Todos": "all",
            "Nombre": "name",
            "Cédula / RIF": "rif",
            "Teléfono": "phone",
            "Código": "code",
            "Dirección": "address",
        }
        self.cli_field_var = tk.StringVar(value="Todos")
        field_cb = ttk.Combobox(
            filter_bar,
            textvariable=self.cli_field_var,
            values=list(self._cli_field_map.keys()),
            state="readonly",
            width=12,
        )
        field_cb.pack(side=tk.LEFT, padx=(4, 12))
        field_cb.bind("<<ComboboxSelected>>", lambda _: self.refresh_clients())

        tk.Label(filter_bar, text="Estado:", font=("Segoe UI", 9, "bold"), fg="#475569", bg="white").pack(side=tk.LEFT)
        self._cli_status_map = {
            "Todos": "all",
            "Con crédito": "credit",
            "Sin crédito": "no_credit",
            "Con deuda": "debt",
            "Sin deuda": "no_debt",
        }
        self.cli_status_var = tk.StringVar(value="Todos")
        status_cb = ttk.Combobox(
            filter_bar,
            textvariable=self.cli_status_var,
            values=list(self._cli_status_map.keys()),
            state="readonly",
            width=12,
        )
        status_cb.pack(side=tk.LEFT, padx=(4, 12))
        status_cb.bind("<<ComboboxSelected>>", lambda _: self.refresh_clients())

        tk.Label(filter_bar, text="Ordenar:", font=("Segoe UI", 9, "bold"), fg="#475569", bg="white").pack(side=tk.LEFT)
        self._cli_sort_map = {
            "Mayor deuda": "default",
            "Nombre A-Z": "name",
            "Fecha deuda": "debt_date",
            "Mayor límite": "limit",
        }
        self.cli_sort_var = tk.StringVar(value="Mayor deuda")
        sort_cb = ttk.Combobox(
            filter_bar,
            textvariable=self.cli_sort_var,
            values=list(self._cli_sort_map.keys()),
            state="readonly",
            width=13,
        )
        sort_cb.pack(side=tk.LEFT, padx=(4, 10))
        sort_cb.bind("<<ComboboxSelected>>", lambda _: self.refresh_clients())

        def clear_filters() -> None:
            self.cli_search_var.set("")
            self.cli_field_var.set("Todos")
            self.cli_status_var.set("Todos")
            self.cli_sort_var.set("Mayor deuda")
            self.refresh_clients()

        tk.Button(
            filter_bar,
            text="Limpiar",
            command=clear_filters,
            bg="#E2E8F0",
            fg="#0F172A",
            relief=tk.FLAT,
            padx=10,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        hint = tk.Label(
            parent,
            text="Importa tus clientes y sus límites/días de crédito directamente desde el respaldo .gdk de Valery (sin tocar tu inventario). También puedes preguntar en el chat: '¿Qué clientes tienen crédito?' o '¿Tiene crédito [nombre]?'",
            font=("Segoe UI", 9),
            fg="#475569",
            bg="#F4F6FA",
            anchor="w",
        )
        hint.pack(fill=tk.X, padx=10, pady=(0, 6))

        table_frame = tk.Frame(parent, bg="white", padx=8, pady=8)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        cols = ("code", "name", "rif", "phone", "credit", "limit", "days", "balance", "debt_date")
        self.cli_tree = ttk.Treeview(table_frame, columns=cols, show="headings")
        self.cli_tree.heading("code", text="Código")
        self.cli_tree.heading("name", text="Cliente / Razón Social")
        self.cli_tree.heading("rif", text="RIF / Cédula")
        self.cli_tree.heading("phone", text="Teléfono")
        self.cli_tree.heading("credit", text="Crédito")
        self.cli_tree.heading("limit", text="Límite $")
        self.cli_tree.heading("days", text="Días")
        self.cli_tree.heading("balance", text="Deuda $")
        self.cli_tree.heading("debt_date", text="Fecha deuda")

        self.cli_tree.column("code", width=85, anchor="w")
        self.cli_tree.column("name", width=240, anchor="w")
        self.cli_tree.column("rif", width=105, anchor="w")
        self.cli_tree.column("phone", width=120, anchor="w")
        self.cli_tree.column("credit", width=65, anchor="center")
        self.cli_tree.column("limit", width=80, anchor="e")
        self.cli_tree.column("days", width=50, anchor="center")
        self.cli_tree.column("balance", width=85, anchor="e")
        self.cli_tree.column("debt_date", width=115, anchor="center")

        self.cli_tree.tag_configure("has_credit", background="#ECFDF5", foreground="#065F46")
        self.cli_tree.bind("<Double-1>", lambda _: self._open_client_notes_dialog())

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.cli_tree.yview)
        self.cli_tree.configure(yscrollcommand=vsb.set)
        self.cli_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

    def refresh_clients(self) -> None:
        if not hasattr(self, "cli_tree"):
            return
        q = self.cli_search_var.get().strip() if hasattr(self, "cli_search_var") else ""
        field = self._cli_field_map.get(self.cli_field_var.get(), "all") if hasattr(self, "cli_field_var") else "all"
        cfilter = self._cli_status_map.get(self.cli_status_var.get(), "all") if hasattr(self, "cli_status_var") else "all"
        sort_by = self._cli_sort_map.get(self.cli_sort_var.get(), "default") if hasattr(self, "cli_sort_var") else "default"
        items = (
            database.search_clients(
                q,
                credit_filter=cfilter,
                search_field=field,
                sort_by=sort_by,
                limit=200,
            )
            if q
            else database.list_clients(
                credit_filter=cfilter,
                sort_by=sort_by,
                limit=500,
            )
        )
        total = database.count_clients()
        credit_total = database.count_credit_clients()
        self.cli_summary_var.set(f"{total} clientes · {credit_total} con crédito · Mostrando {len(items)}")

        for row in self.cli_tree.get_children():
            self.cli_tree.delete(row)
        for c in items:
            tag = ("has_credit",) if c["has_credit"] else ()
            debt_date = (
                c.get("balance_updated_at") or "Valery"
                if c["balance"] > 0
                else "-"
            )
            self.cli_tree.insert(
                "",
                tk.END,
                iid=c["code"],
                tags=tag,
                values=(
                    c["code"],
                    c["name"],
                    c["rif"],
                    c["phone"],
                    "SÍ" if c["has_credit"] else "NO",
                    f"${c['credit_limit']:.2f}" if c["credit_limit"] > 0 else "-",
                    str(c["credit_days"]) if c["credit_days"] > 0 else "-",
                    f"${c['balance']:.2f}" if c["balance"] > 0 else "$0.00",
                    debt_date,
                ),
            )

    def _import_clients_dialog(self) -> None:
        DATA_GDK_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(
            parent=self.root,
            initialdir=str(DATA_GDK_DIR),
            title="Importar clientes de Valery (.gdk, .fdb, .xlsx, .csv)",
            filetypes=[
                ("Valery / Clientes", "*.gdk *.gbk *.fdb *.xlsx *.xlsm *.csv *.txt"),
                ("Respaldo Valery (.gdk)", "*.gdk *.gbk"),
                ("Excel / CSV", "*.xlsx *.xlsm *.csv *.txt"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if not path:
            return

        self.subtitle_var.set("Importando clientes y créditos desde Valery (sin tocar tu inventario)...")

        def worker() -> None:
            try:
                res = importer.import_clients_file(path, replace_all=False)

                def on_ok() -> None:
                    self.refresh_clients()
                    messagebox.showinfo(
                        "Clientes importados",
                        f"Formato: {res['format']}\n"
                        f"Clientes nuevos: {res['created']}\n"
                        f"Clientes actualizados: {res['updated']}\n"
                        f"Clientes con crédito: {res['with_credit']}",
                        parent=self.root,
                    )

                self.root.after(0, on_ok)
            except Exception as exc:
                self.root.after(0, lambda: messagebox.showerror("Error al importar clientes", str(exc), parent=self.root))

        threading.Thread(target=worker, daemon=True).start()

    def _edit_selected_client_credit(self) -> None:
        selected = self.cli_tree.selection()
        if not selected:
            messagebox.showinfo("Selecciona un cliente", "Haz clic en un cliente de la lista primero.", parent=self.root)
            return
        code = selected[0]
        client = database.get_client_by_code(code)
        if not client:
            return

        win = tk.Toplevel(self.root)
        win.title(f"Crédito — {client['name']}")
        win.geometry("400x310")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        frm = tk.Frame(win, padx=16, pady=14)
        frm.pack(fill=tk.BOTH, expand=True)

        tk.Label(frm, text=f"{client['name']} ({client['code']})", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        if client["rif"]:
            tk.Label(frm, text=f"RIF: {client['rif']}  ·  Tel: {client['phone']}", font=("Segoe UI", 9), fg="#475569").pack(anchor="w", pady=(0, 10))

        has_credit_var = tk.BooleanVar(value=bool(client["has_credit"]))
        tk.Checkbutton(frm, text="Tiene crédito autorizado con nosotros", variable=has_credit_var, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))

        def row_entry(label: str, init_val: str) -> tk.StringVar:
            r = tk.Frame(frm)
            r.pack(fill=tk.X, pady=3)
            tk.Label(r, text=label, width=18, anchor="w", font=("Segoe UI", 9)).pack(side=tk.LEFT)
            v = tk.StringVar(value=init_val)
            ttk.Entry(r, textvariable=v).pack(side=tk.LEFT, fill=tk.X, expand=True)
            return v

        lim_var = row_entry("Límite de crédito ($):", f"{client['credit_limit']:.2f}")
        days_var = row_entry("Días de crédito:", str(client["credit_days"]))
        bal_var = row_entry("Saldo pendiente ($):", f"{client['balance']:.2f}")
        notes_var = row_entry("Notas:", client["notes"])

        def save() -> None:
            try:
                lim = max(0.0, float(lim_var.get().replace(",", ".").strip() or "0"))
                days = max(0, int(days_var.get().strip() or "0"))
                bal = max(0.0, float(bal_var.get().replace(",", ".").strip() or "0"))
            except ValueError:
                messagebox.showerror("Valor inválido", "Revisa que límite, días y saldo sean números válidos.", parent=win)
                return
            database.update_client(
                code,
                {
                    "has_credit": has_credit_var.get(),
                    "credit_limit": lim,
                    "credit_days": days,
                    "balance": bal,
                    "notes": notes_var.get().strip(),
                },
            )
            self.refresh_clients()
            win.destroy()

        tk.Button(
            frm,
            text="Guardar cambios",
            command=save,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=7,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        ).pack(pady=(12, 0), anchor="e")

    def _new_client_dialog(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Agregar cliente nuevo")
        win.geometry("440x380")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        frm = tk.Frame(win, padx=16, pady=14)
        frm.pack(fill=tk.BOTH, expand=True)

        tk.Label(frm, text="Nuevo cliente", font=("Segoe UI", 11, "bold"), fg="#0F172A").pack(anchor="w", pady=(0, 8))

        def row_entry(label: str, init_val: str = "") -> tuple[tk.StringVar, ttk.Entry]:
            r = tk.Frame(frm)
            r.pack(fill=tk.X, pady=4)
            tk.Label(r, text=label, width=18, anchor="w", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
            v = tk.StringVar(value=init_val)
            e = ttk.Entry(r, textvariable=v, font=("Segoe UI", 10))
            e.pack(side=tk.LEFT, fill=tk.X, expand=True)
            return v, e

        name_var, name_entry = row_entry("Nombre / Razón:*")
        rif_var, _ = row_entry("Cédula o RIF:")
        phone_var, _ = row_entry("Teléfono:")
        addr_var, _ = row_entry("Dirección:")

        has_credit_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            frm,
            text="Tiene crédito autorizado con nosotros",
            variable=has_credit_var,
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(8, 4))

        lim_var, _ = row_entry("Límite crédito ($):", "0")
        days_var, _ = row_entry("Días de crédito:", "0")

        def save_new() -> None:
            name = name_var.get().strip()
            if len(name) < 2:
                messagebox.showerror("Nombre requerido", "Escribe el nombre del cliente.", parent=win)
                return
            try:
                lim = max(0.0, float(lim_var.get().replace(",", ".").strip() or "0"))
                days = max(0, int(days_var.get().strip() or "0"))
            except ValueError:
                messagebox.showerror("Valor inválido", "Límite y días deben ser números válidos.", parent=win)
                return
            created = database.create_client(
                {
                    "name": name,
                    "rif": rif_var.get().strip(),
                    "phone": phone_var.get().strip(),
                    "address": addr_var.get().strip(),
                    "has_credit": has_credit_var.get(),
                    "credit_limit": lim,
                    "credit_days": days,
                }
            )
            self.refresh_clients()
            messagebox.showinfo(
                "Cliente agregado",
                f"Se registró '{created['name']}' (Código {created['code']}).",
                parent=self.root,
            )
            win.destroy()

        tk.Button(
            frm,
            text="Guardar cliente",
            command=save_new,
            bg="#7C3AED",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=7,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        ).pack(pady=(12, 0), anchor="e")
        name_entry.focus_set()

    def _open_client_notes_dialog(self, client_code: str | None = None) -> None:
        if client_code:
            code = client_code
        else:
            selected = self.cli_tree.selection()
            if not selected:
                messagebox.showinfo(
                    "Selecciona un cliente",
                    "Haz clic en un cliente de la lista primero para agregar una nota o ver su deuda.",
                    parent=self.root,
                )
                return
            code = selected[0]
        client = database.get_client_by_code(code)
        if not client:
            return

        win = tk.Toplevel(self.root)
        win.title(f"Notas y Deuda — {client['name']}")
        win.geometry("780x680")
        win.minsize(700, 580)
        win.transient(self.root)
        win.grab_set()

        frm = tk.Frame(win, bg="#F4F6FA", padx=14, pady=10)
        frm.pack(fill=tk.BOTH, expand=True)

        # Header summary card
        header = tk.Frame(frm, bg="white", padx=12, pady=8, highlightbackground="#E2E8F0", highlightthickness=1)
        header.pack(fill=tk.X, pady=(0, 8))

        top_row = tk.Frame(header, bg="white")
        top_row.pack(fill=tk.X)
        tk.Label(
            top_row,
            text=f"{client['name']} ({client['code']})",
            font=("Segoe UI", 11, "bold"),
            fg="#0F172A",
            bg="white",
        ).pack(side=tk.LEFT)

        tk.Label(
            top_row,
            text="CRÉDITO: SÍ" if client["has_credit"] else "SIN CRÉDITO",
            font=("Segoe UI", 9, "bold"),
            fg="#15803D" if client["has_credit"] else "#64748B",
            bg="#ECFDF5" if client["has_credit"] else "#F1F5F9",
            padx=8,
            pady=2,
        ).pack(side=tk.RIGHT)

        info_bits = []
        if client["rif"]:
            info_bits.append(f"RIF: {client['rif']}")
        if client["phone"]:
            info_bits.append(f"Tel: {client['phone']}")
        if client["credit_limit"] > 0:
            info_bits.append(f"Límite: ${client['credit_limit']:.2f}")
        if client["credit_days"] > 0:
            info_bits.append(f"Plazo: {client['credit_days']} días")
        if info_bits:
            tk.Label(header, text="  ·  ".join(info_bits), font=("Segoe UI", 9), fg="#475569", bg="white").pack(anchor="w", pady=(2, 2))

        if client["address"]:
            tk.Label(header, text=f"Dirección: {client['address']}", font=("Segoe UI", 8), fg="#64748B", bg="white").pack(anchor="w")

        def _fmt_debt(c: dict[str, Any]) -> str:
            if c["balance"] > 0:
                d = c.get("balance_updated_at") or "Saldo inicial Valery"
                return f"Deuda actual: ${c['balance']:.2f}   ·   Fecha deuda: {d}"
            return "Deuda actual: $0.00"

        balance_var = tk.StringVar(value=_fmt_debt(client))
        balance_lbl = tk.Label(
            header,
            textvariable=balance_var,
            font=("Segoe UI", 11, "bold"),
            fg="#B91C1C" if client["balance"] > 0 else "#15803D",
            bg="white",
        )
        balance_lbl.pack(anchor="w", pady=(2, 0))

        # Form card
        form = tk.Frame(frm, bg="white", padx=12, pady=10, highlightbackground="#E2E8F0", highlightthickness=1)
        form.pack(fill=tk.X, pady=(0, 8))

        type_var = tk.StringVar(value="charge")
        type_row = tk.Frame(form, bg="white")
        type_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(type_row, text="Movimiento:", font=("Segoe UI", 9, "bold"), bg="white", fg="#0F172A").pack(side=tk.LEFT, padx=(0, 8))

        charge_panel = tk.Frame(form, bg="white")
        payment_panel = tk.Frame(form, bg="white")

        def toggle_mode() -> None:
            if type_var.get() == "charge":
                payment_panel.pack_forget()
                charge_panel.pack(fill=tk.X)
                save_btn.configure(text="+ Guardar nota y sumar a la deuda", bg="#15803D")
            else:
                charge_panel.pack_forget()
                payment_panel.pack(fill=tk.X)
                save_btn.configure(text="- Registrar abono / pago", bg="#1565C0")

        tk.Radiobutton(
            type_row,
            text="Nota de piezas (+ suma a deuda)",
            variable=type_var,
            value="charge",
            command=toggle_mode,
            bg="white",
            font=("Segoe UI", 9, "bold"),
            fg="#B91C1C",
            activebackground="white",
        ).pack(side=tk.LEFT, padx=(0, 14))
        tk.Radiobutton(
            type_row,
            text="Abono / Pago (- resta de deuda)",
            variable=type_var,
            value="payment",
            command=toggle_mode,
            bg="white",
            font=("Segoe UI", 9, "bold"),
            fg="#15803D",
            activebackground="white",
        ).pack(side=tk.LEFT)

        # --- CHARGE PANEL (Search part + qty + manual price) ---
        search_results_data: list[dict[str, Any]] = []
        selected_part: dict[str, Any] = {}
        draft_items: list[dict[str, Any]] = []

        psearch_row = tk.Frame(charge_panel, bg="white")
        psearch_row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(psearch_row, text="Buscar pieza:", font=("Segoe UI", 9, "bold"), bg="white").pack(side=tk.LEFT)
        part_q_var = tk.StringVar()
        part_q_entry = ttk.Entry(psearch_row, textvariable=part_q_var, width=32, font=("Segoe UI", 10))
        part_q_entry.pack(side=tk.LEFT, padx=(6, 6), fill=tk.X, expand=True)

        results_lb = tk.Listbox(charge_panel, height=4, font=("Segoe UI", 9), activestyle="dotbox")
        results_lb.pack(fill=tk.X, pady=(0, 6))

        selected_lbl_var = tk.StringVar(value="Pieza seleccionada: (busca y haz clic en una pieza arriba)")
        tk.Label(charge_panel, textvariable=selected_lbl_var, font=("Segoe UI", 9, "bold"), fg="#1565C0", bg="white").pack(anchor="w", pady=(0, 4))

        def do_part_search(*_: Any) -> None:
            q = part_q_var.get().strip()
            results_lb.delete(0, tk.END)
            search_results_data.clear()
            if not q:
                return
            found = database.search_parts(q, limit=12)
            for p in found:
                search_results_data.append(p)
                results_lb.insert(tk.END, f"{p['sku']} — {p['name']}  (Stock: {p['stock']})")

        part_q_var.trace_add("write", do_part_search)

        def on_pick_part(_evt: Any = None) -> None:
            sel = results_lb.curselection()
            if not sel:
                return
            idx = sel[0]
            if idx < len(search_results_data):
                p = search_results_data[idx]
                selected_part.clear()
                selected_part.update(p)
                selected_lbl_var.set(f"Pieza seleccionada: {p['name']} ({p['sku']})")
                unit_price_entry.focus_set()

        results_lb.bind("<<ListboxSelect>>", on_pick_part)

        qty_price_row = tk.Frame(charge_panel, bg="white")
        qty_price_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(qty_price_row, text="Cantidad:", font=("Segoe UI", 9, "bold"), bg="white").pack(side=tk.LEFT)
        qty_var = tk.StringVar(value="1")
        ttk.Entry(qty_price_row, textvariable=qty_var, width=7, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(6, 12))

        tk.Label(qty_price_row, text="Precio c/u ($):", font=("Segoe UI", 9, "bold"), bg="white").pack(side=tk.LEFT)
        unit_price_var = tk.StringVar(value="")
        unit_price_entry = ttk.Entry(qty_price_row, textvariable=unit_price_var, width=12, font=("Segoe UI", 10))
        unit_price_entry.pack(side=tk.LEFT, padx=(6, 12))

        draft_lb = tk.Listbox(charge_panel, height=3, font=("Segoe UI", 9))
        draft_total_var = tk.StringVar(value="Total de esta nota: $0.00")

        def refresh_draft() -> None:
            draft_lb.delete(0, tk.END)
            total = 0.0
            for it in draft_items:
                sub = round(it["qty"] * it["unit_price"], 2)
                total += sub
                draft_lb.insert(tk.END, f"{it['qty']}x {it['name']} (${it['unit_price']:.2f} c/u) = ${sub:.2f}")
            draft_total_var.set(f"Total de esta nota: ${total:.2f}")

        def add_draft_item() -> bool:
            if not selected_part:
                messagebox.showwarning("Elige una pieza", "Busca y selecciona una pieza de la lista primero.", parent=win)
                return False
            try:
                qty = int(qty_var.get().strip())
                if qty < 1:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Cantidad inválida", "La cantidad debe ser un número entero mayor o igual a 1.", parent=win)
                return False
            try:
                price = float(unit_price_var.get().replace(",", ".").strip())
                if price <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Precio inválido", "Escribe el precio unitario de la pieza (mayor a 0).", parent=win)
                return False
            draft_items.append(
                {
                    "sku": selected_part.get("sku", ""),
                    "name": selected_part.get("name", ""),
                    "qty": qty,
                    "unit_price": round(price, 2),
                }
            )
            selected_part.clear()
            selected_lbl_var.set("Pieza seleccionada: (busca otra pieza o guarda la nota)")
            qty_var.set("1")
            unit_price_var.set("")
            part_q_var.set("")
            refresh_draft()
            part_q_entry.focus_set()
            return True

        tk.Button(
            qty_price_row,
            text="+ Agregar pieza",
            command=add_draft_item,
            bg="#0F766E",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.LEFT)

        def remove_draft_item() -> None:
            sel = draft_lb.curselection()
            if sel:
                draft_items.pop(sel[0])
                refresh_draft()

        tk.Button(
            qty_price_row,
            text="Quitar",
            command=remove_draft_item,
            bg="#E2E8F0",
            fg="#0F172A",
            relief=tk.FLAT,
            padx=8,
            pady=4,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        draft_lb.pack(fill=tk.X, pady=(0, 4))
        tk.Label(charge_panel, textvariable=draft_total_var, font=("Segoe UI", 10, "bold"), fg="#B91C1C", bg="white").pack(anchor="e")

        # --- PAYMENT PANEL ---
        pay_row = tk.Frame(payment_panel, bg="white")
        pay_row.pack(fill=tk.X, pady=4)
        tk.Label(pay_row, text="Monto abono ($):", font=("Segoe UI", 9, "bold"), bg="white").pack(side=tk.LEFT)
        pay_amount_var = tk.StringVar()
        ttk.Entry(pay_row, textvariable=pay_amount_var, width=14, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(6, 14))
        tk.Label(pay_row, text="Observación:", font=("Segoe UI", 9), bg="white").pack(side=tk.LEFT)
        pay_desc_var = tk.StringVar()
        ttk.Entry(pay_row, textvariable=pay_desc_var, font=("Segoe UI", 10)).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))

        charge_panel.pack(fill=tk.X)

        if not client["has_credit"]:
            tk.Label(
                form,
                text="Aviso: Este cliente no tiene crédito habilitado. Actívalo en «Editar crédito» para sumarle notas.",
                font=("Segoe UI", 9, "bold"),
                fg="#B45309",
                bg="white",
            ).pack(anchor="w", pady=(4, 2))

        # History table
        hist_frame = tk.Frame(frm, bg="white", padx=8, pady=8, highlightbackground="#E2E8F0", highlightthickness=1)
        hist_frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            hist_frame,
            text="Historial de notas y abonos (con fecha automática):",
            font=("Segoe UI", 9, "bold"),
            fg="#0F172A",
            bg="white",
        ).pack(anchor="w", pady=(0, 4))

        cols = ("date", "type", "desc", "amount", "by")
        notes_tree = ttk.Treeview(hist_frame, columns=cols, show="headings", height=6)
        notes_tree.heading("date", text="Fecha")
        notes_tree.heading("type", text="Tipo")
        notes_tree.heading("desc", text="Piezas / Detalle")
        notes_tree.heading("amount", text="Total")
        notes_tree.heading("by", text="Origen")

        notes_tree.column("date", width=115, anchor="w")
        notes_tree.column("type", width=95, anchor="center")
        notes_tree.column("desc", width=340, anchor="w")
        notes_tree.column("amount", width=85, anchor="e")
        notes_tree.column("by", width=65, anchor="center")

        notes_tree.tag_configure("charge", foreground="#B91C1C")
        notes_tree.tag_configure("payment", foreground="#15803D")

        vsb = ttk.Scrollbar(hist_frame, orient="vertical", command=notes_tree.yview)
        notes_tree.configure(yscrollcommand=vsb.set)
        notes_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        def refresh_notes() -> None:
            fresh = database.get_client_by_code(code)
            if fresh:
                balance_var.set(_fmt_debt(fresh))
                balance_lbl.configure(fg="#B91C1C" if fresh["balance"] > 0 else "#15803D")
            for r in notes_tree.get_children():
                notes_tree.delete(r)
            for n in database.list_client_credit_notes(code):
                is_charge = n["note_type"] != "payment"
                sign = "+" if is_charge else "-"
                label = "Nota" if is_charge else "Abono"
                origin = "Teléfono" if n["created_by"] == "phone" else "PC"
                notes_tree.insert(
                    "",
                    tk.END,
                    iid=str(n["id"]),
                    tags=("charge" if is_charge else "payment",),
                    values=(
                        n["created_at"],
                        label,
                        n["description"] or "-",
                        f"{sign}${n['amount']:.2f}",
                        origin,
                    ),
                )

        def submit_note() -> None:
            fresh = database.get_client_by_code(code)
            ntype = type_var.get()
            if ntype == "charge":
                if fresh and not fresh["has_credit"]:
                    messagebox.showwarning(
                        "Cliente sin crédito",
                        "Este cliente no tiene crédito habilitado. Habilítale el crédito primero en «Editar crédito».",
                        parent=win,
                    )
                    return
                # If user selected a piece and typed a price without pressing '+ Agregar pieza', include it automatically
                if selected_part and unit_price_var.get().strip():
                    if not add_draft_item():
                        return
                if not draft_items:
                    messagebox.showwarning(
                        "Agrega al menos una pieza",
                        "Busca una pieza, escribe cantidad y precio, y agrégala a la nota.",
                        parent=win,
                    )
                    return
                database.add_client_credit_note(
                    client_code=code,
                    note_type="charge",
                    created_by="pc",
                    items=list(draft_items),
                )
                draft_items.clear()
                refresh_draft()
            else:
                try:
                    amt = float(pay_amount_var.get().replace(",", ".").strip())
                    if amt <= 0:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Monto inválido", "Escribe un monto de abono válido mayor a 0.", parent=win)
                    return
                database.add_client_credit_note(
                    client_code=code,
                    amount=amt,
                    description=pay_desc_var.get().strip(),
                    note_type="payment",
                    created_by="pc",
                )
                pay_amount_var.set("")
                pay_desc_var.set("")

            refresh_notes()
            self.refresh_clients()

        save_btn = tk.Button(
            form,
            text="+ Guardar nota y sumar a la deuda",
            command=submit_note,
            bg="#15803D",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=7,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        save_btn.pack(anchor="e", pady=(6, 0))

        bottom_bar = tk.Frame(frm, bg="#F4F6FA", pady=6)
        bottom_bar.pack(fill=tk.X)

        def delete_selected_note() -> None:
            sel = notes_tree.selection()
            if not sel:
                messagebox.showinfo("Selecciona una nota", "Haz clic en una nota del historial para eliminarla.", parent=win)
                return
            if not messagebox.askyesno(
                "Eliminar nota",
                "¿Eliminar esta nota y revertir su monto en la deuda del cliente?",
                parent=win,
            ):
                return
            database.delete_client_credit_note(int(sel[0]))
            refresh_notes()
            self.refresh_clients()

        tk.Button(
            bottom_bar,
            text="Eliminar nota seleccionada",
            command=delete_selected_note,
            bg="#DC2626",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=5,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.LEFT)

        tk.Button(
            bottom_bar,
            text="Cerrar",
            command=win.destroy,
            bg="#64748B",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=5,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        refresh_notes()
        part_q_entry.focus_set()

    def _build_memory_tab(self, parent: tk.Frame) -> None:
        folders_bar = tk.Frame(parent, bg="white", padx=14, pady=10)
        folders_bar.pack(fill=tk.X, padx=8, pady=(8, 4))

        tk.Label(
            folders_bar,
            text="Carpetas de configuración (sin tocar código):",
            font=("Segoe UI", 10, "bold"),
            fg="#0F172A",
            bg="white",
        ).pack(side=tk.LEFT)

        for lbl, folder, bg in [
            ("Carpeta .gdk", DATA_GDK_DIR, "#0F766E"),
            ("Carpeta Glosario", DATA_GLOSSARY_DIR, "#D97706"),
            ("Carpeta Proveedores", DATA_SUPPLIERS_DIR, "#15803D"),
        ]:
            tk.Button(
                folders_bar,
                text=lbl,
                command=lambda f=folder: self._open_folder(f),
                bg=bg,
                fg="white",
                relief=tk.FLAT,
                padx=10,
                pady=5,
                font=("Segoe UI", 9, "bold"),
                cursor="hand2",
            ).pack(side=tk.RIGHT, padx=(6, 0))

        top = tk.Frame(parent, bg="white", padx=14, pady=12)
        top.pack(fill=tk.X, padx=8, pady=(4, 6))

        tk.Label(
            top,
            text="Enseña reglas, horarios, garantías o políticas de tu tienda (también puedes decir 'Recuerda que...' en el chat):",
            font=("Segoe UI", 10, "bold"),
            fg="#0F172A",
            bg="white",
        ).pack(anchor="w")

        row = tk.Frame(top, bg="white")
        row.pack(fill=tk.X, pady=(8, 0))

        self.note_var = tk.StringVar()
        note_entry = ttk.Entry(row, textvariable=self.note_var, font=("Segoe UI", 10))
        note_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)
        note_entry.bind("<Return>", lambda _: self._add_note_from_tab())

        tk.Button(
            row,
            text="Enseñar a la IA",
            command=self._add_note_from_tab,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=14,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(8, 0))

        list_frame = tk.Frame(parent, bg="white", padx=8, pady=8)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))

        self.mem_tree = ttk.Treeview(list_frame, columns=("note", "date"), show="headings")
        self.mem_tree.heading("note", text="Información aprendida por la IA")
        self.mem_tree.heading("date", text="Guardado")
        self.mem_tree.column("note", width=720, anchor="w")
        self.mem_tree.column("date", width=160, anchor="center")

        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.mem_tree.yview)
        self.mem_tree.configure(yscrollcommand=vsb.set)
        self.mem_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        bottom = tk.Frame(parent, bg="#F4F6FA", padx=8, pady=4)
        bottom.pack(fill=tk.X)

        tk.Button(
            bottom,
            text="Borrar nota seleccionada",
            command=self._delete_selected_note,
            bg="#FEE2E2",
            fg="#B91C1C",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

    def refresh_knowledge(self) -> None:
        if not hasattr(self, "mem_tree"):
            return
        for row in self.mem_tree.get_children():
            self.mem_tree.delete(row)
        for item in database.list_knowledge():
            self.mem_tree.insert("", tk.END, iid=str(item["id"]), values=(item["note"], item["created_at"]))

    def _add_note_from_tab(self) -> None:
        note = self.note_var.get().strip()
        if len(note) < 3:
            return
        database.add_knowledge(note)
        self.note_var.set("")
        self.refresh_knowledge()

    def _delete_selected_note(self) -> None:
        selected = self.mem_tree.selection()
        if not selected:
            return
        database.delete_knowledge(int(selected[0]))
        self.refresh_knowledge()

    def _upload_supplier_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Subir catálogo o lista de proveedor (PDF, Word, Excel, Texto)",
            filetypes=[
                ("Todos los catálogos con texto", "*.pdf *.docx *.doc *.xlsx *.xlsm *.xls *.txt *.csv *.tsv *.rtf *.odt *.ods *.html *.htm *.md *.json *.xml"),
                ("Documentos PDF y Word", "*.pdf *.docx *.doc *.rtf *.odt"),
                ("Excel y CSV", "*.xlsx *.xlsm *.xls *.csv *.tsv"),
                ("Archivos de texto", "*.txt *.md *.json *.xml *.log"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if not path:
            return

        self.subtitle_var.set(f"Leyendo catálogo '{Path(path).name}'...")

        def worker() -> None:
            try:
                res = suppliers.import_supplier_file(path)

                def on_ok() -> None:
                    self.refresh_suppliers()
                    count = res.get("file_items_count", 0)
                    fname = res.get("file_name", Path(path).name)
                    if count > 0:
                        messagebox.showinfo(
                            "Catálogo agregado",
                            f"Archivo: {fname}\n"
                            f"Piezas reconocidas y agregadas: {count}\n"
                            f"Total en proveedores: {res.get('items_count', 0)} piezas ({res.get('suppliers_count', 0)} proveedores).",
                            parent=self.root,
                        )
                    else:
                        messagebox.showwarning(
                            "Sin texto reconocible",
                            f"Se copió '{fname}' a datos/proveedores, pero no se pudieron extraer piezas.\n"
                            "Si es un PDF escaneado como imagen (sin texto seleccionable), necesita OCR o versión con texto.",
                            parent=self.root,
                        )

                self.root.after(0, on_ok)
            except Exception as exc:
                self.root.after(0, lambda: messagebox.showerror("Error al subir catálogo", str(exc), parent=self.root))

        threading.Thread(target=worker, daemon=True).start()

    def _import_file_dialog(self) -> None:
        DATA_GDK_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(
            parent=self.root,
            initialdir=str(DATA_GDK_DIR),
            title="Seleccionar inventario (Valery .gdk, .csv, .dmk)",
            filetypes=[
                ("Respaldo Valery / Inventario", "*.gdk *.gbk *.fdb *.dmk *.csv *.txt *.json *.xml *.dbf"),
                ("Respaldo Valery (.gdk)", "*.gdk *.gbk"),
                ("Archivos CSV", "*.csv"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if not path:
            return

        replace_all = messagebox.askyesno(
            "Modo de importación",
            "¿Quieres REEMPLAZAR el inventario actual con este archivo?\n\n"
            "• Sí = Borra los datos de ejemplo y deja solo los de este archivo.\n"
            "• No = Conserva lo actual y agrega/actualiza desde este archivo.",
            parent=self.root,
        )

        self.subtitle_var.set("Importando inventario (puede tardar 1-2 minutos con archivos .gdk grandes)...")

        def worker() -> None:
            try:
                summary = importer.import_inventory_file(path, replace_all=replace_all)

                def on_ok() -> None:
                    self.refresh_inventory()
                    self.refresh_clients()
                    cli_extra = ""
                    if summary.get("clients_created") or summary.get("clients_updated"):
                        cli_extra = (
                            f"\nClientes importados: {summary.get('clients_created', 0)} nuevos / "
                            f"{summary.get('clients_updated', 0)} actualizados "
                            f"({summary.get('clients_credit', 0)} con crédito)"
                        )
                    messagebox.showinfo(
                        "Importación completada",
                        f"Formato detectado: {summary['format']}\n"
                        f"Piezas nuevas agregadas: {summary['created']}\n"
                        f"Piezas actualizadas: {summary['updated']}\n"
                        f"Filas omitidas: {summary['skipped']}{cli_extra}",
                        parent=self.root,
                    )

                self.root.after(0, on_ok)
            except Exception as exc:
                self.root.after(0, lambda: messagebox.showerror("No se pudo importar", str(exc), parent=self.root))

        threading.Thread(target=worker, daemon=True).start()

    def _export_gdk_dialog(self) -> None:
        base_gdk = exporter.get_last_gdk_path()
        if not base_gdk:
            base_gdk = filedialog.askopenfilename(
                parent=self.root,
                title="Selecciona el respaldo Valery .gdk base",
                filetypes=[("Respaldo Valery (.gdk)", "*.gdk *.gbk"), ("Todos", "*.*")],
            )
            if not base_gdk:
                return

        from datetime import datetime
        default_name = f"valery3_actualizado_{datetime.now().strftime('%Y_%m_%d_%H_%M')}.gdk"
        out_path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Guardar respaldo Valery actualizado (.gdk)",
            initialfile=default_name,
            defaultextension=".gdk",
            filetypes=[("Respaldo Valery (.gdk)", "*.gdk")],
        )
        if not out_path:
            return

        self.subtitle_var.set("Exportando respaldo Valery .gdk (puede tardar 1-2 minutos)...")

        def worker() -> None:
            try:
                res = exporter.export_valery_gdk(base_gdk, out_path, only_modified=False)

                def on_ok() -> None:
                    messagebox.showinfo(
                        "Respaldo .gdk exportado",
                        f"Archivo creado con éxito (compatible con Valery 2016 / Firebird 2.5):\n\n"
                        f"{res['output_path']}\n"
                        f"Tamaño: {res['size_mb']} MB\n"
                        f"Piezas actualizadas: {res['parts_processed']}\n"
                        f"Con estantería/ubicación: {res['locations_updated']}",
                        parent=self.root,
                    )

                self.root.after(0, on_ok)
            except Exception as exc:
                self.root.after(
                    0,
                    lambda: messagebox.showerror("Error al exportar .gdk", str(exc), parent=self.root),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _append_user_message(self, text: str) -> None:
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.insert(tk.END, "Tú: ", "user_label")
        self.chat_text.insert(tk.END, f"{text}\n\n")
        self.chat_text.see(tk.END)
        self.chat_text.configure(state=tk.DISABLED)

    def _create_chat_part_card(self, p: dict) -> tk.Frame:
        is_sup = bool(p.get("is_supplier"))
        accent = "#7C3AED" if is_sup else "#1565C0"
        bg_card = "#F5F3FF" if is_sup else "#F8FAFC"
        border_col = "#DDD6FE" if is_sup else "#CBD5E1"

        outer = tk.Frame(
            self.chat_text,
            bg=bg_card,
            highlightbackground=border_col,
            highlightthickness=1,
            width=660,
        )
        bar = tk.Frame(outer, bg=accent, width=5)
        bar.pack(side=tk.LEFT, fill=tk.Y)

        body = tk.Frame(outer, bg=bg_card, padx=10, pady=7)
        body.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        top_row = tk.Frame(body, bg=bg_card)
        top_row.pack(fill=tk.X)

        tk.Label(
            top_row,
            text=p.get("name", ""),
            font=("Segoe UI", 10, "bold"),
            fg="#0F172A",
            bg=bg_card,
            anchor="w",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        price = float(p.get("price") or 0.0)
        price_txt = f"${price:.2f}" if price > 0 else "Consultar"
        tk.Label(
            top_row,
            text=price_txt,
            font=("Segoe UI", 10, "bold"),
            fg=accent,
            bg=bg_card,
            padx=6,
        ).pack(side=tk.RIGHT)

        mid_row = tk.Frame(body, bg=bg_card)
        mid_row.pack(fill=tk.X, pady=(2, 2))

        if is_sup:
            sup_name = p.get("supplier_name") or p.get("brand") or "Proveedor"
            exist = (p.get("supplier_exist") or "").strip()
            badge_txt = f"PROVEEDOR · {sup_name}" + (f" · Disp: {exist}" if exist else " · Por encargo")
            badge_bg, badge_fg = "#EDE9FE", "#6D28D9"
        else:
            in_stock = int(p.get("stock") or 0) > 0
            badge_txt = f"En stock: {p['stock']}" if in_stock else "AGOTADO"
            badge_bg = "#DCFCE7" if in_stock else "#FEE2E2"
            badge_fg = "#15803D" if in_stock else "#B91C1C"

        tk.Label(
            mid_row,
            text=badge_txt,
            font=("Segoe UI", 8, "bold"),
            fg=badge_fg,
            bg=badge_bg,
            padx=6,
            pady=2,
        ).pack(side=tk.LEFT)

        sub_parts = []
        if is_sup:
            if p.get("sku") and p.get("sku") != "PROVEEDOR":
                sub_parts.append(f"Cód: {p['sku']}")
            if p.get("brand") and p.get("brand") != p.get("supplier_name"):
                sub_parts.append(f"Marca: {p['brand']}")
            if p.get("contact"):
                sub_parts.append(f"Tel: {p['contact']}")
        else:
            sub_parts.append(f"Código Valery: {p.get('sku', '')}")
            if p.get("brand"):
                sub_parts.append(f"Marca: {p['brand']}")
            if p.get("shelf") or p.get("shelf_code"):
                sh = f"Estantería {p.get('shelf') or '?'}"
                if p.get("shelf_code"):
                    sh += f" ({p['shelf_code']})"
                sub_parts.append(sh)

        if sub_parts:
            tk.Label(
                mid_row,
                text="  ·  " + " | ".join(sub_parts),
                font=("Segoe UI", 9),
                fg="#475569",
                bg=bg_card,
                anchor="w",
            ).pack(side=tk.LEFT, padx=(4, 0))

        return outer

    def _create_chat_client_card(self, c: dict[str, Any]) -> tk.Frame:
        has_credit = bool(c.get("has_credit"))
        bg = "#F5F3FF"
        border = "#C4B5FD"
        outer = tk.Frame(
            self.chat_text,
            bg=bg,
            highlightbackground=border,
            highlightthickness=1,
            padx=10,
            pady=7,
        )
        top = tk.Frame(outer, bg=bg)
        top.pack(fill=tk.X)
        tk.Label(
            top,
            text="CLIENTE",
            font=("Segoe UI", 8, "bold"),
            fg="white",
            bg="#7C3AED",
            padx=6,
            pady=1,
        ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Label(
            top,
            text=c.get("name", ""),
            font=("Segoe UI", 9, "bold"),
            fg="#0F172A",
            bg=bg,
            wraplength=360,
            justify=tk.LEFT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            top,
            text="CRÉDITO: SÍ" if has_credit else "CONTADO",
            font=("Segoe UI", 8, "bold"),
            fg="#15803D" if has_credit else "#64748B",
            bg="#DCFCE7" if has_credit else "#E2E8F0",
            padx=6,
            pady=1,
        ).pack(side=tk.RIGHT, padx=(6, 0))

        mid = tk.Frame(outer, bg=bg)
        mid.pack(fill=tk.X, pady=(4, 2))
        bal = float(c.get("balance") or 0.0)
        bal_date = c.get("balance_updated_at") or ("Valery" if bal > 0 else "")
        debt_txt = f"Deuda: ${bal:.2f}" + (f" ({bal_date})" if bal_date else "")
        tk.Label(
            mid,
            text=debt_txt,
            font=("Segoe UI", 9, "bold"),
            fg="#B91C1C" if bal > 0 else "#15803D",
            bg=bg,
        ).pack(side=tk.LEFT)

        extra = []
        if float(c.get("credit_limit") or 0.0) > 0:
            extra.append(f"Límite ${float(c['credit_limit']):.2f}")
        if int(c.get("credit_days") or 0) > 0:
            extra.append(f"{int(c['credit_days'])} días")
        if extra:
            tk.Label(
                mid,
                text="  ·  " + " · ".join(extra),
                font=("Segoe UI", 8),
                fg="#475569",
                bg=bg,
            ).pack(side=tk.LEFT)

        meta = []
        if c.get("rif"):
            meta.append(f"RIF/CI: {c['rif']}")
        if c.get("phone"):
            meta.append(f"Tel: {c['phone']}")
        if c.get("address"):
            meta.append(c["address"])
        if meta:
            tk.Label(
                outer,
                text=" · ".join(meta),
                font=("Segoe UI", 8),
                fg="#475569",
                bg=bg,
                wraplength=460,
                justify=tk.LEFT,
            ).pack(anchor="w")

        tk.Button(
            outer,
            text="Ver notas / sumar a deuda",
            command=lambda code=c["code"]: self._open_client_notes_dialog(client_code=code),
            bg="#7C3AED",
            fg="white",
            relief=tk.FLAT,
            padx=8,
            pady=3,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        ).pack(anchor="e", pady=(4, 0))
        return outer

    def _append_bot_message(
        self,
        text: str,
        parts: list[dict] | None = None,
        clients: list[dict] | None = None,
    ) -> None:
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.insert(tk.END, "Empleado IA: ", "bot_label")
        self.chat_text.insert(tk.END, f"{text}\n")
        if clients:
            for c in clients:
                card = self._create_chat_client_card(c)
                self.chat_text.insert(tk.END, "  ")
                self.chat_text.window_create(tk.END, window=card, pady=3)
                self.chat_text.insert(tk.END, "\n")
        if parts:
            for p in parts:
                card = self._create_chat_part_card(p)
                self.chat_text.insert(tk.END, "  ")
                self.chat_text.window_create(tk.END, window=card, pady=3)
                self.chat_text.insert(tk.END, "\n")
        self.chat_text.insert(tk.END, "\n")
        self.chat_text.see(tk.END)
        self.chat_text.configure(state=tk.DISABLED)

    def _send_chat(self, override_text: str | None = None) -> None:
        if self._sending_chat:
            return
        text = (override_text if override_text is not None else self.chat_input.get()).strip()
        if not text:
            return
        if override_text is None:
            self.chat_input.set("")

        self._sending_chat = True
        self.send_btn.configure(state=tk.DISABLED, text="...")
        self._append_user_message(text)

        def worker() -> None:
            try:
                parts = database.search_parts(text, limit=3)
                reply, mode, final_parts, final_clients = asyncio.run(
                    ai_employee.generate_employee_reply("pc-desktop", text, parts)
                )
            except Exception as exc:
                final_parts = []
                final_clients = []
                mode = "error"
                reply = f"Ocurrió un error al consultar el inventario: {exc}"

            def done() -> None:
                self._append_bot_message(reply, final_parts, final_clients)
                if mode == "training":
                    self.refresh_inventory()
                    self.refresh_knowledge()
                self._sending_chat = False
                self.send_btn.configure(state=tk.NORMAL, text="Enviar")

            self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _clear_chat(self) -> None:
        ai_employee.reset_session("pc-desktop")
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.delete("1.0", tk.END)
        self.chat_text.configure(state=tk.DISABLED)
        self._append_bot_message("Conversación reiniciada. ¿Qué repuesto de camión necesitas buscar?")

    def refresh_inventory(self) -> None:
        query = self.search_var.get().strip()
        parts = database.search_parts(query, limit=40) if query else database.list_parts()[:300]
        for row in self.tree.get_children():
            self.tree.delete(row)
        for p in parts:
            self.tree.insert(
                "",
                tk.END,
                iid=p["sku"],
                values=(
                    p["sku"],
                    p["name"],
                    p["brand"],
                    f"${p['price']:.2f}",
                    p["stock"],
                    p.get("shelf", ""),
                    p["compatible_models"],
                ),
            )

    def _poll_status(self) -> None:
        def worker() -> None:
            ips = get_local_ipv4_addresses()
            urls = "  |  ".join(f"http://{ip}:{API_PORT}" for ip in ips)
            server_ok = False
            ollama_ok = False
            model = ""
            total = database.count_parts()
            try:
                r = httpx.get(f"http://127.0.0.1:{API_PORT}/health", timeout=4.0)
                if r.status_code == 200:
                    data = r.json()
                    server_ok = data.get("status") == "ok"
                    ollama_ok = bool(data.get("ollama_connected"))
                    model = str(data.get("ollama_model", ""))
                    total = int(data.get("total_parts", total))
            except Exception:
                server_ok = False

            def update_ui() -> None:
                if server_ok:
                    self.status_badge.configure(text="● SERVIDOR ACTIVO", fg="#15803D", bg="#DCFCE7")
                    sub = (
                        f"IA lista ({model}) · {total} piezas en inventario"
                        if ollama_ok
                        else f"Modo inventario directo (Ollama apagado) · {total} piezas"
                    )
                else:
                    self.status_badge.configure(text="● SIN PUERTO 8000", fg="#B91C1C", bg="#FEE2E2")
                    sub = self.server_thread.error or "Iniciando servidor en puerto 8000..."
                self.subtitle_var.set(sub)
                if self.tunnel.public_url:
                    self.ip_var.set(f"Enlace Internet (4G/Cualquier router): {self.tunnel.public_url}  |  Local: {urls}")
                else:
                    self.ip_var.set(f"Direcciones locales detectadas: {urls}")

            self.root.after(0, update_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _configure_firewall(self) -> None:
        ps_cmd = (
            f'New-NetFirewallRule -DisplayName "RobotParts API {API_PORT}" '
            f'-Direction Inbound -Protocol TCP -LocalPort {API_PORT} -Action Allow -ErrorAction SilentlyContinue; '
            f'New-NetFirewallRule -DisplayName "RobotParts Discovery {DISCOVERY_PORT}" '
            f'-Direction Inbound -Protocol UDP -LocalPort {DISCOVERY_PORT} -Action Allow -ErrorAction SilentlyContinue'
        )
        try:
            ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                "powershell.exe",
                f'-NoProfile -ExecutionPolicy Bypass -Command "{ps_cmd}"',
                None,
                0,
            )
            messagebox.showinfo(
                "Firewall",
                "Se solicitó permiso de Windows para habilitar los puertos 8000 (TCP) y 8001 (UDP).",
            )
        except Exception as exc:
            messagebox.showerror("Error", f"No se pudo abrir la configuración del Firewall: {exc}")

    def _play_edit_sound(self) -> None:
        def _beep() -> None:
            try:
                import winsound
                winsound.Beep(880, 85)
                winsound.Beep(1175, 130)
            except Exception:
                try:
                    self.root.bell()
                except Exception:
                    pass
        threading.Thread(target=_beep, daemon=True).start()

    def _open_edit_dialog(self) -> None:
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Editar pieza", "Selecciona primero una pieza de la lista.")
            return
        sku = selected[0]
        part = database.get_part_by_sku(sku)
        if not part:
            return

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Editar {sku}")
        dlg.geometry("430x310")
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()

        frame = tk.Frame(dlg, padx=18, pady=16)
        frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(frame, text=part["name"], font=("Segoe UI", 11, "bold"), wraplength=370).pack(anchor="w")
        tk.Label(frame, text=f"Código Valery: {sku} · {part['brand']}", fg="#475569").pack(anchor="w", pady=(0, 12))

        price_var = tk.StringVar(value=f"{part['price']:.2f}")
        stock_var = tk.StringVar(value=str(part["stock"]))
        oem_var = tk.StringVar(value=part.get("oem_ref", ""))
        shelf_var = tk.StringVar(value=part.get("shelf", ""))

        for label, var in [
            ("Precio ($):", price_var),
            ("Cantidad / Stock:", stock_var),
            ("Códigos alternos:", oem_var),
            ("Estantería (1-27):", shelf_var),
        ]:
            row = tk.Frame(frame)
            row.pack(fill=tk.X, pady=5)
            tk.Label(row, text=label, width=18, anchor="w").pack(side=tk.LEFT)
            ttk.Entry(row, textvariable=var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        def save() -> None:
            try:
                price = float(price_var.get().replace(",", "."))
                stock = int(stock_var.get())
            except ValueError:
                messagebox.showerror("Dato inválido", "Ingresa un precio y cantidad numéricos válidos.", parent=dlg)
                return
            database.update_part(
                sku,
                {
                    "price": price,
                    "stock": stock,
                    "oem_ref": oem_var.get().strip(),
                    "shelf": shelf_var.get().strip(),
                },
            )
            self._play_edit_sound()
            self.refresh_inventory()
            dlg.destroy()

        tk.Button(
            frame,
            text="Guardar cambios",
            command=save,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=16,
            pady=8,
            font=("Segoe UI", 10, "bold"),
        ).pack(pady=(16, 0))

    def _open_add_dialog(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Agregar repuesto de camión")
        dlg.geometry("470x560")
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()

        frame = tk.Frame(dlg, padx=18, pady=14)
        frame.pack(fill=tk.BOTH, expand=True)

        fields = [
            ("Código Valery:", "sku", ""),
            ("Referencia OEM:", "oem_ref", ""),
            ("Nombre de la pieza:", "name", ""),
            ("Categoría:", "category", "Repuestos Pesados"),
            ("Marca:", "brand", ""),
            ("Camiones/modelos:", "compatible_models", ""),
            ("Precio ($):", "price", "0.00"),
            ("Cantidad / Stock:", "stock", "1"),
            ("Estantería (1-27):", "shelf", ""),
        ]
        vars_map: dict[str, tk.StringVar] = {}
        for label, key, default in fields:
            row = tk.Frame(frame)
            row.pack(fill=tk.X, pady=4)
            tk.Label(row, text=label, width=18, anchor="w").pack(side=tk.LEFT)
            var = tk.StringVar(value=default)
            vars_map[key] = var
            ttk.Entry(row, textvariable=var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        def save_new() -> None:
            sku = vars_map["sku"].get().strip().upper()
            name = vars_map["name"].get().strip()
            if not sku or not name:
                messagebox.showerror("Faltan datos", "Código Valery y Nombre son obligatorios.", parent=dlg)
                return
            try:
                price = float(vars_map["price"].get().replace(",", "."))
                stock = int(vars_map["stock"].get())
            except ValueError:
                messagebox.showerror("Dato inválido", "Precio y Stock deben ser números.", parent=dlg)
                return
            if database.get_part_by_sku(sku):
                messagebox.showerror("Duplicado", f"El código Valery {sku} ya existe.", parent=dlg)
                return
            database.create_part(
                {
                    "sku": sku,
                    "oem_ref": vars_map["oem_ref"].get().strip(),
                    "name": name,
                    "category": vars_map["category"].get().strip() or "General",
                    "brand": vars_map["brand"].get().strip() or "Genérico",
                    "compatible_models": vars_map["compatible_models"].get().strip(),
                    "price": price,
                    "stock": stock,
                    "location": "",
                    "description": "",
                }
            )
            database.update_part(
                sku,
                {
                    "shelf": vars_map["shelf"].get().strip(),
                },
            )
            self._play_edit_sound()
            self.refresh_inventory()
            dlg.destroy()

        tk.Button(
            frame,
            text="Agregar al inventario",
            command=save_new,
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            padx=16,
            pady=8,
            font=("Segoe UI", 10, "bold"),
        ).pack(pady=(14, 0))

    def _toggle_tunnel(self) -> None:
        if self.tunnel.is_running and self.tunnel.public_url:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.tunnel.public_url)
            messagebox.showinfo(
                "Enlace Internet activo (copiado)",
                f"Enlace copiado al portapapeles:\n\n{self.tunnel.public_url}\n\n"
                "Pégalo en Ajustes (⚙️) de la app del teléfono y funcionará en cualquier router, "
                "con ProtonVPN activo o incluso usando datos móviles 4G.",
                parent=self.root,
            )
            return

        self.tunnel_btn.configure(state=tk.DISABLED, text="Creando enlace Internet...")

        def on_url(url: str) -> None:
            def ui() -> None:
                self.tunnel_btn.configure(
                    state=tk.NORMAL,
                    text="Copiar Enlace Internet",
                    bg="#15803D",
                )
                self.root.clipboard_clear()
                self.root.clipboard_append(url)
                self.ip_var.set(f"Enlace Internet (4G/Cualquier router): {url}")
                messagebox.showinfo(
                    "Enlace Internet listo",
                    f"¡Listo! Tu enlace seguro es:\n\n{url}\n\n"
                    "Ya fue copiado al portapapeles. Pégalo en Ajustes (⚙️) de la app del teléfono "
                    "y funcionará desde cualquier router o datos móviles 4G.",
                    parent=self.root,
                )

            self.root.after(0, ui)

        def on_err(msg: str) -> None:
            def ui() -> None:
                self.tunnel_btn.configure(
                    state=tk.NORMAL,
                    text="Activar Enlace Internet (4G / Cualquier router)",
                    bg="#7C3AED",
                )
                messagebox.showerror("Error de enlace Internet", msg, parent=self.root)

            self.root.after(0, ui)

        self.tunnel.start(on_url=on_url, on_error=on_err)

    def _on_close(self) -> None:
        self.tunnel.stop()
        self.server_thread.stop()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    RobotPartsPCApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()


