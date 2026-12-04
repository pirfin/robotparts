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
        self._build_ui()
        self.refresh_inventory()
        self.refresh_knowledge()
        self._sync_folders_silent()
        self._append_bot_message(
            "¡Hola! Soy tu compañero de mostrador en RobotParts Pesados. Podemos conversar sobre clientes, proveedores o cualquier detalle del inventario:\n"
            "• 'Un cliente me pide una estopera de cigüeñal para Iveco Tector, ¿qué le ofrezco?'\n"
            "• '¿Qué piezas tenemos contadas en el almacén?' o '¿Cuál proveedor tiene mejor precio para filtro de aceite Mack?'\n"
            "• 'Recuerda que abrimos de lunes a sábado de 8am a 6pm' / 'Cambia el precio de 4890832 a $25'"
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

        # Notebook tabs: Chat + Inventory + Suppliers + Memory
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=16, pady=(4, 14))

        chat_tab = tk.Frame(notebook, bg="#F4F6FA")
        inv_tab = tk.Frame(notebook, bg="#F4F6FA")
        sup_tab = tk.Frame(notebook, bg="#F4F6FA")
        mem_tab = tk.Frame(notebook, bg="#F4F6FA")
        notebook.add(chat_tab, text="  Chat con Empleado IA  ")
        notebook.add(inv_tab, text="  Inventario de Camiones  ")
        notebook.add(sup_tab, text="  Proveedores (Por Encargo)  ")
        notebook.add(mem_tab, text="  Memoria y Carpetas  ")

        self._build_chat_tab(chat_tab)
        self._build_inventory_tab(inv_tab)
        self._build_suppliers_tab(sup_tab)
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

        columns = ("sku", "name", "brand", "price", "stock", "shelf", "shelf_code", "shelf_name", "compatible")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        self.tree.heading("sku", text="Código Valery")
        self.tree.heading("name", text="Repuesto")
        self.tree.heading("brand", text="Marca")
        self.tree.heading("price", text="Precio")
        self.tree.heading("stock", text="Stock")
        self.tree.heading("shelf", text="Estantería")
        self.tree.heading("shelf_code", text="Código estante")
        self.tree.heading("shelf_name", text="Nombre en estante")
        self.tree.heading("compatible", text="Modelo / Compatibilidad")

        self.tree.column("sku", width=120, anchor="w")
        self.tree.column("name", width=230, anchor="w")
        self.tree.column("brand", width=90, anchor="w")
        self.tree.column("price", width=80, anchor="e")
        self.tree.column("stock", width=55, anchor="center")
        self.tree.column("shelf", width=80, anchor="center")
        self.tree.column("shelf_code", width=110, anchor="w")
        self.tree.column("shelf_name", width=150, anchor="w")
        self.tree.column("compatible", width=200, anchor="w")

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
                    messagebox.showinfo(
                        "Importación completada",
                        f"Formato detectado: {summary['format']}\n"
                        f"Piezas nuevas agregadas: {summary['created']}\n"
                        f"Piezas actualizadas: {summary['updated']}\n"
                        f"Filas omitidas: {summary['skipped']}",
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

    def _append_bot_message(self, text: str, parts: list[dict] | None = None) -> None:
        self.chat_text.configure(state=tk.NORMAL)
        self.chat_text.insert(tk.END, "Empleado IA: ", "bot_label")
        self.chat_text.insert(tk.END, f"{text}\n")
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
                reply, mode, final_parts = asyncio.run(
                    ai_employee.generate_employee_reply("pc-desktop", text, parts)
                )
            except Exception as exc:
                final_parts = []
                mode = "error"
                reply = f"Ocurrió un error al consultar el inventario: {exc}"

            def done() -> None:
                self._append_bot_message(reply, final_parts)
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
                    p.get("shelf_code", ""),
                    p.get("shelf_name", ""),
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
        dlg.geometry("430x390")
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()

        frame = tk.Frame(dlg, padx=18, pady=16)
        frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(frame, text=part["name"], font=("Segoe UI", 11, "bold"), wraplength=370).pack(anchor="w")
        tk.Label(frame, text=f"Código Valery: {sku} · {part['brand']}", fg="#475569").pack(anchor="w", pady=(0, 12))

        price_var = tk.StringVar(value=f"{part['price']:.2f}")
        stock_var = tk.StringVar(value=str(part["stock"]))
        shelf_var = tk.StringVar(value=part.get("shelf", ""))
        shelf_code_var = tk.StringVar(value=part.get("shelf_code", ""))
        shelf_name_var = tk.StringVar(value=part.get("shelf_name", ""))

        for label, var in [
            ("Precio ($):", price_var),
            ("Stock disponible:", stock_var),
            ("Estantería (1-27):", shelf_var),
            ("Código de estante:", shelf_code_var),
            ("Nombre en el estante:", shelf_name_var),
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
                messagebox.showerror("Dato inválido", "Ingresa un precio y stock numéricos válidos.", parent=dlg)
                return
            database.update_part(
                sku,
                {
                    "price": price,
                    "stock": stock,
                    "shelf": shelf_var.get().strip(),
                    "shelf_code": shelf_code_var.get().strip(),
                    "shelf_name": shelf_name_var.get().strip(),
                },
            )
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
            ("Stock inicial:", "stock", "1"),
            ("Estantería (1-27):", "shelf", ""),
            ("Código de estante:", "shelf_code", ""),
            ("Nombre en el estante:", "shelf_name", ""),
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
                    "shelf_code": vars_map["shelf_code"].get().strip(),
                    "shelf_name": vars_map["shelf_name"].get().strip(),
                },
            )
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


