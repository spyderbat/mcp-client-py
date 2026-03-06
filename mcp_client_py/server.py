import asyncio
import os
from typing import Any, Dict
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn
from .mcp_client import MCPClient
app = FastAPI(title="MCP Client PY")
_client: MCPClient | None = None
class ChatBody(BaseModel):
    query: str

@app.on_event("startup")
async def startup_event() -> None:
    global _client
    _client = MCPClient()
    await _client.connect_to_server()

@app.on_event("shutdown")
async def shutdown_event() -> None:
    global _client
    if _client:
        await _client.cleanup()
    _client = None

@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"status": "ok"}

@app.post("/chat")
async def chat(body: ChatBody) -> Dict[str, Any]:
    if not _client:
        raise HTTPException(status_code=503, detail="Client not ready")
    result = await _client.process_query(body.query)
    return {"result": result}

def run() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("mcp_client_py.server:app", host=host, port=port, reload=False)