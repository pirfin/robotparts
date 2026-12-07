from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import slang_glossary

DB_PATH = Path(__file__).parent / "inventory.db"

_parts_cache: list[dict[str, Any]] | None = None


def _invalidate_parts_cache() -> None:
    global _parts_cache
    _parts_cache = None

STOP_WORDS = {
    "hola", "buenas", "buenos", "dias", "tardes", "noches", "gracias", "por", "favor",
    "tienen", "tienes", "tiene", "hay", "busco", "necesito", "quiero", "quisiera",
    "cuanto", "cuesta", "vale", "precio", "precios", "stock", "disponible", "disponibles",
    "para", "con", "sin", "del", "las", "los", "una", "uno", "unos", "unas", "que",
    "como", "donde", "esta", "estan", "ese", "esa", "esto", "este", "mi", "tu", "su",
    "camion", "camiones", "vehiculo", "vehiculos", "pesado", "pesados", "pieza", "piezas",
    "repuesto", "repuestos", "parte", "partes", "venden", "manejan", "tengo", "puedes",
    "decirme", "darme", "ver", "sobre", "algun", "alguna", "algo",
}

CATALOG_KEYWORDS = {
    "catalogo", "inventario", "lista", "todo", "todos", "categorias", "categoria",
    "que venden", "que manejan", "que tienen", "mostrar", "muestrame",
}

SEED_PARTS: list[dict[str, Any]] = [
    {
        "sku": "FLT-CUM-FS19765",
        "oem_ref": "FS19765 / P550851 / 33965",
        "name": "Filtro separador de agua y combustible",
        "category": "Filtros",
        "brand": "Fleetguard",
        "compatible_models": "Cummins ISX15 / X15 - Freightliner Cascadia, Kenworth T680, Peterbilt 579",
        "price": 38.50,
        "stock": 14,
        "location": "Rack A - Nivel 1",
        "description": "Elemento filtrante de 25 micras para sistema Fuel Pro 382/482. Alta eficiencia en separación de agua.",
    },
    {
        "sku": "FLT-CUM-LF9009",
        "oem_ref": "LF9009 / P553000 / 51748",
        "name": "Filtro de aceite de flujo combinado",
        "category": "Filtros",
        "brand": "Fleetguard",
        "compatible_models": "Cummins ISM / ISX / N14 - Kenworth T800, International ProStar",
        "price": 32.00,
        "stock": 20,
        "location": "Rack A - Nivel 1",
        "description": "Filtro spin-on Venturi Combo para servicio pesado con intervalos extendidos.",
    },
    {
        "sku": "FLT-DET-P551000",
        "oem_ref": "P551000 / A4721800509 / LF17511",
        "name": "Filtro de aceite cartucho Detroit DD15",
        "category": "Filtros",
        "brand": "Donaldson",
        "compatible_models": "Detroit Diesel DD13 / DD15 / DD16 - Freightliner Cascadia, Western Star",
        "price": 29.75,
        "stock": 11,
        "location": "Rack A - Nivel 2",
        "description": "Cartucho ecológico con empaque O-ring incluido. Filtración sintética de alta capacidad.",
    },
    {
        "sku": "FLT-AIR-P610260",
        "oem_ref": "P610260 / AF27879 / LAF6260",
        "name": "Filtro de aire primario para cabina/motor",
        "category": "Filtros",
        "brand": "Donaldson",
        "compatible_models": "Freightliner Cascadia 2008-2022, Coronado, M2 112",
        "price": 64.00,
        "stock": 7,
        "location": "Rack A - Nivel 3",
        "description": "Media filtrante PowerCore de alta retención de polvo para rutas de carga pesada.",
    },
    {
        "sku": "BRK-BDX-3030LS",
        "oem_ref": "NT3030ELS80 / K049898 / GC3030L",
        "name": "Cámara de freno de aire doble 30/30 carrera larga",
        "category": "Frenos de Aire",
        "brand": "Bendix",
        "compatible_models": "Universal tractocamiones y remolques (eje trasero / freno de resorte)",
        "price": 78.00,
        "stock": 12,
        "location": "Rack B - Nivel 1",
        "description": "Carrera larga 3 pulgadas, puertos 3/8 NPT, carcasa sellada contra corrosión.",
    },
    {
        "sku": "BRK-BDX-E6VALV",
        "oem_ref": "286171 / KN22140 / 170.286171",
        "name": "Válvula de freno de pie doble circuito E-6",
        "category": "Frenos de Aire",
        "brand": "Bendix",
        "compatible_models": "Freightliner, Kenworth, Mack, International, Volvo (sistemas de freno de aire)",
        "price": 95.00,
        "stock": 5,
        "location": "Rack B - Nivel 1",
        "description": "Válvula de pedal dual estándar de montaje en piso. Presión de trabajo hasta 150 PSI.",
    },
    {
        "sku": "BRK-BDX-AD9DRY",
        "oem_ref": "065225 / 109685 / F224680",
        "name": "Secador de aire completo AD-9 con calefactor 12V",
        "category": "Frenos de Aire",
        "brand": "Bendix",
        "compatible_models": "Tractocamiones Freightliner, Kenworth, Peterbilt, International",
        "price": 245.00,
        "stock": 3,
        "location": "Rack B - Nivel 2",
        "description": "Unidad completa con cartucho desecante, válvula de purga y calentador de 12V.",
    },
    {
        "sku": "BRK-MER-4707Q",
        "oem_ref": "KIT4707QP / E-4707Q / 4707Q23",
        "name": "Kit de zapatas y balatas de freno 4707Q (16.5 x 7)",
        "category": "Frenos de Aire",
        "brand": "Meritor",
        "compatible_models": "Ejes motrices y de remolque 23,000 lb (Meritor Q Plus)",
        "price": 118.50,
        "stock": 9,
        "location": "Rack B - Nivel 3",
        "description": "Incluye 2 zapatas con balata de 23K lb y kit de resortes/rodillos. Alta resistencia térmica.",
    },
    {
        "sku": "BRK-WAB-ABS24V",
        "oem_ref": "4721950330 / S4721950330",
        "name": "Válvula moduladora ABS de eje 24V",
        "category": "Frenos de Aire",
        "brand": "WABCO",
        "compatible_models": "Volvo FH / FM, Scania R/G, Mercedes-Benz Actros, buses pesados 24V",
        "price": 165.00,
        "stock": 4,
        "location": "Rack B - Nivel 2",
        "description": "Válvula solenoide moduladora ABS para sistema eléctrico 24V con conector bayoneta.",
    },
    {
        "sku": "SUS-FIR-W019781",
        "oem_ref": "W01-358-9781 / 1R12-603 / 16-13810-000",
        "name": "Bolsa de aire (muelle neumático) suspensión trasera",
        "category": "Suspensión Neumática",
        "brand": "Firestone",
        "compatible_models": "Freightliner AirLiner Cascadia, Century, Columbia",
        "price": 134.00,
        "stock": 10,
        "location": "Rack C - Nivel 1",
        "description": "Muelle neumático tipo lóbulo rodante con pistón compuesto de alta durabilidad.",
    },
    {
        "sku": "SUS-GAB-85918",
        "oem_ref": "85918 / 65101 / C71-1017",
        "name": "Amortiguador pesado GasSLX ajustable",
        "category": "Suspensión Neumática",
        "brand": "Gabriel",
        "compatible_models": "Kenworth T680 / T800 / W900, Peterbilt 389 / 579",
        "price": 86.00,
        "stock": 8,
        "location": "Rack C - Nivel 1",
        "description": "Amortiguador de gas con 3 posiciones de ajuste (Regular, Firme, Extra Firme).",
    },
    {
        "sku": "SUS-HAL-90554",
        "oem_ref": "90554241 / KN27000 / VS-227",
        "name": "Válvula niveladora de suspensión neumática",
        "category": "Suspensión Neumática",
        "brand": "Haldex",
        "compatible_models": "Universal tractocamiones y semirremolques con suspensión de aire",
        "price": 72.50,
        "stock": 6,
        "location": "Rack C - Nivel 2",
        "description": "Incluye brazo regulable y puertos 1/4 NPT para control de altura de cabina o chasis.",
    },
    {
        "sku": "ENG-CUM-4921517",
        "oem_ref": "4921517 / 4358810 / 904-5050",
        "name": "Sensor de presión de aceite de motor",
        "category": "Motor Diésel",
        "brand": "Cummins",
        "compatible_models": "Cummins ISX15 / ISM / QSX15 - Kenworth, Freightliner, International",
        "price": 68.00,
        "stock": 6,
        "location": "Rack D - Nivel 1",
        "description": "Sensor OEM de 3 pines para lectura precisa de presión de lubricación.",
    },
    {
        "sku": "ENG-DET-DD15WP",
        "oem_ref": "EA4722001601 / A4722001601 / R4722001601",
        "name": "Bomba de agua completa Detroit DD15",
        "category": "Motor Diésel",
        "brand": "Detroit Diesel",
        "compatible_models": "Detroit DD13 / DD15 / DD16 - Freightliner Cascadia, Western Star",
        "price": 310.00,
        "stock": 2,
        "location": "Rack D - Nivel 2",
        "description": "Bomba de agua de servicio pesado con polea y empaque incluidos.",
    },
    {
        "sku": "ENG-VOL-D13INJ",
        "oem_ref": "21340611 / 85003656 / BEBE4D24001",
        "name": "Inyector de combustible diésel Volvo D13 / Mack MP8",
        "category": "Motor Diésel",
        "brand": "Delphi",
        "compatible_models": "Volvo VNL D13 / Mack Pinnacle MP8 (EPA07 / EPA10)",
        "price": 485.00,
        "stock": 4,
        "location": "Vitrina Seguridad 1",
        "description": "Inyector electrónico nuevo con arandela de cobre y O-rings. Requiere codificación en ECM.",
    },
    {
        "sku": "TRN-EAT-109701",
        "oem_ref": "109701-82 / 209701-82 / K3600",
        "name": "Kit de embrague cerámico 15.5 pulgadas autoajustable",
        "category": "Transmisión y Embrague",
        "brand": "Eaton Fuller",
        "compatible_models": "Transmisiones Eaton Fuller 10, 13 y 18 velocidades (2 pulgadas, 10 estrías)",
        "price": 890.00,
        "stock": 2,
        "location": "Zona Piso - Pallet 4",
        "description": "Embrague Solo Advantage de doble disco cerámico (6 botones), 2050 lb-ft de torque.",
    },
    {
        "sku": "ELC-DEL-36SI24V",
        "oem_ref": "8600201 / 8600064 / 36SI-24V",
        "name": "Alternador sin escobillas 24V 100A",
        "category": "Eléctrico 24V",
        "brand": "Delco Remy",
        "compatible_models": "Camiones pesados 24V: Volvo, Scania, Hino 500/700, Isuzu Forward/Giga",
        "price": 340.00,
        "stock": 3,
        "location": "Rack E - Nivel 1",
        "description": "Alternador Brushless 24V 100A montaje Pad/J180, diseñado para alta vibración y temperatura.",
    },
    {
        "sku": "ELC-DEL-39MT24V",
        "oem_ref": "8200308 / 8200434 / 39MT-24V",
        "name": "Motor de arranque (marcha) 24V 12 dientes",
        "category": "Eléctrico 24V",
        "brand": "Delco Remy",
        "compatible_models": "Motores diésel pesados 24V (Cummins, Volvo, Hino, Isuzu, maquinaria pesada)",
        "price": 395.00,
        "stock": 0,
        "location": "Rack E - Nivel 2",
        "description": "Arranque 39MT con protección térmica OCP. Actualmente agotado (llega reposición en 4 días).",
    },
]


def _normalize(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s\-/\.]", " ", without_accents)


def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS parts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT UNIQUE NOT NULL,
                oem_ref TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                brand TEXT NOT NULL,
                compatible_models TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL,
                stock INTEGER NOT NULL DEFAULT 0,
                location TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT ''
            )
            """
        )
        existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(parts)").fetchall()}
        if "shelf" not in existing_cols:
            conn.execute("ALTER TABLE parts ADD COLUMN shelf TEXT NOT NULL DEFAULT ''")
        if "shelf_code" not in existing_cols:
            conn.execute("ALTER TABLE parts ADD COLUMN shelf_code TEXT NOT NULL DEFAULT ''")
        if "shelf_name" not in existing_cols:
            conn.execute("ALTER TABLE parts ADD COLUMN shelf_name TEXT NOT NULL DEFAULT ''")
        if "counted_at" not in existing_cols:
            conn.execute("ALTER TABLE parts ADD COLUMN counted_at TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS store_knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                rif TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT '',
                contact TEXT NOT NULL DEFAULT '',
                has_credit INTEGER NOT NULL DEFAULT 0,
                credit_limit REAL NOT NULL DEFAULT 0,
                credit_days INTEGER NOT NULL DEFAULT 0,
                balance REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'A',
                notes TEXT NOT NULL DEFAULT ''
            )
            """
        )
        client_cols = {r[1] for r in conn.execute("PRAGMA table_info(clients)").fetchall()}
        if "balance_updated_at" not in client_cols:
            conn.execute("ALTER TABLE clients ADD COLUMN balance_updated_at TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS client_credit_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_code TEXT NOT NULL,
                note_type TEXT NOT NULL DEFAULT 'charge',
                amount REAL NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                invoice_ref TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL DEFAULT 'pc',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_credit_notes_client ON client_credit_notes(client_code)"
        )
        note_cols = {r[1] for r in conn.execute("PRAGMA table_info(client_credit_notes)").fetchall()}
        if "items_json" not in note_cols:
            conn.execute("ALTER TABLE client_credit_notes ADD COLUMN items_json TEXT NOT NULL DEFAULT '[]'")
        count = conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0]
        if count == 0:
            conn.executemany(
                """
                INSERT INTO parts (
                    sku, oem_ref, name, category, brand,
                    compatible_models, price, stock, location, description
                ) VALUES (
                    :sku, :oem_ref, :name, :category, :brand,
                    :compatible_models, :price, :stock, :location, :description
                )
                """,
                SEED_PARTS,
            )
        conn.commit()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "sku": row["sku"],
        "oem_ref": row["oem_ref"],
        "name": row["name"],
        "category": row["category"],
        "brand": row["brand"],
        "compatible_models": row["compatible_models"],
        "price": float(row["price"]),
        "stock": int(row["stock"]),
        "location": row["location"],
        "description": row["description"],
        "shelf": row["shelf"],
        "shelf_code": row["shelf_code"],
        "shelf_name": row["shelf_name"],
        "counted_at": row["counted_at"],
    }


def count_parts() -> int:
    with _get_connection() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0])


def list_parts() -> list[dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM parts
            ORDER BY
                CASE WHEN TRIM(counted_at) != '' OR stock > 0 THEN 0 ELSE 1 END,
                counted_at DESC,
                stock DESC,
                category,
                name
            """
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def get_part_by_sku(sku: str) -> dict[str, Any] | None:
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM parts WHERE UPPER(sku) = UPPER(?)", (sku.strip(),)
        ).fetchone()
        return _row_to_dict(row) if row else None


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text))


def _compact_code(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text)


def _is_code_token(tok: str) -> bool:
    clean = _compact_code(tok)
    return len(clean) >= 3 and any(c.isdigit() for c in clean)


def _extract_code_variants(raw_text: str) -> set[str]:
    """Extracts normalized compact code variants from a SKU, alternate code list, or shelf code."""
    out: set[str] = set()
    if not raw_text:
        return out
    for segment in re.split(r"[/,;|]+", raw_text):
        seg = segment.strip()
        if not seg:
            continue
        seg_comp = _compact_code(_normalize(seg))
        if len(seg_comp) >= 3:
            out.add(seg_comp)
            stripped = seg_comp.lstrip("0")
            if len(stripped) >= 3:
                out.add(stripped)
        # Also index individual space-separated code-like tokens inside the segment
        for sub in seg.split():
            sub_comp = _compact_code(_normalize(sub))
            if len(sub_comp) >= 3 and any(c.isdigit() for c in sub_comp):
                out.add(sub_comp)
                stripped = sub_comp.lstrip("0")
                if len(stripped) >= 3:
                    out.add(stripped)
    return out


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


def _get_indexed_parts() -> list[dict[str, Any]]:
    global _parts_cache
    if _parts_cache is not None:
        return _parts_cache
    all_parts = list_parts()
    indexed: list[dict[str, Any]] = []
    for part in all_parts:
        sku_norm = _normalize(part["sku"]).strip()
        shelf_code_norm = _normalize(part.get("shelf_code", "")).strip()
        oem_norm = _normalize(part["oem_ref"]).strip()
        name_norm = f"{_normalize(part['name']).strip()} {_normalize(part.get('shelf_name', '')).strip()}".strip()
        cat_norm = _normalize(part["category"]).strip()
        brand_norm = _normalize(part["brand"]).strip()
        comp_norm = _normalize(part["compatible_models"]).strip()
        desc_norm = _normalize(part["description"]).strip()

        code_set: set[str] = set()
        code_set |= _extract_code_variants(part["sku"])
        code_set |= _extract_code_variants(part.get("shelf_code", ""))
        code_set |= _extract_code_variants(part.get("oem_ref", ""))
        # Also extract embedded alternate codes from name (tokens with >=4 alnum chars containing digits)
        for tok in re.split(r"[\s/,;|]+", part.get("name", "")):
            tc = _compact_code(_normalize(tok))
            if len(tc) >= 4 and any(c.isdigit() for c in tc) and any(c.isalpha() for c in tc):
                code_set.add(tc)
        code_words = _words(f"{sku_norm} {shelf_code_norm} {oem_norm}")

        searchable_pad = f" {name_norm} {cat_norm} {comp_norm} {desc_norm} "
        searchable_w = _words(searchable_pad)

        indexed.append(
            {
                "part": part,
                "code_set": code_set,
                "code_w": code_words,
                "name_pad": f" {name_norm} ",
                "name_w": _words(name_norm),
                "brand_w": _words(brand_norm),
                "comp_w": _words(comp_norm),
                "cat_w": _words(cat_norm),
                "desc_w": _words(desc_norm),
                "all_pad": searchable_pad,
                "all_w": searchable_w,
            }
        )
    _parts_cache = indexed
    return indexed


def search_parts(query: str, limit: int = 6) -> list[dict[str, Any]]:
    norm_query = _normalize(query).strip()
    if not norm_query:
        return list_parts()[:limit]

    # Check if user is asking for general catalog overview
    if any(kw in norm_query for kw in CATALOG_KEYWORDS):
        all_parts = list_parts()
        seen_cats: set[str] = set()
        overview: list[dict[str, Any]] = []
        for part in all_parts:
            if part["category"] not in seen_cats:
                seen_cats.add(part["category"])
                overview.append(part)
            if len(overview) >= limit:
                break
        return overview

    raw_tokens = list(dict.fromkeys(t for t in norm_query.split() if len(t) >= 2 and t not in STOP_WORDS))
    if not raw_tokens:
        return []

    compact_query = _compact_code(norm_query)
    compact_query_no0 = compact_query.lstrip("0")
    query_looks_like_code = len(compact_query) >= 3 and any(c.isdigit() for c in compact_query)

    token_syns = slang_glossary.expand_token_synonyms(query, raw_tokens)
    indexed = _get_indexed_parts()
    n_tokens = len(raw_tokens)

    exact_code_hits: list[tuple[int, dict[str, Any]]] = []
    direct_full_hits: list[tuple[int, dict[str, Any]]] = []
    slang_full_hits: list[tuple[int, dict[str, Any]]] = []
    partial_hits: list[tuple[int, dict[str, Any]]] = []

    for entry in indexed:
        part = entry["part"]
        code_set = entry["code_set"]
        code_w = entry["code_w"]
        name_pad = entry["name_pad"]
        name_w = entry["name_w"]
        brand_w = entry["brand_w"]
        comp_w = entry["comp_w"]
        cat_w = entry["cat_w"]
        desc_w = entry["desc_w"]
        all_pad = entry["all_pad"]
        all_w = entry["all_w"]

        score = 0
        matched_tokens = 0
        direct_matched = 0
        is_exact_code = False

        # Whole-query alternate/SKU code match (handles spaces or hyphens like "111 530 04001" -> "11153004001")
        if query_looks_like_code:
            if compact_query in code_set or (len(compact_query_no0) >= 3 and compact_query_no0 in code_set):
                score += 55
                is_exact_code = True
                matched_tokens = n_tokens
                direct_matched = n_tokens
            elif len(compact_query) >= 4 and any(compact_query in cs for cs in code_set):
                score += 28
                is_exact_code = True
                matched_tokens = n_tokens
                direct_matched = n_tokens

        if not is_exact_code:
            for tok in raw_tokens:
                tok_pts = 0
                tok_compact = _compact_code(tok)
                tok_no0 = tok_compact.lstrip("0")
                if _is_code_token(tok):
                    if (
                        tok_compact in code_set
                        or (len(tok_no0) >= 3 and tok_no0 in code_set)
                        or tok in code_w
                    ):
                        tok_pts += 40
                        is_exact_code = True
                    elif len(tok_compact) >= 4 and any(tok_compact in cs for cs in code_set):
                        tok_pts += 24
                elif tok in code_w or (len(tok_compact) >= 3 and tok_compact in code_set):
                    tok_pts += 16

                tok_pts += _word_match_score(tok, name_w, exact_pts=10, prefix_pts=6)
                tok_pts += _word_match_score(tok, brand_w, exact_pts=5, prefix_pts=3)
                tok_pts += _word_match_score(tok, comp_w, exact_pts=5, prefix_pts=3)
                tok_pts += _word_match_score(tok, cat_w, exact_pts=4, prefix_pts=0)
                tok_pts += _word_match_score(tok, desc_w, exact_pts=2, prefix_pts=0)

                if tok_pts > 0:
                    direct_matched += 1
                else:
                    for syn in token_syns.get(tok, ()):
                        if _phrase_in_text(syn, name_pad, name_w):
                            tok_pts = 7
                            break
                        if _phrase_in_text(syn, all_pad, all_w):
                            tok_pts = 4
                            break

                if tok_pts > 0:
                    score += tok_pts
                    matched_tokens += 1

        if score == 0:
            continue

        if n_tokens > 1 and f" {norm_query} " in name_pad:
            score += 18
        if matched_tokens == n_tokens and n_tokens > 1:
            score += 12
        if part["stock"] > 0:
            score += 3

        if is_exact_code:
            exact_code_hits.append((score, part))
        elif direct_matched == n_tokens:
            direct_full_hits.append((score, part))
        elif matched_tokens == n_tokens:
            slang_full_hits.append((score, part))
        elif n_tokens >= 3 and matched_tokens >= max(2, n_tokens - 1):
            partial_hits.append((score, part))

    if exact_code_hits:
        seen_skus = {p["sku"] for _, p in exact_code_hits}
        candidates = exact_code_hits + [x for x in direct_full_hits if x[1]["sku"] not in seen_skus]
    elif direct_full_hits:
        candidates = direct_full_hits
    elif slang_full_hits:
        candidates = slang_full_hits
    else:
        candidates = partial_hits

    if not candidates:
        return []

    candidates.sort(key=lambda item: (-item[0], -item[1]["stock"], item[1]["name"]))

    # Prune weak tail matches far below the top result so searches stay focused
    top_score = candidates[0][0]
    min_score = top_score * 0.60 if top_score >= 25 else 0
    filtered = [part for sc, part in candidates if sc >= min_score]
    return filtered[:limit]


def create_part(data: dict[str, Any]) -> dict[str, Any]:
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO parts (
                sku, oem_ref, name, category, brand,
                compatible_models, price, stock, location, description
            ) VALUES (
                :sku, :oem_ref, :name, :category, :brand,
                :compatible_models, :price, :stock, :location, :description
            )
            """,
            data,
        )
        conn.commit()
    _invalidate_parts_cache()
    created = get_part_by_sku(data["sku"])
    assert created is not None
    return created


def upsert_part(data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Insert or update a part by SKU. Returns (part_dict, was_created)."""
    existing = get_part_by_sku(data["sku"])
    if existing:
        updated = update_part(data["sku"], data)
        assert updated is not None
        return updated, False
    return create_part(data), True


def bulk_upsert_parts(records: list[dict[str, Any]], replace_all: bool = False) -> tuple[int, int]:
    """Fast single-transaction bulk import. Returns (created_count, updated_count)."""
    with _get_connection() as conn:
        if replace_all:
            keep_shelf = {
                str(r[0]).upper(): (r[1], r[2], r[3], r[4], int(r[5]))
                for r in conn.execute(
                    "SELECT sku, shelf, shelf_code, shelf_name, counted_at, stock FROM parts"
                ).fetchall()
            }
            conn.execute("DELETE FROM parts")
            existing_skus: set[str] = set()
        else:
            keep_shelf = {}
            existing_skus = {
                str(r[0]).upper()
                for r in conn.execute("SELECT sku FROM parts").fetchall()
            }

        created = 0
        updated = 0
        for rec in records:
            sku_up = rec["sku"].upper()
            if sku_up in existing_skus:
                updated += 1
            else:
                created += 1
                existing_skus.add(sku_up)

        conn.executemany(
            """
            INSERT INTO parts (
                sku, oem_ref, name, category, brand,
                compatible_models, price, stock, location, description
            ) VALUES (
                :sku, :oem_ref, :name, :category, :brand,
                :compatible_models, :price, :stock, :location, :description
            )
            ON CONFLICT(sku) DO UPDATE SET
                oem_ref = excluded.oem_ref,
                name = excluded.name,
                category = excluded.category,
                brand = excluded.brand,
                compatible_models = excluded.compatible_models,
                price = excluded.price,
                stock = CASE WHEN TRIM(parts.counted_at) != '' THEN parts.stock ELSE excluded.stock END,
                location = excluded.location,
                description = excluded.description
            """,
            records,
        )
        conn.commit()
        for sku_up, (shelf, shelf_code, shelf_name, counted_at, prev_stock) in keep_shelf.items():
            if shelf or shelf_code or shelf_name or counted_at:
                if counted_at:
                    conn.execute(
                        "UPDATE parts SET shelf = ?, shelf_code = ?, shelf_name = ?, counted_at = ?, stock = ? WHERE UPPER(sku) = ?",
                        (shelf, shelf_code, shelf_name, counted_at, prev_stock, sku_up),
                    )
                else:
                    conn.execute(
                        "UPDATE parts SET shelf = ?, shelf_code = ?, shelf_name = ? WHERE UPPER(sku) = ?",
                        (shelf, shelf_code, shelf_name, sku_up),
                    )
        conn.commit()
    _invalidate_parts_cache()
    return created, updated


def update_part(sku: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {
        "oem_ref", "name", "category", "brand",
        "compatible_models", "price", "stock", "location", "description",
        "shelf", "shelf_code", "shelf_name", "counted_at",
    }
    filtered = {k: v for k, v in updates.items() if k in allowed and v is not None}
    if not filtered:
        return get_part_by_sku(sku)

    set_clause = ", ".join(f"{col} = ?" for col in filtered)
    values = list(filtered.values()) + [sku.strip()]
    with _get_connection() as conn:
        cur = conn.execute(
            f"UPDATE parts SET {set_clause} WHERE UPPER(sku) = UPPER(?)", values
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
    _invalidate_parts_cache()
    return get_part_by_sku(sku)


def list_parts_by_shelf(shelf: str) -> list[dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM parts WHERE TRIM(shelf) = ? ORDER BY shelf_code, name",
            (shelf.strip(),),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def record_stocktake(
    sku: str,
    stock: int,
    shelf: str | None = None,
    shelf_code: str | None = None,
    shelf_name: str | None = None,
) -> dict[str, Any] | None:
    """Saves a physical count from the warehouse (stock + where it is + its shelf label name)."""
    updates: dict[str, Any] = {
        "stock": max(0, int(stock)),
        "counted_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    if shelf is not None:
        updates["shelf"] = shelf.strip()
    if shelf_code is not None:
        updates["shelf_code"] = shelf_code.strip()
    if shelf_name is not None:
        updates["shelf_name"] = shelf_name.strip()
    return update_part(sku, updates)


def list_knowledge() -> list[dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT id, note, created_at FROM store_knowledge ORDER BY id DESC"
        ).fetchall()
        return [
            {"id": int(r["id"]), "note": str(r["note"]), "created_at": str(r["created_at"])}
            for r in rows
        ]


def add_knowledge(note: str) -> dict[str, Any]:
    cleaned = note.strip()
    with _get_connection() as conn:
        cur = conn.execute("INSERT INTO store_knowledge (note) VALUES (?)", (cleaned,))
        conn.commit()
        row = conn.execute(
            "SELECT id, note, created_at FROM store_knowledge WHERE id = ?",
            (cur.lastrowid,),
        ).fetchone()
        return {"id": int(row["id"]), "note": str(row["note"]), "created_at": str(row["created_at"])}


def delete_knowledge(note_id: int) -> bool:
    with _get_connection() as conn:
        cur = conn.execute("DELETE FROM store_knowledge WHERE id = ?", (note_id,))
        conn.commit()
        return cur.rowcount > 0


# --- Clients & Credit (Valery CLIENTES) ---

def _client_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    keys = row.keys()
    return {
        "id": int(row["id"]),
        "code": str(row["code"]),
        "name": str(row["name"]),
        "rif": str(row["rif"]),
        "phone": str(row["phone"]),
        "address": str(row["address"]),
        "contact": str(row["contact"]),
        "has_credit": bool(row["has_credit"]),
        "credit_limit": float(row["credit_limit"]),
        "credit_days": int(row["credit_days"]),
        "balance": float(row["balance"]),
        "balance_updated_at": str(row["balance_updated_at"]) if "balance_updated_at" in keys else "",
        "status": str(row["status"]),
        "notes": str(row["notes"]),
    }


def count_clients() -> int:
    with _get_connection() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0])


def count_credit_clients() -> int:
    with _get_connection() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM clients WHERE has_credit = 1").fetchone()[0])


def get_client_by_code(code: str) -> dict[str, Any] | None:
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM clients WHERE UPPER(code) = UPPER(?)", (code.strip(),)
        ).fetchone()
        return _client_row_to_dict(row) if row else None


def _clients_order_clause(sort_by: str) -> str:
    s = (sort_by or "default").strip().lower()
    if s == "name":
        return "ORDER BY UPPER(name) ASC"
    if s == "debt_date":
        return "ORDER BY CASE WHEN TRIM(balance_updated_at) != '' THEN 0 ELSE 1 END, balance_updated_at DESC, balance DESC, name"
    if s == "limit":
        return "ORDER BY credit_limit DESC, has_credit DESC, name"
    return "ORDER BY has_credit DESC, balance DESC, credit_limit DESC, name"


def list_clients(
    only_credit: bool = False,
    only_debt: bool = False,
    credit_filter: str = "all",
    sort_by: str = "default",
    limit: int = 500,
) -> list[dict[str, Any]]:
    with _get_connection() as conn:
        clauses: list[str] = []
        cf = (credit_filter or "all").strip().lower()
        if only_credit or cf == "credit":
            clauses.append("has_credit = 1")
        elif cf == "no_credit":
            clauses.append("has_credit = 0")
        if only_debt or cf == "debt":
            clauses.append("balance > 0")
        elif cf == "no_debt":
            clauses.append("balance <= 0")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        order = _clients_order_clause(sort_by)
        rows = conn.execute(
            f"""
            SELECT * FROM clients
            {where}
            {order}
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_client_row_to_dict(r) for r in rows]


def search_clients(
    query: str,
    only_credit: bool = False,
    only_debt: bool = False,
    credit_filter: str = "all",
    search_field: str = "all",
    sort_by: str = "default",
    limit: int = 50,
) -> list[dict[str, Any]]:
    norm_q = _normalize(query).strip()
    if not norm_q:
        return list_clients(
            only_credit=only_credit,
            only_debt=only_debt,
            credit_filter=credit_filter,
            sort_by=sort_by,
            limit=limit,
        )

    sf = (search_field or "all").strip().lower()
    client_stop = STOP_WORDS | {
        "cliente", "clientes", "credito", "creditos", "fiado", "debe", "deuda", "saldo",
        "limite", "dias", "quien", "quienes", "cual", "cuales", "nosotros", "con", "sin",
        "revisa", "dime", "busca", "buscar", "rif", "senor", "sr", "empresa", "compania",
    }
    if sf == "all":
        tokens = list(dict.fromkeys(t for t in norm_q.split() if len(t) >= 2 and t not in client_stop))
    else:
        tokens = list(dict.fromkeys(t for t in norm_q.split() if len(t) >= 1))
    if not tokens:
        return list_clients(
            only_credit=only_credit,
            only_debt=only_debt,
            credit_filter=credit_filter,
            sort_by=sort_by,
            limit=limit,
        )

    all_clients = list_clients(
        only_credit=only_credit,
        only_debt=only_debt,
        credit_filter=credit_filter,
        sort_by=sort_by,
        limit=5000,
    )
    compact_q = _compact_code(norm_q)
    scored: list[tuple[int, dict[str, Any]]] = []
    for cl in all_clients:
        code_n = _normalize(cl["code"]).strip()
        rif_n = _normalize(cl["rif"]).strip()
        name_n = _normalize(cl["name"]).strip()
        phone_n = _normalize(cl["phone"]).strip()
        contact_n = _normalize(cl["contact"]).strip()
        addr_n = _normalize(cl["address"]).strip()

        code_c = _compact_code(code_n)
        rif_c = _compact_code(rif_n)
        phone_c = _compact_code(phone_n)
        name_w = _words(name_n)
        contact_w = _words(contact_n)
        addr_w = _words(addr_n)

        score = 0
        matched = 0
        exact_id = False
        if sf in ("all", "code", "rif") and compact_q and len(compact_q) >= 4:
            if (sf in ("all", "code") and compact_q == code_c) or (sf in ("all", "rif") and compact_q == rif_c):
                score += 50
                exact_id = True
                matched = len(tokens)

        if not exact_id:
            for tok in tokens:
                pts = 0
                tc = _compact_code(tok)
                if sf in ("all", "code") and tc and (tc == code_c or tc in code_c):
                    pts += 30 if tc == code_c else 14
                    if tc == code_c:
                        exact_id = True
                if sf in ("all", "rif") and tc and (tc == rif_c or tc in rif_c):
                    pts += 30 if tc == rif_c else 16
                    if tc == rif_c:
                        exact_id = True
                if sf in ("all", "name"):
                    pts += _word_match_score(tok, name_w, exact_pts=12, prefix_pts=7)
                    if sf == "name" and tok in name_n and pts == 0:
                        pts += 5
                if sf == "all":
                    pts += _word_match_score(tok, contact_w, exact_pts=6, prefix_pts=3)
                if sf in ("all", "phone") and tc and len(tc) >= 3 and (tc in phone_c or tok in phone_n):
                    pts += 12
                if sf in ("all", "address"):
                    pts += _word_match_score(tok, addr_w, exact_pts=8, prefix_pts=4)
                    if sf == "address" and tok in addr_n and pts == 0:
                        pts += 5
                if pts > 0:
                    score += pts
                    matched += 1

        if score == 0:
            continue
        if exact_id or matched == len(tokens):
            if cl["has_credit"]:
                score += 4
            scored.append((score, cl))

    sb = (sort_by or "default").strip().lower()
    if sb == "name":
        scored.sort(key=lambda x: (x[1]["name"].upper(), -x[0]))
    elif sb == "debt_date":
        scored.sort(key=lambda x: (0 if x[1].get("balance_updated_at") else 1, x[1].get("balance_updated_at", "")), reverse=False)
        scored.sort(key=lambda x: (0 if x[1].get("balance_updated_at") else 1, "" if not x[1].get("balance_updated_at") else x[1]["balance_updated_at"]))
        scored.sort(key=lambda x: (x[1].get("balance_updated_at", ""), x[1]["balance"]), reverse=True)
    elif sb == "limit":
        scored.sort(key=lambda x: (-x[1]["credit_limit"], -x[0], x[1]["name"]))
    else:
        scored.sort(key=lambda x: (-x[0], -int(x[1]["has_credit"]), -x[1]["balance"], x[1]["name"]))
    return [cl for _, cl in scored[:limit]]


def bulk_upsert_clients(records: list[dict[str, Any]], replace_all: bool = False) -> tuple[int, int]:
    """Bulk import Valery clients. Returns (created_count, updated_count)."""
    with _get_connection() as conn:
        if replace_all:
            conn.execute("DELETE FROM clients")
            existing_codes: set[str] = set()
        else:
            existing_codes = {
                str(r[0]).upper()
                for r in conn.execute("SELECT code FROM clients").fetchall()
            }

        created = 0
        updated = 0
        for rec in records:
            c_up = rec["code"].upper()
            if c_up in existing_codes:
                updated += 1
            else:
                created += 1
                existing_codes.add(c_up)

        conn.executemany(
            """
            INSERT INTO clients (
                code, name, rif, phone, address, contact,
                has_credit, credit_limit, credit_days, balance, status, notes
            ) VALUES (
                :code, :name, :rif, :phone, :address, :contact,
                :has_credit, :credit_limit, :credit_days, :balance, :status, :notes
            )
            ON CONFLICT(code) DO UPDATE SET
                name = excluded.name,
                rif = excluded.rif,
                phone = excluded.phone,
                address = excluded.address,
                contact = excluded.contact,
                has_credit = excluded.has_credit,
                credit_limit = excluded.credit_limit,
                credit_days = excluded.credit_days,
                status = excluded.status,
                notes = excluded.notes
            """,
            records,
        )
        conn.commit()
    return created, updated


def create_client(data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("El nombre del cliente es obligatorio.")
    rif = str(data.get("rif") or "").strip().upper()
    phone = str(data.get("phone") or "").strip()
    address = str(data.get("address") or "").strip()
    contact = str(data.get("contact") or "").strip()
    has_credit = 1 if data.get("has_credit") else 0
    credit_limit = max(0.0, float(data.get("credit_limit") or 0.0))
    credit_days = max(0, int(data.get("credit_days") or 0))
    notes = str(data.get("notes") or "").strip()

    raw_code = str(data.get("code") or "").strip().upper()
    if not raw_code and rif:
        raw_code = re.sub(r"[^A-Z0-9]", "", rif)
    if not raw_code:
        raw_code = f"CLI-{uuid.uuid4().hex[:6].upper()}"

    with _get_connection() as conn:
        code = raw_code
        if conn.execute("SELECT 1 FROM clients WHERE UPPER(code) = UPPER(?)", (code,)).fetchone():
            code = f"{raw_code}-{uuid.uuid4().hex[:3].upper()}"
        conn.execute(
            """
            INSERT INTO clients (
                code, name, rif, phone, address, contact,
                has_credit, credit_limit, credit_days, balance, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, 'A', ?)
            """,
            (code, name, rif, phone, address, contact, has_credit, credit_limit, credit_days, notes),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM clients WHERE code = ?", (code,)).fetchone()
        return _client_row_to_dict(row)


def update_client(code: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {
        "name", "rif", "phone", "address", "contact",
        "has_credit", "credit_limit", "credit_days", "balance", "balance_updated_at", "status", "notes",
    }
    filtered: dict[str, Any] = {}
    for k, v in updates.items():
        if k in allowed and v is not None:
            filtered[k] = int(bool(v)) if k == "has_credit" else v
    if "balance" in filtered and "balance_updated_at" not in filtered:
        bal_val = float(filtered["balance"])
        filtered["balance_updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M") if bal_val > 0 else ""
    if not filtered:
        return get_client_by_code(code)

    set_clause = ", ".join(f"{col} = ?" for col in filtered)
    values = list(filtered.values()) + [code.strip()]
    with _get_connection() as conn:
        cur = conn.execute(
            f"UPDATE clients SET {set_clause} WHERE UPPER(code) = UPPER(?)", values
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
    return get_client_by_code(code)


def _credit_note_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    raw_items = row["items_json"] if "items_json" in row.keys() else "[]"
    try:
        items = json.loads(raw_items or "[]")
        if not isinstance(items, list):
            items = []
    except Exception:
        items = []
    return {
        "id": int(row["id"]),
        "client_code": str(row["client_code"]),
        "note_type": str(row["note_type"]),
        "amount": float(row["amount"]),
        "description": str(row["description"]),
        "invoice_ref": str(row["invoice_ref"]),
        "items": items,
        "created_by": str(row["created_by"]),
        "created_at": str(row["created_at"]),
    }


def list_client_credit_notes(client_code: str, limit: int = 100) -> list[dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM client_credit_notes
            WHERE UPPER(client_code) = UPPER(?)
            ORDER BY id DESC
            LIMIT ?
            """,
            (client_code.strip(), limit),
        ).fetchall()
        return [_credit_note_row_to_dict(r) for r in rows]


def add_client_credit_note(
    client_code: str,
    amount: float | None = None,
    description: str = "",
    invoice_ref: str = "",
    note_type: str = "charge",
    created_by: str = "pc",
    items: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Adds a charge note (with parts & custom prices) or payment to a client and updates their balance atomically."""
    ntype = "payment" if str(note_type).strip().lower() == "payment" else "charge"
    clean_items: list[dict[str, Any]] = []
    if items:
        for it in items:
            qty = max(1, int(it.get("qty") or 1))
            unit_price = round(float(it.get("unit_price") or 0.0), 2)
            if unit_price <= 0:
                raise ValueError("El precio de cada pieza debe ser mayor a 0.")
            subtotal = round(qty * unit_price, 2)
            clean_items.append(
                {
                    "sku": str(it.get("sku") or "").strip(),
                    "name": str(it.get("name") or "").strip() or "Pieza",
                    "qty": qty,
                    "unit_price": unit_price,
                    "subtotal": subtotal,
                }
            )

    if clean_items:
        amt = round(sum(it["subtotal"] for it in clean_items), 2)
        auto_desc = "; ".join(
            f"{it['qty']}x {it['name']} (${it['unit_price']:.2f} c/u)"
            for it in clean_items
        )
        final_desc = f"{auto_desc} — {description.strip()}" if description.strip() else auto_desc
    else:
        if amount is None:
            raise ValueError("Debes indicar las piezas o un monto mayor a 0.")
        amt = round(float(amount), 2)
        final_desc = description.strip()

    if amt <= 0:
        raise ValueError("El monto debe ser mayor a 0.")

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    items_json = json.dumps(clean_items, ensure_ascii=False)

    with _get_connection() as conn:
        client_row = conn.execute(
            "SELECT * FROM clients WHERE UPPER(code) = UPPER(?)",
            (client_code.strip(),),
        ).fetchone()
        if not client_row:
            return None
        real_code = str(client_row["code"])
        cur_balance = float(client_row["balance"])
        if ntype == "charge":
            new_balance = round(cur_balance + amt, 2)
        else:
            new_balance = round(max(0.0, cur_balance - amt), 2)

        cur = conn.execute(
            """
            INSERT INTO client_credit_notes (
                client_code, note_type, amount, description, invoice_ref, items_json, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                real_code,
                ntype,
                amt,
                final_desc,
                invoice_ref.strip(),
                items_json,
                created_by.strip() or "pc",
                now,
            ),
        )
        conn.execute(
            "UPDATE clients SET balance = ?, balance_updated_at = ? WHERE code = ?",
            (new_balance, now if new_balance > 0 else "", real_code),
        )
        conn.commit()
        note_row = conn.execute(
            "SELECT * FROM client_credit_notes WHERE id = ?",
            (cur.lastrowid,),
        ).fetchone()
        updated_client = conn.execute(
            "SELECT * FROM clients WHERE code = ?",
            (real_code,),
        ).fetchone()
        return {
            "note": _credit_note_row_to_dict(note_row),
            "client": _client_row_to_dict(updated_client),
        }


def delete_client_credit_note(note_id: int) -> dict[str, Any] | None:
    """Deletes a credit note and reverses its effect on the client's balance."""
    with _get_connection() as conn:
        note_row = conn.execute(
            "SELECT * FROM client_credit_notes WHERE id = ?",
            (note_id,),
        ).fetchone()
        if not note_row:
            return None
        code = str(note_row["client_code"])
        amt = float(note_row["amount"])
        ntype = str(note_row["note_type"])
        client_row = conn.execute(
            "SELECT * FROM clients WHERE code = ?",
            (code,),
        ).fetchone()
        conn.execute("DELETE FROM client_credit_notes WHERE id = ?", (note_id,))
        if client_row:
            cur_balance = float(client_row["balance"])
            if ntype == "charge":
                new_balance = round(max(0.0, cur_balance - amt), 2)
            else:
                new_balance = round(cur_balance + amt, 2)
            latest = conn.execute(
                "SELECT created_at FROM client_credit_notes WHERE UPPER(client_code) = UPPER(?) ORDER BY id DESC LIMIT 1",
                (code,),
            ).fetchone()
            new_date = (str(latest["created_at"]) if latest else datetime.now().strftime("%Y-%m-%d %H:%M")) if new_balance > 0 else ""
            conn.execute(
                "UPDATE clients SET balance = ?, balance_updated_at = ? WHERE code = ?",
                (new_balance, new_date, code),
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM clients WHERE code = ?", (code,)).fetchone()
        return _client_row_to_dict(updated) if updated else None

