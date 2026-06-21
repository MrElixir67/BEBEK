"""Public submission endpoint — warga bisa submit URL judi.

POST /submit   — Submit a URL for validation
GET  /submit   — Simple HTML form
"""

import asyncio
import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, HttpUrl

from engine.api.submission_store import store

router = APIRouter(tags=["submission"])
logger = logging.getLogger(__name__)


class SubmitRequest(BaseModel):
    url: HttpUrl
    email: str = ""


async def _background_process(token: str):
    try:
        await store.process(token)
    except Exception:
        logger.exception("Background processing failed for token %s", token)


@router.post("/submit")
async def submit_url(req: SubmitRequest, request: Request):
    """Submit a URL for validation. Returns a token for status tracking."""
    ip = request.client.host if request.client else "unknown"
    sub, error = await store.create(str(req.url), ip, req.email)

    if error:
        from fastapi import HTTPException
        raise HTTPException(429, error)

    token = sub["token"]
    status = sub.get("status", "pending")

    # Only start background task if scan hasn't already run synchronously
    if status == "pending":
        asyncio.create_task(_background_process(token))

    return {
        "token": token,
        "url": sub["url"],
        "status": status,
        "confidence": sub.get("confidence", 0),
        "check_url": f"/api/v1/status/{token}",
    }


@router.get("/submit", response_class=HTMLResponse)
async def submit_form():
    """Simple HTML submission form."""
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>BEBEK — Laporkan URL</title>
<style>
  body { font-family: sans-serif; max-width: 600px; margin: 40px auto; padding: 20px; background: #f5f5f5; }
  h1 { color: #c00; }
  input, button { width: 100%; padding: 12px; margin: 8px 0; font-size: 14px; box-sizing: border-box; }
  button { background: #c00; color: white; border: none; cursor: pointer; }
  .info { font-size: 12px; color: #666; margin-top: 20px; }
</style></head><body>
<h1>🦆 BEBEK</h1>
<p>Laporkan URL website judi online untuk divalidasi dan ditakedown.</p>
<form id="form">
  <input type="url" id="url" placeholder="https://example.com" required>
  <input type="email" id="email" placeholder="Email (opsional — untuk notifikasi)">
  <button type="submit">Laporkan</button>
</form>
<div id="result"></div>
<div class="info">
  Setiap laporan melewati 5-stage validation engine.<br>
  Rate limit: 10 laporan/jam per IP.
</div>
<script>
  document.getElementById("form").onsubmit = async (e) => {
    e.preventDefault();
    const btn = e.target.querySelector("button");
    btn.disabled = true; btn.textContent = "Memproses...";
    const resp = await fetch("/api/v1/submit", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ url: document.getElementById("url").value, email: document.getElementById("email").value }),
    });
    const data = await resp.json();
    document.getElementById("result").innerHTML =
      `<p>Status: <strong>${data.status}</strong> | Confidence: ${(data.confidence*100).toFixed(0)}%</p>
       <p>Token: <code>${data.token}</code></p>`;
    btn.disabled = false; btn.textContent = "Laporkan";
  };
</script>
</body></html>"""
