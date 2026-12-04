from __future__ import annotations

import csv
import io
import json
import re
import shutil
import sqlite3
import threading
import unicodedata
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import database
import slang_glossary
import text_extractor

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SUPPLIERS_DIR = PROJECT_ROOT / "datos" / "proveedores"

_sync_lock = threading.Lock()
_cache_rows: list[dict[str, Any]] | None = None
_last_folder_sig: tuple[tuple[str, int, int], ...] | None = None
EXCEL_PARSER_VERSION = "p3"
TEXT_PARSER_VERSION = "t4"

CODE_HINTS = (
    "codigo", "cod", "sku", "req", "sap", "referencia", "ref", "codigomaterial",
    "codigodeproducto", "codigodefabrica", "codart", "partno", "parte",
)
NAME_HINTS = (
    "descripcion", "articulo", "nombre", "producto", "detalle", "mercancia",
    "campo1", "repuesto", "pieza",
)
PRICE_ALIASES = (
    "pvp", "precio", "contado", "pu", "mayor", "punit", "pvm", "unit", "valor", "costo", "venta", "monto", "price",
)
PRICE_HINTS = ("pvp", "precio", "contado", "pu", "pvm", "punit", "mayor")
EXIST_ALIASES = ("exist", "existencia", "existencias", "total", "disp", "disponible", "stock", "cant")
EXTRA_CODE_ALIASES = (
    "referencia", "ref", "ref2", "codigofabrica", "codigodefabrica", "oe", "op", "ep", "sap",
    "codigooem", "oem", "codorig", "codmack", "codnat",
)


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    without = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s\-/\.]", " ", without).strip()


def _norm_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _norm(name))


def _col_matches(col: str, alias: str) -> bool:
    if len(alias) <= 3:
        return col == alias
    return col == alias or alias in col


def _parse_price(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return max(0.0, float(val))
    txt = re.sub(r"[^\d.,]", "", str(val).strip())
    if not txt:
        return 0.0
    if "," in txt and "." in txt:
        txt = txt.replace(".", "").replace(",", ".") if txt.rfind(",") > txt.rfind(".") else txt.replace(",", "")
    elif "," in txt:
        parts = txt.split(",")
        txt = txt.replace(",", ".") if len(parts[-1]) <= 2 else txt.replace(",", "")
    try:
        return max(0.0, float(txt))
    except ValueError:
        return 0.0


def _cell_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def init_suppliers_table() -> None:
    SUPPLIERS_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database.DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS supplier_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                supplier_name TEXT NOT NULL,
                code TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL,
                brand TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL DEFAULT 0,
                contact TEXT NOT NULL DEFAULT '',
                source_file TEXT NOT NULL DEFAULT ''
            )
            """
        )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(supplier_items)").fetchall()}
        if "exist" not in cols:
            conn.execute("ALTER TABLE supplier_items ADD COLUMN exist TEXT NOT NULL DEFAULT ''")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS supplier_files (file TEXT PRIMARY KEY, sig TEXT NOT NULL)"
        )
        conn.commit()


def _find_header(rows: list[list[Any]]) -> tuple[int, dict[str, int] | None] | None:
    """Returns (header_row_index, forced_columns_or_None)."""
    for idx, row in enumerate(rows[:80]):
        cells = [_norm_col(_cell_text(c)) for c in row]
        non_empty = [c for c in cells if c]
        if len(non_empty) < 3:
            continue
        has_code = any(_col_matches(c, h) for c in non_empty for h in CODE_HINTS)
        has_name = any(_col_matches(c, h) for c in non_empty for h in NAME_HINTS)
        if has_code and has_name:
            return idx, None

    # Fallback for lists whose name column has no title (e.g. [LINEA, <blank>, PRECIO, APLICACION])
    for idx, row in enumerate(rows[:80]):
        cells = [_norm_col(_cell_text(c)) for c in row]
        non_empty = [c for c in cells if c]
        if len(non_empty) < 3:
            continue
        price_i = next(
            (i for i, c in enumerate(cells) if c and any(_col_matches(c, h) for h in PRICE_HINTS)),
            None,
        )
        if price_i is None or price_i < 2:
            continue
        name_i = next((i for i in range(1, price_i) if not cells[i]), 1)
        forced: dict[str, int] = {"code": 0, "name": name_i, "price": price_i}
        for i, c in enumerate(cells):
            if c and _col_matches(c, "marca"):
                forced["brand"] = i
            if c and _col_matches(c, "aplicacion"):
                forced["app"] = i
        return idx, forced
    return None


def _find_contact(rows: list[list[Any]]) -> str:
    pattern = re.compile(r"(?<!\d)(?:\+?58[ \-]?)?(?:0?4\d{2}|0?2\d{2})[ \-]?\d{7}(?!\d)")
    for row in rows[:12]:
        for c in row:
            m = pattern.search(_cell_text(c))
            if m:
                return m.group(0)[:30]
    return ""


def _map_rows(
    header: list[str],
    data_rows: list[list[Any]],
    supplier: str,
    contact: str,
    source_file: str,
    forced: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    cols = [_norm_col(h) for h in header]

    def first_idx(aliases: tuple[str, ...]) -> int | None:
        for alias in aliases:
            for i, c in enumerate(cols):
                if c and _col_matches(c, alias):
                    return i
        return None

    i_code = first_idx(("codigomaterial", "codigodeproducto", "codigo", "cod", "sku", "req", "sap", "codart", "partno", "parte"))
    if i_code is None:
        i_code = first_idx(("referencia", "ref"))
    i_name = first_idx(("descripcion", "articulo", "nombre", "producto", "detalle", "mercancia", "repuesto", "pieza", "campo1"))
    i_name2 = first_idx(("campo2", "informacionadicional"))
    i_brand = first_idx(("marca", "brand", "fabricante"))
    i_price = first_idx(PRICE_ALIASES)
    i_exist = first_idx(EXIST_ALIASES)
    i_app: int | None = None
    if forced:
        i_code = forced.get("code", i_code)
        i_name = forced.get("name", i_name)
        i_price = forced.get("price", i_price)
        i_brand = forced.get("brand", i_brand)
        i_app = forced.get("app")
        i_exist = None
    extra_idx = [
        i for alias in EXTRA_CODE_ALIASES for i, c in enumerate(cols)
        if c and _col_matches(c, alias) and i != i_code
    ]

    out: list[dict[str, Any]] = []
    header_norm_set = {c for c in cols if c}
    for row in data_rows:
        def g(i: int | None) -> str:
            if i is None or i >= len(row):
                return ""
            return _cell_text(row[i])

        # Skip repeated header rows on later pages of multi-page PDFs/docs
        row_norm_set = {_norm_col(_cell_text(c)) for c in row if _cell_text(c)}
        if header_norm_set and len(row_norm_set) >= 2 and row_norm_set == header_norm_set:
            continue

        raw_name = g(i_name)
        name = re.sub(r"\s+", " ", raw_name).strip()
        if i_name2 is not None and g(i_name2):
            name = f"{name} {re.sub(r'\\s+', ' ', g(i_name2)).strip()}".strip()
        if i_app is not None and g(i_app):
            name = f"{name} ({re.sub(r'\\s+', ' ', g(i_app)).strip()})".strip()
        raw_code = g(i_code)
        if not name and not raw_code:
            continue
        if forced and raw_code.upper().startswith("GRUPO"):
            continue
        if not name:
            name = re.sub(r"\s+", " ", raw_code).strip()

        codes: list[str] = []
        for raw_c in [raw_code] + [g(i) for i in extra_idx]:
            if not raw_c:
                continue
            for part in re.split(r"[\r\n]+", raw_c):
                p_clean = re.sub(r"\s+", " ", part).strip()
                if p_clean and p_clean not in codes:
                    codes.append(p_clean)
        out.append(
            {
                "supplier_name": supplier[:100],
                "code": " / ".join(codes).upper()[:150],
                "name": name[:200],
                "brand": re.sub(r"\s+", " ", g(i_brand)).strip()[:80],
                "price": round(_parse_price(row[i_price]) if (i_price is not None and i_price < len(row)) else 0.0, 2),
                "contact": contact,
                "source_file": source_file,
                "exist": re.sub(r"\s+", " ", g(i_exist)).strip()[:20],
            }
        )
    return out


def _read_excel_items(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    import openpyxl

    items: list[dict[str, Any]] = []
    skipped: list[str] = []
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            all_rows = [list(r) for r in ws.iter_rows(values_only=True)]
            found = _find_header(all_rows)
            if found is None:
                skipped.append(ws.title.strip())
                continue
            h_idx, forced = found
            header = [_cell_text(c) for c in all_rows[h_idx]]
            supplier = re.sub(r"\s+", " ", ws.title).strip().title()
            contact = _find_contact(all_rows[:h_idx + 1])
            items.extend(_map_rows(header, all_rows[h_idx + 1:], supplier, contact, path.name, forced))
    finally:
        wb.close()
    return items, skipped


def _read_xls_items(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    import xlrd

    items: list[dict[str, Any]] = []
    skipped: list[str] = []
    wb = xlrd.open_workbook(str(path))
    for sheet in wb.sheets():
        all_rows = [sheet.row_values(r) for r in range(sheet.nrows)]
        found = _find_header(all_rows)
        if found is None:
            skipped.append(sheet.name.strip())
            continue
        h_idx, forced = found
        header = [_cell_text(c) for c in all_rows[h_idx]]
        supplier = re.sub(r"\s+", " ", sheet.name).strip().title()
        contact = _find_contact(all_rows[:h_idx + 1])
        items.extend(_map_rows(header, all_rows[h_idx + 1:], supplier, contact, path.name, forced))
    return items, skipped


def _decode_text(raw: bytes) -> str:
    return text_extractor.decode_bytes(raw)


def _is_text_file(path: Path) -> bool:
    return text_extractor.is_readable_text_or_document(path, include_excel=False)


def _supplier_label_from_path(path: Path) -> str:
    stem = re.sub(r"[_\-]+", " ", path.stem).strip()
    try:
        rel_parent = path.parent.relative_to(SUPPLIERS_DIR)
        if str(rel_parent) not in ("", "."):
            parent_lbl = re.sub(r"[_\-]+", " ", " ".join(rel_parent.parts)).strip()
            if parent_lbl:
                return f"{parent_lbl} - {stem}".title()[:100]
    except ValueError:
        pass
    return (stem or path.name).title()[:100]


def _extract_dicts_from_json(text: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            for v in data.values():
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    return v
    except Exception:
        pass
    # Try JSON Lines (.jsonl)
    out: list[dict[str, Any]] = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                out.append(obj)
        except Exception:
            continue
    return out


def _extract_dicts_from_xml(text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(text)
    except Exception:
        return []
    records: list[dict[str, Any]] = []
    for elem in root.iter():
        children = list(elem)
        if len(children) >= 2 and all(len(list(c)) == 0 for c in children):
            row = {c.tag.split("}")[-1]: (c.text or "").strip() for c in children}
            if any(row.values()):
                records.append(row)
    return records


def _map_dicts_to_items(
    records: list[dict[str, Any]],
    supplier: str,
    contact: str,
    source_file: str,
) -> list[dict[str, Any]]:
    if not records:
        return []
    keys: list[str] = []
    for rec in records[:25]:
        for k in rec.keys():
            ks = str(k)
            if ks not in keys:
                keys.append(ks)
    rows = [[rec.get(k, "") for k in keys] for rec in records]
    mapped = _map_rows(keys, rows, supplier, contact, source_file, forced=None)
    if mapped:
        return mapped
    # Fallback: concatenate all values per record
    out: list[dict[str, Any]] = []
    for rec in records:
        joined = " | ".join(f"{v}" for v in rec.values() if str(v).strip())
        if joined:
            out.append(
                {
                    "supplier_name": supplier[:100],
                    "code": "",
                    "name": joined[:200],
                    "brand": "",
                    "price": 0.0,
                    "contact": contact,
                    "source_file": source_file,
                    "exist": "",
                }
            )
    return out


_PRICE_PATTERNS = (
    re.compile(r"(?:precio|pvp|valor|costo|contado)\s*[:=]?\s*(?:us\$|\$|usd|ref\.?)?\s*(\d{1,6}(?:[.,]\d{1,2})?)", re.IGNORECASE),
    re.compile(r"(?:us\$|\$|usd|ref\.?)\s*(\d{1,6}(?:[.,]\d{1,2})?)", re.IGNORECASE),
    re.compile(r"(?<![a-z0-9])(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:\$|usd|us\$|ref\.?)(?![a-z0-9])", re.IGNORECASE),
    re.compile(r"\s(\d{1,5}[.,]\d{2})\s*$"),
)
_EXIST_PATTERN = re.compile(
    r"(?:stock|disp(?:onible)?|exist(?:encia)?|cant(?:idad)?)\s*[:=]?\s*(\d{1,5})",
    re.IGNORECASE,
)
_PHONE_ONLY_PATTERN = re.compile(r"^(?:tel(?:efono)?|tlf|cel|whatsapp|ws|contacto)?\s*[:\-]?\s*(?:\+?58[\s\-]?)?0?\d{3}[\s\-]?\d{7}\s*$", re.IGNORECASE)
_CODE_TOKEN_PATTERN = re.compile(r"\b[A-Za-z0-9][A-Za-z0-9\-/\.]{2,22}\b")


def _looks_like_part_code(tok: str) -> bool:
    clean = tok.strip("-/.")
    if len(clean) < 4 or len(clean) > 22:
        return False
    if re.fullmatch(r"\d+[.,]\d{1,2}", clean):  # decimal measurement/price like 0.10 or 45.50
        return False
    if re.fullmatch(r"\d{1,2}/\d{1,2}", clean):  # fraction like 30/30 or 1/4
        return False
    has_digit = any(c.isdigit() for c in clean)
    has_alpha = any(c.isalpha() for c in clean)
    if has_alpha and has_digit:
        return True
    if clean.isdigit() and 5 <= len(clean) <= 14:
        return True
    return False


def _parse_headerless_delimited(
    rows: list[list[str]],
    supplier: str,
    contact: str,
    source_file: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        cells = [c.strip() for c in row if c.strip()]
        if not cells:
            continue
        code = ""
        price = 0.0
        brand = ""
        exist = ""
        name_parts: list[str] = []

        # Detect price from right to left
        price_idx = -1
        for i in range(len(cells) - 1, -1, -1):
            c = cells[i]
            if re.fullmatch(r"(?:us\$|\$|usd|ref\.?)?\s*\d{1,6}(?:[.,]\d{1,2})?\s*(?:\$|usd|us\$|ref\.?)?", c, re.IGNORECASE):
                val = _parse_price(c)
                if val > 0:
                    price = val
                    price_idx = i
                    break

        for i, c in enumerate(cells):
            if i == price_idx:
                continue
            if not code and i == 0 and " " not in c and _looks_like_part_code(c):
                code = c.upper()
                continue
            m_ex = _EXIST_PATTERN.search(c)
            if not exist and m_ex:
                exist = m_ex.group(1)
                continue
            name_parts.append(c)

        if len(name_parts) >= 2 and len(name_parts[-1]) <= 22 and not any(ch.isdigit() for ch in name_parts[-1]):
            # Short trailing alpha-only column is likely brand
            brand = name_parts.pop()

        name = " ".join(name_parts).strip()
        if not name and not code:
            continue
        if not name:
            name = code
        out.append(
            {
                "supplier_name": supplier[:100],
                "code": code[:150],
                "name": name[:200],
                "brand": brand[:80],
                "price": round(price, 2),
                "contact": contact,
                "source_file": source_file,
                "exist": exist[:20],
            }
        )
    return out


def _parse_freeform_text(
    lines: list[str],
    supplier: str,
    contact: str,
    source_file: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw_ln in lines:
        ln = re.sub(r"^[\-\*\•\►]+\s*", "", raw_ln.strip())
        ln = re.sub(r"^\d{1,4}[\.\)]\s+", "", ln).strip()
        if len(ln) < 3:
            continue
        if re.fullmatch(r"[\-=_\*#~]{3,}", ln):
            continue
        if _PHONE_ONLY_PATTERN.match(ln):
            continue

        work = ln
        price = 0.0
        for pat in _PRICE_PATTERNS:
            m = pat.search(work)
            if m:
                price = _parse_price(m.group(1))
                work = (work[:m.start()] + " " + work[m.end():]).strip()
                break

        exist = ""
        m_ex = _EXIST_PATTERN.search(work)
        if m_ex:
            exist = m_ex.group(1)
            work = (work[:m_ex.start()] + " " + work[m_ex.end():]).strip()

        codes: list[str] = []
        for m_tok in _CODE_TOKEN_PATTERN.finditer(work):
            tok = m_tok.group(0).strip("-/.")
            if _looks_like_part_code(tok):
                up = tok.upper()
                if up not in codes:
                    codes.append(up)

        clean_name = re.sub(r"\s+", " ", work).strip(" -|:,;")
        if not clean_name:
            clean_name = ln

        out.append(
            {
                "supplier_name": supplier[:100],
                "code": " / ".join(codes[:4])[:150],
                "name": clean_name[:200],
                "brand": "",
                "price": round(price, 2),
                "contact": contact,
                "source_file": source_file,
                "exist": exist[:20],
            }
        )
    return out


def _read_text_items(path: Path, source_file: str) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Reads ANY document or plain-text file format:
    PDF (structured tables + layout text), Word (.docx/.doc), RTF, ODT/ODS, PPTX, HTML,
    JSON, JSONL, XML, CSV/TSV/PSV (with or without headers), or free-form text (Notepad, WhatsApp, etc.).
    """
    supplier = _supplier_label_from_path(path)

    # 0. Structured tables first (PDF via pdfplumber, Word .docx, LibreOffice .odt/.ods, HTML)
    table_rows = text_extractor.extract_tables_from_file(path)
    if table_rows:
        found = _find_header(table_rows)
        if found is not None:
            h_idx, forced = found
            contact = _find_contact(table_rows[:h_idx + 1])
            hdr = [re.sub(r"\s+", " ", c).strip() for c in table_rows[h_idx]]
            items = _map_rows(hdr, table_rows[h_idx + 1:], supplier, contact, source_file, forced)
            if items:
                return items, []
        contact = _find_contact(table_rows[:8])
        items = _parse_headerless_delimited(
            [[re.sub(r"\s+", " ", c).strip() for c in r] for r in table_rows],
            supplier,
            contact,
            source_file,
        )
        if items:
            return items, []

    text = text_extractor.extract_text_from_file(path)
    stripped = text.strip()
    if not stripped:
        return [], [source_file]

    raw_lines = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith(("#", "//"))]
    contact = _find_contact([[ln] for ln in raw_lines[:15]])

    # 1. JSON / JSONL
    if path.suffix.lower() in (".json", ".jsonl") or stripped.startswith(("[", "{")):
        recs = _extract_dicts_from_json(stripped)
        if recs:
            return _map_dicts_to_items(recs, supplier, contact, source_file), []

    # 2. XML
    if path.suffix.lower() == ".xml" or stripped.startswith("<"):
        recs = _extract_dicts_from_xml(stripped)
        if recs:
            return _map_dicts_to_items(recs, supplier, contact, source_file), []

    if not raw_lines:
        return [], [source_file]

    # 3. Delimited text (with header or without header)
    sample_lines = raw_lines[:15]
    chosen_delim: str | None = None
    for cand in (";", "\t", "|", ","):
        counts = [ln.count(cand) for ln in sample_lines]
        if sum(1 for c in counts if c >= 1) >= max(2, int(len(sample_lines) * 0.6)):
            chosen_delim = cand
            break

    if chosen_delim is not None:
        rows = list(csv.reader(io.StringIO("\n".join(raw_lines)), delimiter=chosen_delim))
        found = _find_header(rows)
        if found is not None:
            h_idx, forced = found
            hdr_contact = _find_contact(rows[:h_idx + 1]) or contact
            items = _map_rows([c.strip() for c in rows[h_idx]], rows[h_idx + 1:], supplier, hdr_contact, source_file, forced)
            if items:
                return items, []
        # Delimited without header
        items = _parse_headerless_delimited(rows, supplier, contact, source_file)
        if items:
            return items, []

    # 3b. Multi-space aligned columns (very common in PDF layout tables and fixed-width .txt)
    ws_rows = [re.split(r"\s{2,}", ln.strip()) for ln in raw_lines]
    if sum(1 for r in ws_rows[:25] if len(r) >= 2) >= max(2, int(min(len(ws_rows), 25) * 0.5)):
        found = _find_header(ws_rows)
        if found is not None:
            h_idx, forced = found
            hdr_contact = _find_contact(ws_rows[:h_idx + 1]) or contact
            items = _map_rows([c.strip() for c in ws_rows[h_idx]], ws_rows[h_idx + 1:], supplier, hdr_contact, source_file, forced)
            if items:
                return items, []
        items = _parse_headerless_delimited(ws_rows, supplier, contact, source_file)
        if items:
            return items, []

    # 4. Free-form plain text (any format: WhatsApp lists, notes, markdown, raw lines)
    items = _parse_freeform_text(raw_lines, supplier, contact, source_file)
    return (items, []) if items else ([], [source_file])


def _folder_signature() -> tuple[tuple[str, int, int], ...]:
    SUPPLIERS_DIR.mkdir(parents=True, exist_ok=True)
    sig: list[tuple[str, int, int]] = []
    for p in sorted(SUPPLIERS_DIR.rglob("*")):
        if not p.is_file() or p.name.upper() == "LEEME.TXT" or p.name.startswith(("~$", ".")):
            continue
        try:
            st = p.stat()
            sig.append((p.relative_to(SUPPLIERS_DIR).as_posix(), int(st.st_mtime), st.st_size))
        except OSError:
            continue
    return tuple(sig)


def _ensure_synced() -> None:
    global _last_folder_sig
    sig = _folder_signature()
    if sig != _last_folder_sig:
        sync_suppliers_folder()


def sync_suppliers_folder() -> dict[str, Any]:
    """
    Scans datos/proveedores/ recursively for Excel (.xlsx/.xls) and ANY document/plain-text file
    (.pdf, .docx, .doc, .rtf, .odt, .html, .txt, .csv, .tsv, .md, .json, .xml, WhatsApp notes, etc.).
    Only re-reads files that are new or changed.
    """
    global _cache_rows, _last_folder_sig
    init_suppliers_table()
    with _sync_lock:
        current_sig = _folder_signature()
        files = sorted(
            p for p in SUPPLIERS_DIR.rglob("*")
            if text_extractor.is_readable_text_or_document(p, include_excel=True)
        )
        errors: list[str] = []
        skipped_sheets: list[str] = []
        reloaded = 0

        with sqlite3.connect(database.DB_PATH) as conn:
            known = {r[0]: r[1] for r in conn.execute("SELECT file, sig FROM supplier_files").fetchall()}
            rel_map = {p: p.relative_to(SUPPLIERS_DIR).as_posix() for p in files}
            current_names = set(rel_map.values())
            for gone in set(known) - current_names:
                conn.execute("DELETE FROM supplier_items WHERE source_file = ?", (gone,))
                conn.execute("DELETE FROM supplier_files WHERE file = ?", (gone,))
            conn.commit()

            for fpath in files:
                rel_name = rel_map[fpath]
                st = fpath.stat()
                ext = fpath.suffix.lower()
                ver = EXCEL_PARSER_VERSION if ext in text_extractor.EXCEL_EXTS else TEXT_PARSER_VERSION
                sig = f"{ver}-{int(st.st_mtime)}-{st.st_size}"
                if known.get(rel_name) == sig:
                    continue
                try:
                    if ext in (".xlsx", ".xlsm"):
                        items, skipped = _read_excel_items(fpath)
                        for it in items:
                            it["source_file"] = rel_name
                    elif ext == ".xls":
                        items, skipped = _read_xls_items(fpath)
                        for it in items:
                            it["source_file"] = rel_name
                    else:
                        items, skipped = _read_text_items(fpath, rel_name)
                except Exception as exc:
                    errors.append(f"{rel_name}: {exc}")
                    continue
                skipped_sheets.extend(skipped)
                conn.execute("DELETE FROM supplier_items WHERE source_file = ?", (rel_name,))
                if items:
                    conn.executemany(
                        """
                        INSERT INTO supplier_items (
                            supplier_name, code, name, brand, price, contact, source_file, exist
                        ) VALUES (
                            :supplier_name, :code, :name, :brand, :price, :contact, :source_file, :exist
                        )
                        """,
                        items,
                    )
                conn.execute(
                    "INSERT OR REPLACE INTO supplier_files (file, sig) VALUES (?, ?)",
                    (rel_name, sig),
                )
                conn.commit()
                reloaded += 1

            total_items = int(conn.execute("SELECT COUNT(*) FROM supplier_items").fetchone()[0])
            total_suppliers = int(
                conn.execute("SELECT COUNT(DISTINCT supplier_name) FROM supplier_items").fetchone()[0]
            )

        _cache_rows = None
        _last_folder_sig = current_sig

    return {
        "files_loaded": len(files),
        "files_reloaded": reloaded,
        "suppliers_count": total_suppliers,
        "items_count": total_items,
        "skipped_sheets": skipped_sheets,
        "errors": errors,
    }


def import_supplier_file(src_path: str | Path) -> dict[str, Any]:
    """
    Copies any supplier catalog file (PDF, Word, Excel, TXT, CSV, RTF, ODT, HTML, etc.)
    into datos/proveedores/, syncs immediately, and returns how many items were indexed from it.
    """
    src = Path(src_path)
    if not src.is_file():
        raise FileNotFoundError(f"No se encontró el archivo: {src}")
    SUPPLIERS_DIR.mkdir(parents=True, exist_ok=True)
    dest = SUPPLIERS_DIR / src.name
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    summary = sync_suppliers_folder()
    with sqlite3.connect(database.DB_PATH) as conn:
        file_items = int(
            conn.execute("SELECT COUNT(*) FROM supplier_items WHERE source_file = ?", (dest.name,)).fetchone()[0]
        )
    summary["file_name"] = dest.name
    summary["file_items_count"] = file_items
    return summary


def start_background_sync() -> None:
    threading.Thread(target=lambda: _safe_sync(), daemon=True).start()


def _safe_sync() -> None:
    try:
        sync_suppliers_folder()
    except Exception as exc:
        print(f"[Proveedores] Error al sincronizar: {exc!r}")


def list_supplier_items(limit: int = 300) -> list[dict[str, Any]]:
    _ensure_synced()
    init_suppliers_table()
    with sqlite3.connect(database.DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM supplier_items ORDER BY supplier_name, name LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def count_supplier_items() -> int:
    init_suppliers_table()
    with sqlite3.connect(database.DB_PATH) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM supplier_items").fetchone()[0])


def get_suppliers_summary(top_limit: int = 12) -> dict[str, Any]:
    _ensure_synced()
    init_suppliers_table()
    with sqlite3.connect(database.DB_PATH) as conn:
        total_items = int(conn.execute("SELECT COUNT(*) FROM supplier_items").fetchone()[0])
        total_suppliers = int(
            conn.execute("SELECT COUNT(DISTINCT supplier_name) FROM supplier_items").fetchone()[0]
        )
        top_rows = conn.execute(
            """
            SELECT supplier_name, COUNT(*) AS cnt, MAX(contact) AS contact
            FROM supplier_items
            GROUP BY supplier_name
            ORDER BY cnt DESC
            LIMIT ?
            """,
            (top_limit,),
        ).fetchall()
    return {
        "total_items": total_items,
        "total_suppliers": total_suppliers,
        "top_suppliers": [
            {"name": r[0], "count": int(r[1]), "contact": r[2] or ""}
            for r in top_rows
        ],
    }


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text))


def _compact_code(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text)


def _is_code_token(tok: str) -> bool:
    clean = _compact_code(tok)
    return len(clean) >= 4 and any(c.isdigit() for c in clean)


def _word_match_score(tok: str, words: set[str], exact_pts: int, prefix_pts: int) -> int:
    if tok in words:
        return exact_pts
    if len(tok) > 3 and tok.endswith("s") and tok[:-1] in words:
        return exact_pts - 1
    if len(tok) > 4 and tok.endswith("es") and tok[:-2] in words:
        return exact_pts - 1
    if len(tok) >= 3 and f"{tok}s" in words:
        return exact_pts - 1
    if len(tok) >= 4 and any(w.startswith(tok) for w in words):
        return prefix_pts
    return 0


def _phrase_in_text(phrase: str, padded_text: str, words: set[str]) -> bool:
    if " " in phrase:
        return f" {phrase} " in padded_text
    return _word_match_score(phrase, words, 1, 0) > 0


def _load_cache() -> list[dict[str, Any]]:
    global _cache_rows
    _ensure_synced()
    if _cache_rows is not None:
        return _cache_rows
    init_suppliers_table()
    with sqlite3.connect(database.DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute("SELECT * FROM supplier_items").fetchall()]
    for r in rows:
        real_codes: list[str] = []
        code_set: set[str] = set()
        for seg in r["code"].split(" / "):
            s = seg.strip()
            if not s or len(s) > 28:
                continue
            parts = s.split()
            if len(parts) <= 2:
                real_codes.append(s)
                cs = _compact_code(_norm(s))
                if cs:
                    code_set.add(cs)
                for p in parts:
                    cp = _compact_code(_norm(p))
                    if len(cp) >= 4 and any(ch.isdigit() for ch in cp):
                        code_set.add(cp)
        code_n = _norm(" ".join(real_codes))
        name_n = _norm(r["name"])
        brand_n = _norm(r["brand"])
        sup_n = _norm(r["supplier_name"])
        r["_code_n"] = code_n
        r["_code_set"] = code_set
        r["_code_words"] = _words(code_n)
        r["_name_pad"] = f" {name_n} "
        r["_name_w"] = _words(name_n)
        r["_brand_pad"] = f" {brand_n} "
        r["_brand_w"] = _words(brand_n)
        r["_sup_w"] = _words(sup_n)
    _cache_rows = rows
    return rows


def search_suppliers(query: str, limit: int = 4) -> list[dict[str, Any]]:
    """Precise search over supplier catalogs (datos/proveedores/) with word-boundary & AND-first matching."""
    norm_q = _norm(query)
    if not norm_q:
        return list_supplier_items(limit=limit)

    raw_tokens = list(dict.fromkeys(t for t in norm_q.split() if len(t) >= 2 and t not in database.STOP_WORDS))
    if not raw_tokens:
        return []

    token_syns = slang_glossary.expand_token_synonyms(query, raw_tokens)
    rows = _load_cache()

    exact_code_hits: list[tuple[int, dict[str, Any]]] = []
    direct_full_hits: list[tuple[int, dict[str, Any]]] = []
    slang_full_hits: list[tuple[int, dict[str, Any]]] = []
    partial_hits: list[tuple[int, dict[str, Any]]] = []
    n_tokens = len(raw_tokens)

    for item in rows:
        code_set = item["_code_set"]
        code_w = item["_code_words"]
        name_w = item["_name_w"]
        name_pad = item["_name_pad"]
        brand_w = item["_brand_w"]
        brand_pad = item["_brand_pad"]
        sup_w = item["_sup_w"]

        score = 0
        matched = 0
        direct_matched = 0
        is_exact_code = False

        for tok in raw_tokens:
            tok_pts = 0
            tok_compact = _compact_code(tok)
            if _is_code_token(tok):
                if tok_compact in code_set or tok in code_w:
                    tok_pts += 40
                    is_exact_code = True
                elif any(tok_compact in cs for cs in code_set if len(tok_compact) >= 5):
                    tok_pts += 22
            elif tok in code_w:
                tok_pts += 12

            tok_pts += _word_match_score(tok, name_w, exact_pts=10, prefix_pts=6)
            tok_pts += _word_match_score(tok, brand_w, exact_pts=5, prefix_pts=3)
            tok_pts += _word_match_score(tok, sup_w, exact_pts=4, prefix_pts=0)

            if tok_pts > 0:
                direct_matched += 1
            else:
                for syn in token_syns.get(tok, ()):
                    if _phrase_in_text(syn, name_pad, name_w):
                        tok_pts = 7
                        break
                    if _phrase_in_text(syn, brand_pad, brand_w):
                        tok_pts = 4
                        break

            if tok_pts > 0:
                score += tok_pts
                matched += 1

        if score == 0:
            continue

        if n_tokens > 1 and f" {norm_q} " in name_pad:
            score += 18
        if matched == n_tokens and n_tokens > 1:
            score += 12
        if item["exist"].strip().isdigit() and int(item["exist"].strip()) > 0:
            score += 3

        if is_exact_code:
            exact_code_hits.append((score, item))
        elif direct_matched == n_tokens:
            direct_full_hits.append((score, item))
        elif matched == n_tokens:
            slang_full_hits.append((score, item))
        elif n_tokens >= 3 and matched >= max(2, (n_tokens * 2) // 3):
            partial_hits.append((score, item))

    if exact_code_hits:
        seen_ids = {e[1]["id"] for e in exact_code_hits}
        candidates = exact_code_hits + [x for x in direct_full_hits if x[1]["id"] not in seen_ids]
    elif direct_full_hits:
        candidates = direct_full_hits
    elif slang_full_hits:
        candidates = slang_full_hits
    else:
        candidates = partial_hits

    if not candidates:
        return []

    candidates.sort(key=lambda x: (-x[0], x[1]["price"] if x[1]["price"] > 0 else 999999))

    # Prune weak tail results far below top score
    top_score = candidates[0][0]
    min_score = top_score * 0.60 if top_score >= 25 else 0

    out: list[dict[str, Any]] = []
    seen_suppliers: set[str] = set()
    # Prefer showing different suppliers so the owner can compare prices
    for sc, it in candidates:
        if sc < min_score:
            break
        if it["supplier_name"] in seen_suppliers:
            continue
        seen_suppliers.add(it["supplier_name"])
        clean = {k: v for k, v in it.items() if not k.startswith("_")}
        out.append(clean)
        if len(out) >= limit:
            break
    return out
