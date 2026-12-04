from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from pathlib import Path

# Extensions that are definitely non-text binary media/executables/databases
NON_TEXT_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".tiff", ".svg",
    ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".avi", ".mkv", ".mov",
    ".zip", ".rar", ".7z", ".tar", ".gz",
    ".exe", ".dll", ".so", ".msi", ".apk", ".pyc", ".pyo",
    ".db", ".sqlite", ".sqlite3", ".gdk", ".gbk", ".fdb",
}

# Rich document formats we know how to extract character text from
DOCUMENT_EXTS = {
    ".pdf",
    ".docx", ".docm", ".doc",
    ".rtf",
    ".odt", ".ods", ".odp",
    ".pptx",
    ".html", ".htm",
}

EXCEL_EXTS = {".xlsx", ".xlsm", ".xls"}


def decode_bytes(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="ignore")


def is_readable_text_or_document(path: Path, include_excel: bool = False) -> bool:
    if not path.is_file():
        return False
    if path.name.upper() == "LEEME.TXT" or path.name.startswith(("~$", ".")):
        return False
    ext = path.suffix.lower()
    if ext in NON_TEXT_EXTS:
        return False
    if ext in EXCEL_EXTS:
        return include_excel
    if ext in DOCUMENT_EXTS:
        return True
    try:
        sample = path.read_bytes()[:8192]
    except OSError:
        return False
    if not sample:
        return False
    if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        return True
    if b"\x00" in sample:
        return False
    printable = sum(1 for b in sample if b in (9, 10, 13) or 32 <= b <= 126 or b >= 128)
    return (printable / len(sample)) >= 0.85


def _extract_pdf_tables(path: Path) -> list[list[str]]:
    """Extracts structured table rows across all pages of a PDF using pdfplumber."""
    try:
        import pdfplumber
    except ImportError:
        return []

    rows: list[list[str]] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables() or []
                for tbl in tables:
                    for row in tbl:
                        if not row:
                            continue
                        cleaned = [("" if c is None else str(c).strip()) for c in row]
                        if any(cleaned):
                            rows.append(cleaned)
    except Exception:
        return []
    return rows


def _extract_docx_tables(path: Path) -> list[list[str]]:
    rows: list[list[str]] = []
    try:
        with zipfile.ZipFile(path) as zf:
            if "word/document.xml" not in zf.namelist():
                return []
            root = ET.fromstring(zf.read("word/document.xml"))
            for tr in root.iter():
                if not tr.tag.endswith("}tr"):
                    continue
                cells: list[str] = []
                for tc in tr:
                    if not tc.tag.endswith("}tc"):
                        continue
                    p_texts = [
                        "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")).strip()
                        for p in tc.iter()
                        if p.tag.endswith("}p")
                    ]
                    cells.append("\n".join(pt for pt in p_texts if pt))
                if any(cells):
                    rows.append(cells)
    except Exception:
        return []
    return rows


def _extract_odf_tables(path: Path) -> list[list[str]]:
    rows: list[list[str]] = []
    try:
        with zipfile.ZipFile(path) as zf:
            if "content.xml" not in zf.namelist():
                return []
            root = ET.fromstring(zf.read("content.xml"))
            for elem in root.iter():
                if elem.tag.split("}")[-1] != "table-row":
                    continue
                cells: list[str] = []
                for cell in elem:
                    if cell.tag.split("}")[-1] in ("table-cell", "covered-table-cell"):
                        p_texts = [
                            "".join(p.itertext()).strip()
                            for p in cell
                            if p.tag.split("}")[-1] == "p"
                        ]
                        cells.append("\n".join(pt for pt in p_texts if pt))
                if any(cells):
                    rows.append(cells)
    except Exception:
        return []
    return rows


class _HTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._in_cell = False
        self._cur_row: list[str] = []
        self._cur_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "tr":
            self._cur_row = []
        elif t in ("td", "th"):
            self._in_cell = True
            self._cur_cell = []
        elif t == "br" and self._in_cell:
            self._cur_cell.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            self._in_cell = False
            self._cur_row.append(html.unescape("".join(self._cur_cell)).strip())
        elif t == "tr" and self._cur_row:
            if any(self._cur_row):
                self.rows.append(self._cur_row)
            self._cur_row = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cur_cell.append(data)


def _extract_html_tables(html_text: str) -> list[list[str]]:
    parser = _HTMLTableParser()
    parser.feed(html_text)
    return parser.rows


def extract_tables_from_file(path: Path) -> list[list[str]]:
    """
    Extracts structured table rows (preserving multi-line cells) from PDF, Word (.docx/.docm),
    LibreOffice (.odt/.ods), or HTML (.html/.htm). Returns [] if no tables are found.
    """
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_tables(path)
    if ext in (".docx", ".docm"):
        return _extract_docx_tables(path)
    if ext in (".odt", ".ods"):
        return _extract_odf_tables(path)
    if ext in (".html", ".htm"):
        return _extract_html_tables(decode_bytes(path.read_bytes()))
    return []


def _extract_pdf(path: Path) -> str:
    try:
        import pdfplumber

        pages: list[str] = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                txt = page.extract_text(layout=True) or page.extract_text() or ""
                if txt.strip():
                    pages.append(txt)
        if pages:
            return "\n".join(pages)
    except Exception:
        pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                pass
        pages = []
        for page in reader.pages:
            txt = ""
            try:
                txt = page.extract_text(extraction_mode="layout") or ""
            except Exception:
                txt = ""
            if not txt.strip():
                try:
                    txt = page.extract_text() or ""
                except Exception:
                    txt = ""
            if txt.strip():
                pages.append(txt)
        if pages:
            return "\n".join(pages)
    except Exception:
        pass

    try:
        import fitz  # PyMuPDF fallback if installed

        with fitz.open(str(path)) as doc:
            return "\n".join(page.get_text("text") for page in doc)
    except Exception:
        return ""


def _extract_docx(path: Path) -> str:
    """Extracts paragraphs AND tables from .docx/.docm using stdlib zipfile + XML."""
    lines: list[str] = []
    with zipfile.ZipFile(path) as zf:
        xml_names = [n for n in zf.namelist() if n == "word/document.xml" or re.match(r"word/(header|footer)\d*\.xml$", n)]
        for name in xml_names:
            try:
                root = ET.fromstring(zf.read(name))
            except Exception:
                continue
            body = root.find(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}body")
            container = body if body is not None else root
            for child in container:
                tag = child.tag.split("}")[-1]
                if tag == "p":
                    txt = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t")).strip()
                    if txt:
                        lines.append(txt)
                elif tag == "tbl":
                    for tr in child.iter():
                        if tr.tag.endswith("}tr"):
                            cells = []
                            for tc in tr:
                                if tc.tag.endswith("}tc"):
                                    cell_txt = " ".join(
                                        "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")).strip()
                                        for p in tc.iter()
                                        if p.tag.endswith("}p")
                                    ).strip()
                                    cells.append(cell_txt)
                            if any(cells):
                                lines.append("\t".join(cells))
    return "\n".join(lines)


def _extract_legacy_doc(path: Path) -> str:
    """Best-effort text extraction from legacy binary Word .doc files (no MS Word required)."""
    raw = path.read_bytes()
    # Some .doc files are actually RTF or HTML saved with .doc extension
    head = raw[:64].lstrip()
    if head.startswith(b"{\\rtf"):
        return _extract_rtf(decode_bytes(raw))
    if head.lower().startswith((b"<html", b"<!doctype", b"<?xml")):
        return _extract_html(decode_bytes(raw))

    # Extract UTF-16LE readable text runs (Word 97-2003 stores Unicode text as UTF-16LE)
    u16_chunks: list[str] = []
    for m in re.finditer(rb"(?:[\x20-\x7e\xa0-\xff]\x00|\r\x00|\n\x00|\t\x00){6,}", raw):
        try:
            s = m.group(0).decode("utf-16le", errors="ignore").replace("\r", "\n").strip()
            if len(s) >= 4 and not s.startswith(("Root Entry", "WordDocument", "Microsoft", "Normal.dot")):
                u16_chunks.append(s)
        except Exception:
            continue
    if u16_chunks:
        return "\n".join(u16_chunks)

    # Fallback to CP1252 printable runs
    ascii_chunks = [
        m.group(0).decode("cp1252", errors="ignore").strip()
        for m in re.finditer(rb"[\x20-\x7e\xa0-\xff\r\n\t]{8,}", raw)
    ]
    return "\n".join(c for c in ascii_chunks if len(c) >= 4)


def _extract_odf(path: Path) -> str:
    """Extracts paragraphs and table rows from LibreOffice .odt / .ods / .odp."""
    lines: list[str] = []
    with zipfile.ZipFile(path) as zf:
        if "content.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("content.xml"))
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag == "table-row":
                cells = []
                for cell in elem:
                    if cell.tag.split("}")[-1] in ("table-cell", "covered-table-cell"):
                        cell_txt = " ".join("".join(p.itertext()).strip() for p in cell if p.tag.split("}")[-1] == "p").strip()
                        cells.append(cell_txt)
                if any(cells):
                    lines.append("\t".join(cells))
            elif tag in ("p", "h"):
                # Skip paragraphs already inside a table-cell? Keep simple: check only top-level or non-table
                txt = "".join(elem.itertext()).strip()
                if txt:
                    lines.append(txt)
    # Deduplicate consecutive identical lines while preserving order
    dedup: list[str] = []
    seen_recent: set[str] = set()
    for ln in lines:
        if "\t" in ln:
            for part in ln.split("\t"):
                if part.strip():
                    seen_recent.add(part.strip())
            dedup.append(ln)
        elif ln not in seen_recent:
            dedup.append(ln)
    return "\n".join(dedup)


def _extract_pptx(path: Path) -> str:
    lines: list[str] = []
    with zipfile.ZipFile(path) as zf:
        slides = sorted(n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))
        for slide in slides:
            try:
                root = ET.fromstring(zf.read(slide))
            except Exception:
                continue
            for p in root.iter():
                if p.tag.endswith("}p"):
                    txt = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")).strip()
                    if txt:
                        lines.append(txt)
    return "\n".join(lines)


def _extract_rtf(rtf_text: str) -> str:
    """Pure-Python RTF to plain text converter."""
    # Remove header/metadata groups like fonttbl, colortbl, stylesheet, info, pict
    skip_destinations = {
        "fonttbl", "colortbl", "stylesheet", "info", "pict", "object",
        "header", "footer", "headerl", "headerr", "headerf", "footerl", "footerr", "footerf",
        "listtable", "listoverridetable", "revtbl", "rsidtbl", "generator", "datastore", "themedata",
    }
    out: list[str] = []
    stack: list[tuple[int, bool]] = []
    uc_skip = 1
    ignorable = False
    i = 0
    n = len(rtf_text)

    while i < n:
        ch = rtf_text[i]
        if ch == "{":
            stack.append((uc_skip, ignorable))
            i += 1
        elif ch == "}":
            if stack:
                uc_skip, ignorable = stack.pop()
            i += 1
        elif ch == "\\":
            i += 1
            if i >= n:
                break
            nxt = rtf_text[i]
            if nxt in ("\\", "{", "}"):
                if not ignorable:
                    out.append(nxt)
                i += 1
            elif nxt == "~":
                if not ignorable:
                    out.append(" ")
                i += 1
            elif nxt == "*":
                ignorable = True
                i += 1
            elif nxt == "'":
                hex_str = rtf_text[i + 1 : i + 3]
                if len(hex_str) == 2 and all(c in "0123456789abcdefABCDEF" for c in hex_str):
                    if not ignorable:
                        out.append(bytes([int(hex_str, 16)]).decode("cp1252", errors="ignore"))
                    i += 3
                else:
                    i += 1
            elif nxt in ("\r", "\n"):
                if not ignorable:
                    out.append("\n")
                i += 1
            elif nxt.isalpha():
                start = i
                while i < n and rtf_text[i].isalpha():
                    i += 1
                word = rtf_text[start:i]
                param_start = i
                if i < n and rtf_text[i] == "-":
                    i += 1
                while i < n and rtf_text[i].isdigit():
                    i += 1
                param = rtf_text[param_start:i]
                if i < n and rtf_text[i] == " ":
                    i += 1
                if word in skip_destinations:
                    ignorable = True
                elif word == "uc" and param:
                    try:
                        uc_skip = max(0, int(param))
                    except ValueError:
                        pass
                elif word == "u" and param:
                    if not ignorable:
                        try:
                            code = int(param)
                            if code < 0:
                                code += 65536
                            out.append(chr(code))
                        except ValueError:
                            pass
                    # Skip fallback chars
                    i += uc_skip
                elif not ignorable:
                    if word in ("par", "line", "row"):
                        out.append("\n")
                    elif word in ("tab", "cell"):
                        out.append("\t")
            else:
                i += 1
        elif ch in ("\r", "\n"):
            i += 1
        else:
            if not ignorable:
                out.append(ch)
            i += 1
    return "".join(out)


class _SimpleHTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "head"):
            self._skip += 1
        elif t in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6"):
            self._parts.append("\n")
        elif t in ("td", "th"):
            self._parts.append("\t")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "head") and self._skip > 0:
            self._skip -= 1
        elif t in ("p", "div", "tr", "li"):
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = html.unescape("".join(self._parts))
        lines = [re.sub(r"[ \f\v]+", " ", ln).strip() for ln in raw.splitlines()]
        return "\n".join(ln for ln in lines if ln)


def _extract_html(html_text: str) -> str:
    parser = _SimpleHTMLTextExtractor()
    parser.feed(html_text)
    return parser.get_text()


def extract_text_from_file(path: Path) -> str:
    """
    Extracts character text from ANY supported document or plain-text format:
    .pdf, .docx, .docm, .doc, .rtf, .odt, .ods, .odp, .pptx, .html, .htm,
    and any plain-text file (.txt, .csv, .tsv, .md, .json, .xml, .log, no extension, etc.).
    """
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext in (".docx", ".docm"):
        return _extract_docx(path)
    if ext == ".doc":
        return _extract_legacy_doc(path)
    if ext in (".odt", ".ods", ".odp"):
        return _extract_odf(path)
    if ext == ".pptx":
        return _extract_pptx(path)
    if ext == ".rtf":
        return _extract_rtf(decode_bytes(path.read_bytes()))
    if ext in (".html", ".htm"):
        return _extract_html(decode_bytes(path.read_bytes()))

    # Plain text (any extension or extensionless)
    raw = path.read_bytes()
    text = decode_bytes(raw)
    if text.lstrip().startswith("{\\rtf"):
        return _extract_rtf(text)
    return text
