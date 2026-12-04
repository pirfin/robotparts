from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import ai_employee
import database
import slang_glossary
import suppliers
from discovery import DiscoveryResponder

_discovery = DiscoveryResponder(api_port=8000)


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.init_db()
    suppliers.start_background_sync()
    _discovery.start()
    try:
        yield
    finally:
        _discovery.stop()


app = FastAPI(
    title="RobotParts Pesados - Servidor IA",
    description="API local de empleado IA e inventario de repuestos para camiones y vehículos pesados.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    session_id: str = Field(default="android-default", min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=1500)


class ResetRequest(BaseModel):
    session_id: str = Field(default="android-default")


class PartCreate(BaseModel):
    sku: str = Field(..., min_length=2)
    oem_ref: str = ""
    name: str = Field(..., min_length=2)
    category: str = Field(..., min_length=2)
    brand: str = Field(..., min_length=1)
    compatible_models: str = ""
    price: float = Field(..., ge=0)
    stock: int = Field(default=0, ge=0)
    location: str = ""
    description: str = ""


class PartUpdate(BaseModel):
    oem_ref: str | None = None
    name: str | None = None
    category: str | None = None
    brand: str | None = None
    compatible_models: str | None = None
    price: float | None = Field(default=None, ge=0)
    stock: int | None = Field(default=None, ge=0)
    location: str | None = None
    description: str | None = None
    shelf: str | None = None
    shelf_code: str | None = None
    shelf_name: str | None = None


class StocktakeRequest(BaseModel):
    stock: int = Field(..., ge=0)
    shelf: str | None = Field(default=None, max_length=10)
    shelf_code: str | None = Field(default=None, max_length=60)
    shelf_name: str | None = Field(default=None, max_length=180)


class KnowledgeCreate(BaseModel):
    note: str = Field(..., min_length=3, max_length=1000)


class ClientUpdate(BaseModel):
    has_credit: bool | None = None
    credit_limit: float | None = Field(default=None, ge=0)
    credit_days: int | None = Field(default=None, ge=0)
    balance: float | None = Field(default=None, ge=0)
    phone: str | None = None
    notes: str | None = None


@app.get("/health")
async def health() -> dict[str, Any]:
    ollama_ok, model = await ai_employee.check_ollama_status()
    return {
        "status": "ok",
        "store": "RobotParts Pesados",
        "ollama_connected": ollama_ok,
        "ollama_model": model,
        "total_parts": database.count_parts(),
        "total_clients": database.count_clients(),
        "credit_clients": database.count_credit_clients(),
        "total_notes": len(database.list_knowledge()),
    }


@app.post("/chat")
async def chat(req: ChatRequest) -> dict[str, Any]:
    matched_parts = database.search_parts(req.message, limit=3)
    reply, mode, final_parts = await ai_employee.generate_employee_reply(
        session_id=req.session_id,
        user_message=req.message,
        matched_parts=matched_parts,
    )
    return {
        "reply": reply,
        "parts": final_parts,
        "ai_mode": mode,
    }


@app.get("/knowledge")
async def get_knowledge() -> dict[str, Any]:
    notes = database.list_knowledge()
    return {"count": len(notes), "notes": notes}


@app.post("/knowledge", status_code=201)
async def create_knowledge(item: KnowledgeCreate) -> dict[str, Any]:
    return database.add_knowledge(item.note)


@app.delete("/knowledge/{note_id}")
async def remove_knowledge(note_id: int) -> dict[str, str]:
    if not database.delete_knowledge(note_id):
        raise HTTPException(status_code=404, detail="Nota no encontrada.")
    return {"status": "deleted"}


@app.post("/chat/reset")
async def chat_reset(req: ResetRequest) -> dict[str, str]:
    ai_employee.reset_session(req.session_id)
    return {"status": "cleared"}


@app.get("/suppliers")
async def get_suppliers(q: str | None = Query(default=None)) -> dict[str, Any]:
    items = suppliers.search_suppliers(q, limit=15) if q else suppliers.list_supplier_items(limit=200)
    return {"count": len(items), "items": items}


@app.post("/suppliers/sync")
async def sync_suppliers() -> dict[str, Any]:
    slang_glossary.reload_glossary()
    return suppliers.sync_suppliers_folder()


@app.get("/inventory")
async def get_inventory(q: str | None = Query(default=None)) -> dict[str, Any]:
    items = database.search_parts(q, limit=15) if q else database.list_parts()
    return {"count": len(items), "parts": items}


@app.post("/inventory", status_code=201)
async def add_part(part: PartCreate) -> dict[str, Any]:
    if database.get_part_by_sku(part.sku):
        raise HTTPException(status_code=409, detail=f"El SKU '{part.sku}' ya existe.")
    return database.create_part(part.model_dump())


@app.post("/inventory/{sku}/stocktake")
async def stocktake(sku: str, req: StocktakeRequest) -> dict[str, Any]:
    """Physical warehouse count sent from the phone: stock + shelf + shelf code + name on the shelf label."""
    updated = database.record_stocktake(
        sku,
        req.stock,
        shelf=req.shelf,
        shelf_code=req.shelf_code,
        shelf_name=req.shelf_name,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"No se encontró el código '{sku}'.")
    return updated


@app.get("/shelves/{shelf}")
async def get_shelf(shelf: str) -> dict[str, Any]:
    items = database.list_parts_by_shelf(shelf)
    return {"shelf": shelf, "count": len(items), "parts": items}


@app.patch("/inventory/{sku}")
async def patch_part(sku: str, patch: PartUpdate) -> dict[str, Any]:
    updated = database.update_part(sku, patch.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail=f"No se encontró el SKU '{sku}'.")
    return updated


@app.get("/clients")
async def get_clients(
    q: str | None = Query(default=None),
    credit_only: bool = Query(default=False),
) -> dict[str, Any]:
    items = (
        database.search_clients(q, only_credit=credit_only, limit=100)
        if q
        else database.list_clients(only_credit=credit_only, limit=500)
    )
    return {
        "count": len(items),
        "total_clients": database.count_clients(),
        "credit_clients": database.count_credit_clients(),
        "clients": items,
    }


@app.patch("/clients/{code}")
async def patch_client(code: str, patch: ClientUpdate) -> dict[str, Any]:
    updated = database.update_client(code, patch.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail=f"No se encontró el cliente '{code}'.")
    return updated
