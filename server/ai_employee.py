from __future__ import annotations

import os
import re
import time
import unicodedata
import uuid
from collections import defaultdict
from typing import Any

import httpx

import database
import suppliers

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
PREFERRED_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
MODEL_PRIORITY = (
    PREFERRED_MODEL,
    "qwen2.5:3b",
    "llama3.2:latest",
    "qwen3.5:2b",
    "hermes3:latest",
    "llama3.2:1b",
    "qwen3.5:0.8b",
    "qwen2.5:0.5b",
)
MAX_HISTORY_MESSAGES = 12

_sessions: dict[str, list[dict[str, str]]] = defaultdict(list)
_session_context: dict[str, dict[str, Any]] = {}
_ollama_cache: tuple[float, bool, str] = (0.0, False, PREFERRED_MODEL)

SYSTEM_PROMPT = """Eres el compañero de mostrador de "RobotParts Pesados" (repuestos de camiones y vehículos pesados: Mack, Iveco, Fuller, Cummins, frenos de aire, diésel).
Habla en español natural, cercano y humano (como un colega de confianza).
Ayudas a conversar sobre clientes (cotizaciones, mensajes de WhatsApp, qué ofrecer), proveedores (comparar precios, teléfonos) e inventario (códigos, precios, stock, estanterías).
Usa SOLO los datos reales de los bloques [RESUMEN], [INVENTARIO VALERY], [PROVEEDORES] y [MEMORIA DE LA TIENDA]; nunca inventes precios, códigos ni stock. Responde claro y directo en 2 a 4 oraciones (o más si piden redactar un mensaje)."""


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


async def check_ollama_status(use_cache: bool = False) -> tuple[bool, str]:
    """Return (is_connected, active_model_name)."""
    global _ollama_cache
    now = time.monotonic()
    if use_cache and (now - _ollama_cache[0]) < 120.0 and _ollama_cache[1]:
        return _ollama_cache[1], _ollama_cache[2]
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(f"{OLLAMA_URL}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            if not models:
                _ollama_cache = (now, False, PREFERRED_MODEL)
                return False, PREFERRED_MODEL
            for pref in MODEL_PRIORITY:
                if pref in models:
                    _ollama_cache = (now, True, pref)
                    return True, pref
            for m in models:
                low = m.lower()
                if "embed" not in low and "vision" not in low:
                    _ollama_cache = (now, True, m)
                    return True, m
            _ollama_cache = (now, True, models[0])
            return True, models[0]
    except Exception:
        return False, PREFERRED_MODEL


def reset_session(session_id: str) -> None:
    _sessions.pop(session_id, None)
    _session_context.pop(session_id, None)


def try_handle_training_command(user_message: str) -> tuple[str, list[dict[str, Any]]] | None:
    """
    Allows training the AI and loading/updating inventory directly from chat:
    - 'Recuerda que ...' / 'Aprende que ...' / 'Nota: ...' -> saves store knowledge
    - 'Agrega pieza: Nombre, marca X, para Y, precio $100, stock 5' -> creates part
    - 'Cambia precio de SKU a $50' / 'Actualiza stock de SKU a 10' -> updates part
    """
    raw = user_message.strip()
    norm = _strip_accents(raw)

    # 1. Teach general store knowledge / rules
    teach_patterns = [
        r"^(?:recuerda|aprende|guarda|anota|entrena)\s+que\s+(.+)$",
        r"^(?:recuerda|aprende|guarda|anota|entrena|nota|informacion)\s*:\s*(.+)$",
    ]
    for pat in teach_patterns:
        m = re.match(pat, raw, flags=re.IGNORECASE | re.DOTALL)
        if m:
            note = m.group(1).strip()
            if len(note) < 3:
                return ("Dime qué información quieres que recuerde después de 'Recuerda que...'.", [])
            database.add_knowledge(note)
            return (
                f"¡Anotado! Guardé esta información en mi memoria permanente: «{note}». "
                "La usaré en todas mis respuestas a partir de ahora.",
                [],
            )

    # 2. Add a new truck part via chat
    add_match = re.match(
        r"^(?:agrega|agregar|registra|registrar|nueva|nuevo)\s+(?:pieza|repuesto)\s*:?\s*(.+)$",
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if add_match:
        body = add_match.group(1).strip()

        def extract_field(pattern: str, text: str) -> tuple[str | None, str]:
            found = re.search(pattern, text, flags=re.IGNORECASE)
            if not found:
                return None, text
            val = found.group(1).strip(" ,.;:")
            cleaned = (text[: found.start()] + " " + text[found.end() :]).strip()
            return val, cleaned

        price_str, body = extract_field(r"(?:precio(?:\s+de)?\s*\$?|\$)\s*(\d+(?:[.,]\d{1,2})?)", body)
        stock_str, body = extract_field(r"(?:stock(?:\s+de)?|cantidad(?:\s+de)?)\s*:?\s*(\d+)", body)
        if not stock_str:
            stock_str, body = extract_field(r"(\d+)\s+unidades?", body)
        sku_str, body = extract_field(r"sku\s*:?\s*([A-Za-z0-9\-_]+)", body)
        oem_str, body = extract_field(r"(?:oem|ref(?:erencia)?)\s*:?\s*([^,;.]+)", body)
        brand_str, body = extract_field(r"marca\s*:?\s*([^,;.]+)", body)
        loc_str, body = extract_field(r"(?:ubicaci[oó]n|estante|rack)\s*:?\s*([^,;.]+)", body)
        compat_str, body = extract_field(r"para\s+([^,;.]+)", body)

        name = re.sub(r"\s+", " ", body).strip(" ,.;:-")
        if not name:
            return (
                "Para agregar una pieza escríbeme algo como: "
                "'Agrega pieza: Turbo Holset HX40, marca Holset, para Cummins ISM, precio $650, stock 3'.",
                [],
            )

        price = float(price_str.replace(",", ".")) if price_str else 0.0
        stock = int(stock_str) if stock_str else 1
        sku = (sku_str or f"CAM-{uuid.uuid4().hex[:6]}").upper()
        if database.get_part_by_sku(sku):
            sku = f"{sku}-{uuid.uuid4().hex[:3].upper()}"

        created = database.create_part(
            {
                "sku": sku,
                "oem_ref": oem_str or "",
                "name": name,
                "category": "Repuestos Pesados",
                "brand": brand_str or "Genérico",
                "compatible_models": compat_str or "Vehículos pesados",
                "price": price,
                "stock": stock,
                "location": loc_str or "Bodega Principal",
                "description": "Registrado desde el chat.",
            }
        )
        return (
            f"¡Listo! Agregué '{created['name']}' al inventario (código Valery {created['sku']}) "
            f"a ${created['price']:.2f} con {created['stock']} en stock.",
            [created],
        )

    # 3. Update price, stock or shelf of an existing part by Valery code (any code that exists in the DB)
    if any(w in norm for w in ("cambia", "cambiar", "actualiza", "actualizar", "pon", "poner", "sube", "baja", "ubica", "ubicar", "mueve", "estanteria")):
        existing = None
        sku = ""
        for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-_/.]{2,}", raw):
            cand = database.get_part_by_sku(token.strip(".,;:"))
            if cand:
                existing, sku = cand, cand["sku"]
                break
        if existing:
            updates: dict[str, Any] = {}

            shelf_m = re.search(r"estanter[ií]a\s*(?:n[uú]mero|#|no\.?)?\s*(\d{1,2})", raw, re.IGNORECASE)
            if shelf_m:
                updates["shelf"] = shelf_m.group(1)
            code_m = re.search(r"c[oó]digo\s+(?:de\s+)?estante\s*:?\s*([A-Za-z0-9\-_/.]+)", raw, re.IGNORECASE)
            if code_m:
                updates["shelf_code"] = code_m.group(1).strip(".,;:")

            if not updates:
                if "precio" in norm or "$" in raw:
                    pm = re.search(r"(?:a\s*\$?|\$)\s*(\d+(?:[.,]\d{1,2})?)", raw)
                    if pm:
                        updates["price"] = float(pm.group(1).replace(",", "."))
                if "stock" in norm or "unidad" in norm or "cantidad" in norm:
                    sm = re.search(r"(?:stock|cantidad|a)\s*:?\s*(\d+)", norm)
                    if sm:
                        updates["stock"] = int(sm.group(1))
            if updates:
                updated = database.update_part(sku, updates)
                if updated:
                    shelf = _shelf_text(updated)
                    return (
                        f"¡Actualizado! {updated['name']} (código Valery {updated['sku']}): "
                        f"${updated['price']:.2f}, {updated['stock']} en stock"
                        f"{', ' + shelf if shelf else ''}.",
                        [updated],
                    )

    return None


def _format_knowledge_context() -> str:
    notes = database.list_knowledge()
    if not notes:
        return ""
    lines = ["[MEMORIA DE LA TIENDA]"]
    for item in notes[:10]:
        lines.append(f"- {item['note']}")
    return "\n".join(lines)


def _format_inventory_context(parts: list[dict[str, Any]]) -> str:
    if not parts:
        return "[INVENTARIO VALERY]\nSin coincidencias directas para esta consulta."
    lines = ["[INVENTARIO VALERY]"]
    for p in parts[:4]:
        estado = f"{p['stock']} disponibles" if p["stock"] > 0 else "AGOTADO (0)"
        shelf = _shelf_text(p)
        shelf_str = f" | Ubicación: {shelf}" if shelf else ""
        alt_str = f" | Alternos/OEM: {p['oem_ref']}" if p.get("oem_ref") else ""
        compat = f" | Aplica: {p['compatible_models']}" if p.get("compatible_models") else ""
        extra = f" | Notas: {p['description']}" if p.get("description") else ""
        counted = f" | Contado: {p['counted_at']}" if p.get("counted_at") else ""
        lines.append(
            f"- {p['name']} | Código Valery: {p['sku']}{alt_str} | Depto: {p['category']} | Marca: {p['brand']}"
            f"{compat} | Precio: ${p['price']:.2f} | Stock: {estado}{shelf_str}{counted}{extra}"
        )
    return "\n".join(lines)


def _format_suppliers_context(sup_items: list[dict[str, Any]]) -> str:
    if not sup_items:
        return "[PROVEEDORES]\nSin coincidencias directas para esta consulta."
    lines = ["[PROVEEDORES]"]
    for s in sup_items[:4]:
        price_str = f"${s['price']:.2f}" if float(s.get("price") or 0) > 0 else "Consultar"
        code_str = f" | Cód: {s['code']}" if s.get("code") else ""
        brand_str = f" | Marca: {s['brand']}" if s.get("brand") else ""
        exist_str = f" | Disp: {s['exist']}" if s.get("exist") else ""
        tel_str = f" | Tel: {s['contact']}" if s.get("contact") else ""
        src_str = f" | Lista: {s['source_file']}" if s.get("source_file") else ""
        lines.append(
            f"- Proveedor: {s['supplier_name']} | Pieza: {s['name']}{code_str}{brand_str}"
            f" | Precio: {price_str}{exist_str}{tel_str}{src_str}"
        )
    return "\n".join(lines)


def _format_store_summary(detailed: bool = False) -> str:
    inv = database.get_inventory_summary(recent_limit=5)
    sup = suppliers.get_suppliers_summary(top_limit=6)
    lines = [
        f"[RESUMEN] Valery: {inv['total_parts']} piezas ({inv['counted_count']} contadas, {inv['in_stock_count']} con stock). "
        f"Proveedores: {sup['total_items']} ítems de {sup['total_suppliers']} proveedores."
    ]
    if detailed:
        if inv["recent_counted"]:
            rec_txt = "; ".join(
                f"{r['name']} ({r['sku']}, stock {r['stock']}, est. {r['shelf'] or 'N/A'}, ${float(r['price']):.2f})"
                for r in inv["recent_counted"][:5]
            )
            lines.append(f"Contadas/con stock: {rec_txt}.")
        if sup["top_suppliers"]:
            sup_names = ", ".join(f"{s['name']} ({s['count']})" for s in sup["top_suppliers"][:6])
            lines.append(f"Principales proveedores: {sup_names}.")
    return "\n".join(lines)


def _is_greeting_or_store_question(text: str) -> bool:
    norm = _strip_accents(text)
    hints = (
        "hola", "buenas", "buenos", "gracias", "horario", "abren", "cierran",
        "direccion", "ubicados", "garantia", "pago", "zelle", "envio", "quien eres",
    )
    return any(h in norm for h in hints)


def _build_fallback_reply(user_message: str, parts: list[dict[str, Any]]) -> str:
    if parts:
        top = parts[0]
        if len(parts) == 1:
            stock_txt = (
                f"tenemos {top['stock']} unidades en {top['location']}"
                if top["stock"] > 0
                else "actualmente está agotado"
            )
            return (
                f"Encontré {top['name']} marca {top['brand']} (Ref. {top['oem_ref']}) "
                f"compatible con {top['compatible_models']}. Su precio es de ${top['price']:.2f} "
                f"y {stock_txt}."
            )
        summary = "; ".join(
            f"{p['name']} ({p['brand']}) a ${p['price']:.2f} "
            f"({'en stock: ' + str(p['stock']) if p['stock'] > 0 else 'agotado'})"
            for p in parts[:3]
        )
        return (
            f"Encontré {len(parts)} opciones en inventario para vehículos pesados: {summary}. "
            "Dime si necesitas detalles de alguna referencia OEM o compatibilidad específica."
        )
    return (
        "No encontré una pieza exacta en el inventario con esa descripción. "
        "Indícame el tipo de repuesto, el código OEM o el modelo de camión y motor "
        "(por ejemplo Cummins ISX, Detroit DD15, Freightliner Cascadia o Volvo D13)."
    )


def _shelf_text(p: dict[str, Any]) -> str:
    shelf = (p.get("shelf") or "").strip()
    code = (p.get("shelf_code") or "").strip()
    label = (p.get("shelf_name") or "").strip()
    if not shelf and not code and not label:
        return ""
    txt = f"estantería {shelf}" if shelf else "estantería por asignar"
    if code:
        txt += f", código de estante {code}"
    label = (p.get("shelf_name") or "").strip()
    if label:
        txt += f", rotulada en el estante como «{label}»"
    return txt


def _supplier_to_part_card(s: dict[str, Any]) -> dict[str, Any]:
    """Converts a supplier catalog item into the same card structure used by inventory parts."""
    exist_raw = str(s.get("exist") or "").strip()
    stock_val = int(exist_raw) if exist_raw.isdigit() else 1
    sup_name = (s.get("supplier_name") or "Proveedor").strip()
    contact = (s.get("contact") or "").strip()
    loc = f"Proveedor: {sup_name}" + (f" · Tel: {contact}" if contact else "")
    return {
        "sku": (s.get("code") or "PROVEEDOR").strip(),
        "oem_ref": "",
        "name": s["name"],
        "category": f"Por encargo · {sup_name}",
        "brand": (s.get("brand") or sup_name).strip(),
        "compatible_models": f"Proveedor: {sup_name}" + (f" · Tel: {contact}" if contact else ""),
        "price": float(s.get("price") or 0.0),
        "stock": stock_val,
        "location": loc,
        "description": f"Lista: {s.get('source_file', '')}".strip(),
        "shelf": "",
        "shelf_code": "",
        "shelf_name": "",
        "counted_at": "",
        "is_supplier": True,
        "supplier_name": sup_name,
        "contact": contact,
        "supplier_exist": exist_raw,
    }


def _format_supplier_options(sup_items: list[dict[str, Any]]) -> str:
    if not sup_items:
        return ""
    bits = []
    for s in sup_items[:3]:
        price_txt = f" a ${s['price']:.2f}" if s.get("price", 0) > 0 else ""
        code_txt = f" (cód. {s['code']})" if s.get("code") else ""
        exist_txt = f", disp. {s['exist']}" if s.get("exist") else ""
        contact_txt = f" [{s['contact']}]" if s.get("contact") else ""
        bits.append(f"{s['supplier_name']}: {s['name']}{code_txt}{price_txt}{exist_txt}{contact_txt}")
    return " Por encargo la puedes conseguir con: " + "; ".join(bits) + "."


def _build_human_fallback_reply(
    parts: list[dict[str, Any]],
    sup_matches: list[dict[str, Any]],
    user_message: str = "",
) -> str:
    """Warm, natural Spanish fallback when Ollama is offline."""
    norm = _strip_accents(user_message)
    if not parts and not sup_matches:
        if any(w in norm for w in ("cuantas", "cuantos", "resumen", "contad", "almacen", "proveedores")):
            inv = database.get_inventory_summary(recent_limit=5)
            sup = suppliers.get_suppliers_summary(top_limit=6)
            sup_names = ", ".join(s["name"] for s in sup["top_suppliers"][:5])
            return (
                f"Te cuento cómo vamos: en Valery tenemos {inv['total_parts']} piezas registradas "
                f"({inv['counted_count']} contadas físicamente y {inv['in_stock_count']} con stock disponible), "
                f"y en proveedores tenemos {sup['total_items']} artículos de {sup['total_suppliers']} proveedores "
                f"(como {sup_names}). ¿Quieres revisar alguna pieza o proveedor en específico?"
            )
        if any(w in norm for w in ("hola", "buenas", "buenos", "como estas", "que tal")):
            return (
                "¡Hola! Qué gusto saludarte. Aquí estoy pendiente del mostrador: "
                "podemos revisar piezas del inventario, comparar proveedores o preparar alguna cotización para un cliente. ¿Qué necesitas?"
            )
        return (
            "No vi coincidencias exactas con eso en el inventario ni en las listas de proveedores. "
            "Si me das un poquito más de detalle —como el código, el modelo de camión o el nombre del repuesto— lo buscamos enseguida."
        )

    if not parts and sup_matches:
        top = sup_matches[0]
        price_txt = f" a ${top['price']:.2f}" if float(top.get("price") or 0) > 0 else ""
        return (
            f"Esa pieza no la tenemos ahorita en nuestro inventario de Valery, pero buena noticia: "
            f"sí aparece por encargo con {top['supplier_name']} ({top['name']}{price_txt}). "
            f"Abajo te dejo las tarjetas de proveedores con los detalles para que compares."
        )

    top = parts[0]
    if len(parts) == 1:
        stock_txt = f"tenemos {top['stock']} disponibles" if top["stock"] > 0 else "horita está agotada"
        shelf = _shelf_text(top)
        loc_txt = f" en {shelf}" if shelf else ""
        sup_note = (
            f" Además te dejé {len(sup_matches)} opción(es) de proveedores abajo por si la necesitas por encargo."
            if sup_matches
            else ""
        )
        return (
            f"¡Sí la encontré! Tenemos {top['name']} (código Valery {top['sku']}) a ${top['price']:.2f}, "
            f"y {stock_txt}{loc_txt}.{sup_note}"
        )

    sup_note = f" y {len(sup_matches)} opciones de proveedores" if sup_matches else ""
    return (
        f"Mira, encontré {len(parts)} opciones en nuestro inventario{sup_note} — "
        f"la más cercana es {top['name']} (código {top['sku']}) a ${top['price']:.2f}. "
        f"Ahí abajo tienes las tarjetas; dime cuál le quieres ofrecer al cliente o si quieres que revisemos algún detalle."
    )


async def generate_employee_reply(
    session_id: str,
    user_message: str,
    matched_parts: list[dict[str, Any]],
) -> tuple[str, str, list[dict[str, Any]]]:
    """Return (reply_text, mode, parts_to_show)."""
    # 1. Check if the user is teaching the AI or updating inventory via chat
    command_result = try_handle_training_command(user_message)
    if command_result is not None:
        reply_text, cmd_parts = command_result
        return reply_text, "training", cmd_parts

    # 2. Gather matching suppliers + build combined visual cards (Valery + Suppliers)
    all_out_of_stock = not matched_parts or all(p.get("stock", 0) <= 0 for p in matched_parts[:3])
    sup_limit = 3 if all_out_of_stock else 2
    sup_matches = suppliers.search_suppliers(user_message, limit=sup_limit) if user_message.strip() else []
    sup_cards = [_supplier_to_part_card(s) for s in sup_matches]
    combined_cards = list(matched_parts) + sup_cards

    # Remember active parts/suppliers in this session so follow-up questions keep full context
    if matched_parts or sup_matches:
        _session_context[session_id] = {
            "parts": list(matched_parts),
            "suppliers": list(sup_matches),
        }
        ctx_parts = matched_parts
        ctx_suppliers = sup_matches
    else:
        prev = _session_context.get(session_id, {})
        ctx_parts = prev.get("parts", [])
        ctx_suppliers = prev.get("suppliers", [])

    # 3. Build rich, grounded live context for the active conversational AI (Ollama)
    history = _sessions[session_id]
    norm_u = _strip_accents(user_message)
    wants_summary = any(w in norm_u for w in ("almacen", "contad", "cuant", "resumen", "proveedores", "stock", "inventario"))
    context_sections = [
        SYSTEM_PROMPT,
        _format_store_summary(detailed=wants_summary or (not ctx_parts and not ctx_suppliers)),
    ]
    if ctx_parts:
        context_sections.append(_format_inventory_context(ctx_parts))
    if ctx_suppliers:
        context_sections.append(_format_suppliers_context(ctx_suppliers))
    knowledge_block = _format_knowledge_context()
    if knowledge_block:
        context_sections.append(knowledge_block)
    system_content = "\n\n".join(context_sections)

    is_online, model_name = await check_ollama_status(use_cache=True)
    if not is_online:
        reply = _build_human_fallback_reply(matched_parts, sup_matches, user_message=user_message)
        history.append({"role": "user", "content": user_message})
        history.append({"role": "assistant", "content": reply})
        _sessions[session_id] = history[-MAX_HISTORY_MESSAGES:]
        return reply, "valery", combined_cards

    messages: list[dict[str, str]] = [{"role": "system", "content": system_content}]
    messages.extend(history[-MAX_HISTORY_MESSAGES:])
    messages.append({"role": "user", "content": user_message})

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": model_name,
                    "messages": messages,
                    "stream": False,
                    "keep_alive": "20m",
                    "options": {
                        "temperature": 0.65,
                        "repeat_penalty": 1.15,
                        "num_predict": 200,
                        "num_ctx": 2048,
                    },
                },
            )
            resp.raise_for_status()
            data = resp.json()
            reply = (data.get("message", {}).get("content") or "").strip()
            mode = "ollama" if reply else "valery"
            if not reply:
                reply = _build_human_fallback_reply(matched_parts, sup_matches, user_message=user_message)
    except Exception as exc:
        print(f"[Ollama fallback] {exc!r}")
        reply = _build_human_fallback_reply(matched_parts, sup_matches, user_message=user_message)
        mode = "valery"

    history.append({"role": "user", "content": user_message})
    history.append({"role": "assistant", "content": reply})
    _sessions[session_id] = history[-MAX_HISTORY_MESSAGES:]
    return reply, mode, combined_cards
