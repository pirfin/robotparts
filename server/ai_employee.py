from __future__ import annotations

import os
import re
import unicodedata
import uuid
from collections import defaultdict
from typing import Any

import httpx

import database
import suppliers

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
PREFERRED_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:0.5b")
MAX_HISTORY_MESSAGES = 6

_sessions: dict[str, list[dict[str, str]]] = defaultdict(list)

SYSTEM_PROMPT = """Eres el empleado de mostrador de "RobotParts Pesados", tienda especializada EXCLUSIVAMENTE en repuestos para camiones y vehículos pesados (Mack, Iveco, Fuller, frenos de aire, motor diésel, etc.).
REGLAS ESTRICTAS:
1. Responde siempre en español, amable y directo (2 a 3 oraciones cortas).
2. Usa ÚNICAMENTE los productos reales del bloque [INVENTARIO VALERY] y las reglas de [MEMORIA DE LA TIENDA].
3. PROHIBIDO mencionar carros pequeños, autos normales o repuestos que no estén en [INVENTARIO VALERY].
4. Da siempre el nombre exacto de la pieza, código Valery, precio, stock y estantería real."""


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


async def check_ollama_status() -> tuple[bool, str]:
    """Return (is_connected, active_model_name)."""
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.get(f"{OLLAMA_URL}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            if not models:
                return False, PREFERRED_MODEL
            if PREFERRED_MODEL in models:
                return True, PREFERRED_MODEL
            for m in models:
                low = m.lower()
                if "embed" not in low and "vision" not in low:
                    return True, m
            return True, models[0]
    except Exception:
        return False, PREFERRED_MODEL


def reset_session(session_id: str) -> None:
    _sessions.pop(session_id, None)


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
        return "[INVENTARIO VALERY]\nSin coincidencias."
    lines = ["[INVENTARIO VALERY]"]
    for p in parts[:3]:
        estado = f"{p['stock']} disponibles" if p["stock"] > 0 else "AGOTADO (0)"
        extra = f" | {p['description']}" if p.get("description") else ""
        compat = f" | Modelo: {p['compatible_models']}" if p.get("compatible_models") else ""
        lines.append(
            f"- {p['name']} | Código: {p['sku']} | Depto: {p['category']} | Marca: {p['brand']}"
            f"{compat} | Precio: ${p['price']:.2f} | Stock: {estado}{extra}"
        )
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


def _build_valery_exact_reply(
    parts: list[dict[str, Any]],
    user_message: str = "",
) -> tuple[str, list[dict[str, Any]]]:
    """Builds a 100% accurate, zero-hallucination Spanish reply + combined Valery & supplier cards."""
    if not parts:
        sup_matches = suppliers.search_suppliers(user_message, limit=3) if user_message else []
        if sup_matches:
            sup_cards = [_supplier_to_part_card(s) for s in sup_matches]
            return (
                "No tenemos esa pieza en nuestro inventario de Valery, pero sí aparece en listas de proveedores."
                + _format_supplier_options(sup_matches),
                sup_cards,
            )
        return (
            "No encontré esa pieza en el inventario de Valery ni en las listas de proveedores. "
            "Indícame el nombre exacto del repuesto, código o camión/sistema "
            "(por ejemplo Mack, Iveco, Caja Fuller, frenos de aire o filtros de gasoil) para buscarlo.",
            [],
        )

    all_out_of_stock = all(p.get("stock", 0) <= 0 for p in parts[:3])
    sup_limit = 3 if all_out_of_stock else 2
    sup_matches = suppliers.search_suppliers(user_message, limit=sup_limit) if user_message else []
    # Cross-reference matched part's alternate codes (oem_ref / shelf_code / sku) in supplier catalogs
    if len(sup_matches) < sup_limit and parts:
        seen_sup = {(s.get("supplier_name"), s.get("code"), s.get("name")) for s in sup_matches}
        alt_queries: list[str] = []
        for p in parts[:2]:
            if p.get("oem_ref"):
                alt_queries.extend(c.strip() for c in re.split(r"[/,;|]+", p["oem_ref"]) if len(c.strip()) >= 3)
            if p.get("shelf_code") and len(p["shelf_code"].strip()) >= 3:
                alt_queries.append(p["shelf_code"].strip())
            if p.get("sku") and len(p["sku"].strip()) >= 3:
                alt_queries.append(p["sku"].strip())
        for aq in dict.fromkeys(alt_queries):
            if len(sup_matches) >= sup_limit:
                break
            for s in suppliers.search_suppliers(aq, limit=sup_limit):
                key = (s.get("supplier_name"), s.get("code"), s.get("name"))
                if key not in seen_sup:
                    seen_sup.add(key)
                    sup_matches.append(s)
                    if len(sup_matches) >= sup_limit:
                        break
    sup_cards = [_supplier_to_part_card(s) for s in sup_matches]
    sup_suffix = _format_supplier_options(sup_matches) if (all_out_of_stock and sup_matches) else ""
    combined_cards = list(parts) + sup_cards

    if len(parts) == 1:
        p = parts[0]
        stock_txt = f"tenemos {p['stock']} disponibles" if p["stock"] > 0 else "actualmente está agotado"
        shelf = _shelf_text(p)
        loc_txt = f" Está en {shelf}." if shelf else ""
        alt_txt = f", alternos: {p['oem_ref']}" if p.get("oem_ref") else ""
        extra = f" ({p['description']})" if p.get("description") else ""
        return (
            f"Sí, tenemos {p['name']} (código Valery {p['sku']}{alt_txt}, departamento {p['category']}). "
            f"Su precio es ${p['price']:.2f}{extra} y {stock_txt}.{loc_txt}{sup_suffix}",
            combined_cards,
        )

    lines = [f"Encontré {len(parts)} opciones en el inventario:"]
    for p in parts[:3]:
        stock_txt = f"{p['stock']} en stock" if p["stock"] > 0 else "agotado"
        shelf = _shelf_text(p)
        shelf_part = f", {shelf}" if shelf else ""
        alt_part = f", alt. {p['oem_ref'].split(' / ')[0]}" if p.get("oem_ref") else ""
        lines.append(
            f"{p['name']} (código Valery {p['sku']}{alt_part}) a ${p['price']:.2f}, {stock_txt}{shelf_part}."
        )
    return " ".join(lines) + sup_suffix, combined_cards


def _format_client_line(c: dict[str, Any]) -> str:
    rif = f" (RIF {c['rif']})" if c.get("rif") else ""
    phone = f" · Tel: {c['phone']}" if c.get("phone") else ""
    if c.get("has_credit"):
        bits = ["CRÉDITO: SÍ"]
        if c.get("credit_limit", 0) > 0:
            bits.append(f"límite ${c['credit_limit']:.2f}")
        if c.get("credit_days", 0) > 0:
            bits.append(f"{c['credit_days']} días")
        if c.get("balance", 0) > 0:
            bits.append(f"saldo pendiente ${c['balance']:.2f}")
        credit_txt = " — " + ", ".join(bits)
    else:
        credit_txt = " — Sin crédito (contado)"
    return f"{c['name']}{rif}{credit_txt}{phone}"


def try_handle_client_query(user_message: str) -> tuple[str, list[dict[str, Any]]] | None:
    """Answers questions about Valery clients and who has credit with the store.
    Returns (reply_text, client_cards) or None.
    """
    norm = _strip_accents(user_message.strip())
    client_keywords = (
        "cliente", "clientes", "credito", "creditos", "fiado", "fiar", "fiarle",
        "debe", "deuda", "deudas", "saldo", "cuentas por cobrar", "estado de cuenta",
        "rif", "cedula", "telefono de", "direccion de", "contacto de", "notas de",
    )
    if not any(kw in norm for kw in client_keywords):
        return None

    total = database.count_clients()
    credit_total = database.count_credit_clients()
    if total == 0:
        return (
            "Aún no hay clientes cargados desde Valery. Ve a la pestaña «Clientes y Crédito» en RobotParts PC "
            "para importarlos o crear un cliente nuevo.",
            [],
        )

    # Check if asking for the general list of clients with credit or debt
    words = re.findall(r"[a-z0-9]+", norm)
    non_generic = [
        w for w in words
        if len(w) >= 3 and w not in (
            "que", "cual", "cuales", "quien", "quienes", "tienen", "tiene", "clientes", "cliente",
            "con", "sin", "credito", "creditos", "nosotros", "lista", "mostrar", "muestrame",
            "dime", "todos", "todas", "cuantos", "hay", "para", "los", "las", "del", "valery",
            "manejan", "aprobado", "autorizado", "activo", "activos", "deben", "debe", "deuda",
            "deudas", "saldo", "pendiente", "fiado", "fiar", "notas", "estado", "cuenta",
        )
    ]
    asks_debt_list = (
        any(p in norm for p in ("quienes deben", "clientes con deuda", "clientes que deben", "cuentas por cobrar", "quien debe"))
        and len(non_generic) == 0
    )
    if asks_debt_list:
        debt_clients = database.list_clients(only_debt=True, limit=8)
        if not debt_clients:
            return "Actualmente no hay clientes con deuda pendiente.", []
        return (
            f"Aquí tienes los clientes con mayor deuda pendiente ({len(debt_clients)} mostrados):",
            debt_clients,
        )

    asks_credit_list = (
        any(p in norm for p in ("que clientes", "cuales clientes", "quienes tienen credito", "clientes con credito", "clientes a credito", "lista de clientes", "cuantos clientes", "tienen credito"))
        and len(non_generic) == 0
    )
    if asks_credit_list:
        credit_clients = database.list_clients(only_credit=True, limit=8)
        if not credit_clients:
            return f"Hay {total} clientes cargados, pero ninguno aparece marcado con crédito activo.", []
        return (
            f"Tenemos {credit_total} clientes con crédito (de {total} clientes en total). Aquí tienes los principales:",
            credit_clients,
        )

    # Specific client lookup
    only_credit = "con credito" in norm and "tiene credito" not in norm
    matches = database.search_clients(user_message, only_credit=only_credit, limit=5)
    if not matches:
        return (
            f"No encontré ningún cliente con esa búsqueda entre los {total} clientes registrados. "
            "Prueba con el nombre del cliente, código o cédula/RIF.",
            [],
        )
    if len(matches) == 1:
        return _format_client_line(matches[0]), matches
    return (
        f"Encontré {len(matches)} clientes que coinciden con tu búsqueda:",
        matches[:5],
    )


async def generate_employee_reply(
    session_id: str,
    user_message: str,
    matched_parts: list[dict[str, Any]],
) -> tuple[str, str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (reply_text, mode, parts_to_show, clients_to_show)."""
    # 1. Check if the user is teaching the AI or updating inventory via chat
    command_result = try_handle_training_command(user_message)
    if command_result is not None:
        reply_text, cmd_parts = command_result
        return reply_text, "training", cmd_parts, []

    # 1b. Check if the user is asking about Valery clients or credit
    client_result = try_handle_client_query(user_message)
    if client_result is not None:
        client_reply, client_cards = client_result
        return client_reply, "valery", [], client_cards

    # 2. If real Valery parts matched, answer with 100% exact Valery prices/stock + supplier cards
    if matched_parts:
        reply, cards = _build_valery_exact_reply(matched_parts, user_message=user_message)
        return reply, "valery", cards, []

    # 3. If no inventory parts matched (and not a greeting/store question), check clients & suppliers
    if not _is_greeting_or_store_question(user_message):
        sup_matches = suppliers.search_suppliers(user_message, limit=5) if user_message else []
        if sup_matches:
            reply, cards = _build_valery_exact_reply([], user_message=user_message)
            return reply, "valery", cards, []

        # No inventory parts AND no supplier parts matched -> check if user is asking about a client by name/RIF!
        client_matches = database.search_clients(user_message, limit=5)
        if client_matches:
            if len(client_matches) == 1:
                return _format_client_line(client_matches[0]), "valery", [], client_matches
            return (
                f"Encontré {len(client_matches)} clientes que coinciden con «{user_message.strip()}»:",
                "valery",
                [],
                client_matches,
            )

        reply, cards = _build_valery_exact_reply([], user_message=user_message)
        return reply, "valery", cards, []

    # 4. Greetings & store policy questions -> Ollama using [MEMORIA DE LA TIENDA]
    history = _sessions[session_id]
    knowledge_block = _format_knowledge_context()

    system_content = SYSTEM_PROMPT
    if knowledge_block:
        system_content += f"\n\n{knowledge_block}"

    is_online, model_name = await check_ollama_status()
    if not is_online:
        return (
            "¡Hola! Soy el asistente de RobotParts Pesados. Pregúntame por cualquier repuesto de camión "
            "de tu inventario, proveedores o cualquier cliente y su crédito.",
            "valery",
            [],
            [],
        )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_content}]
    messages.extend(history[-MAX_HISTORY_MESSAGES:])
    messages.append({"role": "user", "content": user_message})

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": model_name,
                    "messages": messages,
                    "stream": False,
                    "keep_alive": "15m",
                    "options": {
                        "temperature": 0.4,
                        "repeat_penalty": 1.25,
                        "num_predict": 120,
                        "num_ctx": 2048,
                    },
                },
            )
            resp.raise_for_status()
            data = resp.json()
            reply = (data.get("message", {}).get("content") or "").strip()
            mode = "ollama" if reply else "valery"
            if not reply:
                reply = "¡Hola! ¿Qué repuesto de camión o cliente necesitas consultar hoy?"
    except Exception as exc:
        print(f"[Ollama fallback] {exc!r}")
        reply = "¡Hola! ¿Qué repuesto de camión o cliente necesitas consultar hoy?"
        mode = "valery"

    history.append({"role": "user", "content": user_message})
    history.append({"role": "assistant", "content": reply})
    _sessions[session_id] = history[-MAX_HISTORY_MESSAGES:]
    return reply, mode, [], []
