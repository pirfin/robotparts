from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import struct
import subprocess
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import database

FIREBIRD_DIR = Path(__file__).parent / "firebird"


def _norm_key(key: str) -> str:
    nfkd = unicodedata.normalize("NFKD", key.strip().lower())
    clean = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", clean)


def _parse_float(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return 0.0
    text = re.sub(r"[^\d.,\-]", "", text)
    if not text:
        return 0.0
    # Handle European/LatAm decimal comma (e.g., 1.250,50 or 38,50)
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        parts = text.split(",")
        if len(parts[-1]) <= 2:
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")
    try:
        return max(0.0, float(text))
    except ValueError:
        return 0.0


def _parse_int(value: Any) -> int:
    return max(0, int(round(_parse_float(value))))


def _map_record(raw: dict[str, Any], index: int) -> dict[str, Any] | None:
    norm_map = {_norm_key(str(k)): v for k, v in raw.items() if k is not None}

    def pick(*aliases: str) -> str:
        for alias in aliases:
            for k, v in norm_map.items():
                if k == alias or alias in k:
                    val = str(v).strip() if v is not None else ""
                    if val:
                        return val
        return ""

    sku = pick("sku", "codigo", "cod", "code", "idpieza", "codart", "referencia", "ref", "parte", "partno")
    name = pick("nombre", "name", "descripcion", "desc", "articulo", "producto", "pieza", "repuesto", "detalle")
    oem = pick("oem", "oemref", "refcruzada", "equivalente", "numerooem", "referencia")
    brand = pick("marca", "brand", "fabricante", "maker") or "Genérico"
    category = pick("categoria", "category", "linea", "grupo", "familia", "departamento") or "Repuestos Pesados"
    compatible = pick("compatible", "modelos", "modelo", "aplicacion", "camion", "vehiculo", "motor")
    location = pick("ubicacion", "location", "estante", "rack", "pasillo", "almacen", "bodega")
    description = pick("notas", "observacion", "description", "especificacion", "comentario")

    price_raw = pick("precio", "price", "pvp", "venta", "precioventa", "valor", "costo", "monto")
    stock_raw = pick("stock", "existencia", "existencias", "cantidad", "cant", "disponible", "inventario", "qty")

    if not name and not sku:
        return None
    if not name:
        name = sku
    if not sku:
        sku = f"DMK-{index:04d}"

    return {
        "sku": sku.upper()[:64],
        "oem_ref": oem[:120],
        "name": name[:180],
        "category": category[:80],
        "brand": brand[:80],
        "compatible_models": compatible[:240],
        "price": _parse_float(price_raw),
        "stock": _parse_int(stock_raw),
        "location": location[:80],
        "description": description[:300],
    }


def _decode_text(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("latin-1", errors="ignore")


def _extract_from_sqlite(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        for table in tables:
            rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
            if not rows:
                continue
            sample_keys = {_norm_key(k) for k in rows[0].keys()}
            if any(
                hint in k
                for k in sample_keys
                for hint in ("precio", "price", "codigo", "sku", "nombre", "descripcion", "articulo", "stock")
            ):
                records.extend(dict(r) for r in rows)
                break
    return records


def _extract_from_dbf(raw_bytes: bytes) -> list[dict[str, Any]]:
    if len(raw_bytes) < 32:
        return []
    num_records, header_len, record_len = struct.unpack("<IHH", raw_bytes[4:12])
    if header_len < 33 or record_len < 2 or header_len > len(raw_bytes):
        return []

    fields: list[tuple[str, str, int]] = []
    offset = 32
    while offset + 32 <= header_len and raw_bytes[offset] != 0x0D:
        desc = raw_bytes[offset : offset + 32]
        name = desc[:11].split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
        ftype = chr(desc[11])
        flen = desc[16]
        fields.append((name, ftype, flen))
        offset += 32

    records: list[dict[str, Any]] = []
    pos = header_len
    for _ in range(num_records):
        if pos + record_len > len(raw_bytes):
            break
        rec = raw_bytes[pos : pos + record_len]
        pos += record_len
        if rec[0:1] == b"*":  # deleted record
            continue
        cur = 1
        row: dict[str, Any] = {}
        for fname, _, flen in fields:
            val = rec[cur : cur + flen].decode("cp1252", errors="ignore").strip()
            row[fname] = val
            cur += flen
        records.append(row)
    return records


def _extract_from_json(text: str) -> list[dict[str, Any]]:
    data = json.loads(text)
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for val in data.values():
            if isinstance(val, list) and val and isinstance(val[0], dict):
                return val
    return []


def _extract_from_xml(text: str) -> list[dict[str, Any]]:
    root = ET.fromstring(text)
    records: list[dict[str, Any]] = []
    for elem in root.iter():
        children = list(elem)
        if len(children) >= 2 and all(len(list(c)) == 0 for c in children):
            row = {c.tag.split("}")[-1]: (c.text or "").strip() for c in children}
            if row:
                records.append(row)
    return records


def _extract_from_delimited_text(text: str) -> list[dict[str, Any]]:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return []

    sample = "\n".join(lines[:10])
    delimiter = ","
    for cand in (";", "\t", "|", ","):
        if sample.count(cand) >= len(lines[:10]):
            delimiter = cand
            break

    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    if reader.fieldnames and len(reader.fieldnames) >= 2:
        return [dict(row) for row in reader if any((v or "").strip() for v in row.values())]
    return []


def _extract_from_valery_fdb(fdb_path: Path) -> list[dict[str, Any]]:
    from firebird.driver import connect, driver_config

    fb_dir = FIREBIRD_DIR.resolve()
    os.environ["FIREBIRD"] = str(fb_dir)
    os.environ["FIREBIRD_LOCK"] = str(fb_dir)
    driver_config.fb_client_library.value = str(fb_dir / "fbclient.dll")

    records: list[dict[str, Any]] = []
    with connect(str(fdb_path.resolve()), user="SYSDBA", charset="WIN1252") as con:
        cur = con.cursor()

        # 1. Departments map (fast single scan)
        cur.execute("SELECT CODIGO, NOMBRE FROM DEPARTAMENTOS")
        dept_map = {
            (r[0] or "").strip(): (r[1] or "").strip()
            for r in cur.fetchall()
            if r[0] is not None
        }

        # 2. Warehouse stock & location map (fast single scan, no unindexed JOIN)
        cur.execute(
            "SELECT PRODUCTO_CODIGO, EXISTENCIA_ACTUAL, UBICACION_1 "
            "FROM PRODUCTOS_TERMINADOS_DEPOSITOS"
        )
        stock_map: dict[str, float] = {}
        loc_map: dict[str, str] = {}
        for cod, ex, ub in cur.fetchall():
            if not cod:
                continue
            key = str(cod).strip().upper()
            stock_map[key] = stock_map.get(key, 0.0) + float(ex or 0.0)
            ub_clean = (ub or "").strip()
            if ub_clean and key not in loc_map:
                loc_map[key] = ub_clean

        # 2b. Alternate / equivalent codes from PRODUCTOS_EQUIVALENTES (if present)
        alt_codes_map: dict[str, list[str]] = {}
        try:
            cur.execute("SELECT * FROM PRODUCTOS_EQUIVALENTES")
            eq_cols = [d[0].strip().upper() for d in (cur.description or [])]
            prod_idx = next(
                (i for i, c in enumerate(eq_cols) if c in ("PRODUCTO_CODIGO", "CODIGO_PRODUCTO", "CODIGO_ARTICULO")),
                None,
            )
            alt_indices = [
                i
                for i, c in enumerate(eq_cols)
                if i != prod_idx
                and any(k in c for k in ("EQUIV", "ALTERN", "REFER", "CODIGO", "BARRA"))
                and "TIPO" not in c
            ]
            if prod_idx is not None and alt_indices:
                for eq_row in cur.fetchall():
                    pkey = str(eq_row[prod_idx] or "").strip().upper()
                    if not pkey:
                        continue
                    bucket = alt_codes_map.setdefault(pkey, [])
                    for ai in alt_indices:
                        val = str(eq_row[ai] or "").strip()
                        if val and val.upper() != pkey and val not in bucket:
                            bucket.append(val)
        except Exception:
            pass

        # 3. Finished products (fast single scan)
        cur.execute(
            """
            SELECT
                CODIGO_PRODUCTO,
                NOMBRE,
                REFERENCIA,
                MARCA,
                MODELO,
                DEPARTAMENTO_CODIGO,
                PRECIO_MAXIMO,
                PRECIO_OFERTA,
                PRECIO_MAYOR,
                PRECIO_MINIMO,
                ESTATUS,
                REFERENCIA_TMP
            FROM PRODUCTOS_TERMINADOS
            """
        )
        for row in cur.fetchall():
            estatus = (row[10] or "A").strip().upper()
            if estatus == "I":
                continue
            sku = (row[0] or "").strip().upper()
            name = (row[1] or "").strip()
            if not sku or not name:
                continue
            ref_list: list[str] = []
            for raw_ref in (row[2], row[11], *alt_codes_map.get(sku, [])):
                r_clean = str(raw_ref or "").strip()
                if r_clean and r_clean.upper() != sku and r_clean not in ref_list:
                    ref_list.append(r_clean)
            ref = " / ".join(ref_list)
            brand = (row[3] or "").strip() or "Genérico"
            model = (row[4] or "").strip()
            dept_code = (row[5] or "").strip()
            category = dept_map.get(dept_code, "") or "Repuestos Pesados"
            p_max = float(row[6] or 0.0)
            p_ofe = float(row[7] or 0.0)
            p_may = float(row[8] or 0.0)
            p_min = float(row[9] or 0.0)
            price = p_max if p_max > 0 else (p_ofe or p_may or p_min)
            stock = max(0, int(round(stock_map.get(sku, 0.0))))
            location = loc_map.get(sku, "")

            price_notes = []
            if p_ofe > 0 and p_ofe != price:
                price_notes.append(f"Oferta: ${p_ofe:.2f}")
            if p_may > 0 and p_may != price:
                price_notes.append(f"Mayor: ${p_may:.2f}")

            records.append(
                {
                    "sku": sku[:64],
                    "oem_ref": ref[:300],
                    "name": name[:180],
                    "category": category[:80],
                    "brand": brand[:80],
                    "compatible_models": model[:240],
                    "price": round(price, 2),
                    "stock": stock,
                    "location": location[:80],
                    "description": " | ".join(price_notes)[:300],
                }
            )
    return records


def _import_valery_gdk(path: Path, replace_all: bool = False) -> dict[str, Any]:
    gbak = FIREBIRD_DIR / "gbak.exe"
    if not gbak.exists():
        raise RuntimeError(
            "No se encontró Firebird portátil en server/firebird/gbak.exe para leer respaldos .gdk."
        )

    fb_dir = FIREBIRD_DIR.resolve()
    env = os.environ.copy()
    env["FIREBIRD"] = str(fb_dir)
    env["FIREBIRD_LOCK"] = str(fb_dir)

    with tempfile.TemporaryDirectory(prefix="valery_") as tmp_dir:
        tmp_fdb = Path(tmp_dir) / "valery_restore.fdb"
        proc = subprocess.run(
            [str(gbak), "-rep", "-user", "SYSDBA", "-i", "-n", str(path), str(tmp_fdb)],
            env=env,
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not tmp_fdb.exists() or tmp_fdb.stat().st_size == 0:
            detail = (proc.stderr or proc.stdout or "Error desconocido").strip()
            raise RuntimeError(f"No se pudo restaurar el respaldo Valery .gdk: {detail[:300]}")

        mapped_records = _extract_from_valery_fdb(tmp_fdb)

    if not mapped_records:
        raise ValueError("El respaldo Valery .gdk se restauró pero no contenía productos activos.")

    created, updated = database.bulk_upsert_parts(mapped_records, replace_all=replace_all)
    try:
        import exporter
        exporter.save_last_gdk_path(path)
    except Exception:
        pass
    return {
        "format": "Valery 3 (Firebird .gdk)",
        "created": created,
        "updated": updated,
        "skipped": 0,
        "total_processed": created + updated,
    }


def import_inventory_file(file_path: str | Path, replace_all: bool = False) -> dict[str, Any]:
    """
    Imports parts from .gdk (Valery Firebird), .dmk, .csv, .txt, .json, .xml, .dbf, or .sqlite files.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"No se encontró el archivo: {path}")

    with path.open("rb") as f:
        magic = f.read(16)
    if not magic:
        raise ValueError("El archivo está vacío.")

    # 0. Valery / Firebird gbak backup (.gdk / .gbk)
    if magic[:2] == b"\x00\x02" or path.suffix.lower() in (".gdk", ".gbk"):
        return _import_valery_gdk(path, replace_all=replace_all)

    # 0b. Already-restored Firebird database (.fdb)
    if path.suffix.lower() == ".fdb":
        mapped_records = _extract_from_valery_fdb(path)
        created, updated = database.bulk_upsert_parts(mapped_records, replace_all=replace_all)
        return {
            "format": "Valery 3 (Firebird .fdb)",
            "created": created,
            "updated": updated,
            "skipped": 0,
            "total_processed": created + updated,
        }

    raw_bytes = path.read_bytes()
    detected_format = "desconocido"
    raw_records: list[dict[str, Any]] = []

    # 1. SQLite
    if raw_bytes.startswith(b"SQLite format 3\x00"):
        detected_format = "SQLite"
        raw_records = _extract_from_sqlite(path)
    # 2. DBF / dBase / FoxPro
    elif raw_bytes[0] in (0x03, 0x04, 0x05, 0x30, 0x31, 0x83, 0x8B, 0xF5):
        dbf_rows = _extract_from_dbf(raw_bytes)
        if dbf_rows:
            detected_format = "DBF"
            raw_records = dbf_rows

    # 3. Text-based formats (JSON, XML, CSV/TSV/DMK delimited)
    if not raw_records:
        text = _decode_text(raw_bytes).strip()
        if text.startswith("{") or text.startswith("["):
            try:
                raw_records = _extract_from_json(text)
                if raw_records:
                    detected_format = "JSON"
            except Exception:
                pass

        if not raw_records and text.startswith("<"):
            try:
                raw_records = _extract_from_xml(text)
                if raw_records:
                    detected_format = "XML"
            except Exception:
                pass

        if not raw_records:
            raw_records = _extract_from_delimited_text(text)
            if raw_records:
                detected_format = "Texto delimitado"

    if not raw_records:
        header_hex = raw_bytes[:16].hex(" ")
        raise ValueError(
            "No se pudo reconocer automáticamente la estructura interna de este archivo "
            f"(cabecera: {header_hex})."
        )

    mapped_list: list[dict[str, Any]] = []
    skipped_count = 0
    for idx, rec in enumerate(raw_records, start=1):
        mapped = _map_record(rec, idx)
        if not mapped:
            skipped_count += 1
            continue
        mapped_list.append(mapped)

    created_count, updated_count = database.bulk_upsert_parts(mapped_list, replace_all=replace_all)
    return {
        "format": detected_format,
        "created": created_count,
        "updated": updated_count,
        "skipped": skipped_count,
        "total_processed": created_count + updated_count,
    }
