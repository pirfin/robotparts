from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import database

SERVER_DIR = Path(__file__).parent
FIREBIRD25_DIR = SERVER_DIR / "firebird25"
META_FILE = SERVER_DIR / "app_meta.json"


def _load_meta() -> dict[str, Any]:
    if META_FILE.exists():
        try:
            return json.loads(META_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_meta(data: dict[str, Any]) -> None:
    META_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def save_last_gdk_path(path: str | Path) -> None:
    meta = _load_meta()
    meta["last_gdk_path"] = str(Path(path).resolve())
    _save_meta(meta)


def get_last_gdk_path() -> str:
    # 1. Prefer newest .gdk file placed in datos/valery_gdk/
    gdk_folder = SERVER_DIR.parent / "datos" / "valery_gdk"
    if gdk_folder.exists():
        gdks = sorted(
            (p for p in gdk_folder.iterdir() if p.is_file() and p.suffix.lower() in (".gdk", ".gbk")),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if gdks:
            return str(gdks[0])
    # 2. Fall back to last imported path
    meta = _load_meta()
    saved = meta.get("last_gdk_path", "")
    if saved and Path(saved).exists():
        return saved
    default_d = Path(r"d:\valery3_2026_11_27_15_22.gdk")
    if default_d.exists():
        return str(default_d)
    return ""


def _sql_escape(text: str, max_len: int) -> str:
    clean = (text or "").replace("\r", " ").replace("\n", " ").strip()[:max_len]
    return clean.replace("'", "''")


def export_valery_gdk(
    base_gdk_path: str | Path,
    output_gdk_path: str | Path,
    only_modified: bool = False,
) -> dict[str, Any]:
    """
    Restores a base Valery 3 .gdk using Firebird 2.5 embedded, applies updated
    prices, physical stock counts, shelf numbers, shelf codes, and shelf names
    from inventory.db, and re-packs a native Firebird 2.5 (v9) .gdk backup.
    """
    base_path = Path(base_gdk_path)
    out_path = Path(output_gdk_path)
    if not base_path.exists():
        raise FileNotFoundError(f"No se encontró el respaldo base .gdk: {base_path}")

    fb25 = FIREBIRD25_DIR.resolve()
    gbak = fb25 / "gbak.exe"
    isql = fb25 / "isql.exe"
    if not gbak.exists() or not isql.exists():
        raise RuntimeError("Falta Firebird 2.5 portátil en server/firebird25/ para exportar .gdk.")

    env = os.environ.copy()
    env["FIREBIRD"] = str(fb25)
    env["FIREBIRD_LOCK"] = str(fb25)
    env["PATH"] = f"{fb25};{env.get('PATH', '')}"
    no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    parts = database.list_parts()
    sql_lines: list[str] = ["SET AUTODDL OFF;"]
    updated_parts = 0
    updated_locations = 0
    updated_counts = 0

    for p in parts:
        sku = (p.get("sku") or "").strip()
        if not sku:
            continue
        has_shelf = bool((p.get("shelf") or "").strip() or (p.get("shelf_code") or "").strip() or (p.get("shelf_name") or "").strip())
        has_count = bool((p.get("counted_at") or "").strip())

        if only_modified and not (has_shelf or has_count):
            continue

        sku_sql = _sql_escape(sku, 64)
        price = float(p.get("price") or 0.0)
        stock = max(0, int(p.get("stock") or 0))

        # Update price in PRODUCTOS_TERMINADOS
        if price > 0:
            sql_lines.append(
                f"UPDATE PRODUCTOS_TERMINADOS SET PRECIO_MAXIMO = {price:.2f} "
                f"WHERE CODIGO_PRODUCTO = '{sku_sql}';"
            )

        # Build shelf / location updates for PRODUCTOS_TERMINADOS_DEPOSITOS
        dep_sets: list[str] = []
        if has_count or not only_modified:
            dep_sets.append(f"EXISTENCIA_ACTUAL = {stock}")
            if has_count:
                updated_counts += 1

        if has_shelf:
            shelf_num = (p.get("shelf") or "").strip()
            shelf_code = (p.get("shelf_code") or "").strip()
            shelf_name = (p.get("shelf_name") or "").strip()
            ub1_parts = []
            if shelf_num:
                ub1_parts.append(f"EST {shelf_num}")
            if shelf_code:
                ub1_parts.append(shelf_code)
            ub1 = _sql_escape(" ".join(ub1_parts), 20)
            ub2 = _sql_escape(shelf_name, 20)
            if ub1:
                dep_sets.append(f"UBICACION_1 = '{ub1}'")
            if ub2:
                dep_sets.append(f"UBICACION_2 = '{ub2}'")
            updated_locations += 1

        if dep_sets:
            sql_lines.append(
                f"UPDATE PRODUCTOS_TERMINADOS_DEPOSITOS SET {', '.join(dep_sets)} "
                f"WHERE PRODUCTO_CODIGO = '{sku_sql}' AND DEPOSITO_CODIGO = '01';"
            )
        updated_parts += 1

    sql_lines.append("COMMIT;")

    with tempfile.TemporaryDirectory(prefix="valery_export_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        tmp_fdb = tmp_path / "valery_export.fdb"
        sql_file = tmp_path / "updates.sql"
        sql_file.write_text("\n".join(sql_lines), encoding="cp1252", errors="replace")

        # 1. Restore base .gdk with Firebird 2.5
        p1 = subprocess.run(
            [str(gbak), "-rep", "-user", "SYSDBA", str(base_path), str(tmp_fdb)],
            env=env,
            capture_output=True,
            text=True,
            creationflags=no_win,
        )
        if not tmp_fdb.exists() or tmp_fdb.stat().st_size == 0:
            detail = (p1.stderr or p1.stdout or "Error al restaurar .gdk base").strip()
            raise RuntimeError(f"Error al preparar base Valery: {detail[:300]}")

        # 2. Apply SQL updates via isql.exe (Firebird 2.5)
        p2 = subprocess.run(
            [str(isql), "-user", "SYSDBA", "-ch", "WIN1252", "-i", str(sql_file), str(tmp_fdb)],
            env=env,
            capture_output=True,
            text=True,
            creationflags=no_win,
        )
        if p2.returncode != 0:
            detail = (p2.stderr or p2.stdout or "Error aplicando cambios SQL").strip()
            raise RuntimeError(f"Error al actualizar datos en Valery: {detail[:300]}")

        # 3. Backup back to native Firebird 2.5 .gdk
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if out_path.exists():
            out_path.unlink()
        p3 = subprocess.run(
            [str(gbak), "-b", "-user", "SYSDBA", str(tmp_fdb), str(out_path)],
            env=env,
            capture_output=True,
            text=True,
            creationflags=no_win,
        )
        if not out_path.exists() or out_path.stat().st_size == 0:
            detail = (p3.stderr or p3.stdout or "Error generando .gdk").strip()
            raise RuntimeError(f"Error al generar el archivo .gdk: {detail[:300]}")

    save_last_gdk_path(base_path)
    return {
        "output_path": str(out_path),
        "size_mb": round(out_path.stat().st_size / (1024 * 1024), 1),
        "parts_processed": updated_parts,
        "locations_updated": updated_locations,
        "counts_updated": updated_counts,
    }
