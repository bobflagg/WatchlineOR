"""Blind annotation web app. Serves one pair at a time as a neutral records dossier and captures the
judgment. Never shows the system's signal, a suggested label, or another annotator's work.

Run:  uvicorn watchline_or.review.app:app --reload   then open  /?annotator=ann_1
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from watchline_or.config import TRAINING_URL
from watchline_or.records.bldgclass import describe as bldgclass_desc
from watchline_or.records.db import connect
from watchline_or.records.dossier import pair_dossier, entity_dos
from watchline_or.review import store
from watchline_or.review.gate import C2_KEYS, apply_gate
from watchline_or.review.queue import load_queue, pair_by_id

app = FastAPI(title="Watchline OR")
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "web" / "templates"))
templates.env.filters["bldgclass_desc"] = bldgclass_desc  # DOF code -> plain-English tooltip
# Render caps for the raw per-building detail on very large pairs (the fingerprint/overlay above already
# summarize ALL buildings; these bound only the reference dump, keeping big pairs from ~25s render times).
templates.env.globals["_BLDG_CAP"] = 40   # buildings' detail (Buildings/Deeds/HPD) rendered per side
templates.env.globals["_DEED_CAP"] = 8    # deed-chain rows rendered per building
_QUEUE = load_queue()  # blinded pairs, loaded once at startup


def _next_pair_id(annotator: str) -> str | None:
    done = store.done_pairs(annotator)
    return next((p["pair_id"] for p in _QUEUE if p["pair_id"] not in done), None)


@app.get("/", response_class=HTMLResponse)
def index(request: Request, annotator: str = "anon"):
    nxt = _next_pair_id(annotator)
    if not nxt:
        return templates.TemplateResponse(
            request, "done.html", {"annotator": annotator, "total": len(_QUEUE)})
    return RedirectResponse(url=f"/pair/{nxt}?annotator={annotator}", status_code=303)


@app.get("/pair/{pair_id}", response_class=HTMLResponse)
def pair(request: Request, pair_id: str, annotator: str = "anon"):
    p = pair_by_id(_QUEUE, pair_id)
    if not p:
        return HTMLResponse("unknown pair", status_code=404)
    conn = connect()
    try:
        doss = pair_dossier(conn, p)
    finally:
        conn.close()
    return templates.TemplateResponse(request, "pair.html", {
        "d": doss, "annotator": annotator, "training_url": TRAINING_URL,
        "done": len(store.done_pairs(annotator)), "total": len(_QUEUE), "c2_keys": C2_KEYS})


@app.get("/dos/{pair_id}")
def dos(pair_id: str):
    """Lazy DOS: compute the (expensive, supporting-only) DOS filings for both sides and return rendered
    fragments. The pair page fetches this after render so the panel isn't blocked on the ~5s DOS scan."""
    p = pair_by_id(_QUEUE, pair_id)
    if not p:
        return JSONResponse({"error": "unknown pair"}, status_code=404)
    conn = connect()
    try:
        out = {}
        for side in ("a", "b"):
            frag = templates.get_template("_dos.html").render(dos=entity_dos(conn, p[side]))
            out[p[side].get("ref") or side.upper()] = frag
    finally:
        conn.close()
    return JSONResponse(out)


@app.post("/annotate")
def annotate(pair_id: str = Form(...), annotator: str = Form(...), label: str = Form(...),
             evidence_tiers: list[str] = Form(default=[]), rationale: str = Form(default=""),
             duration_ms: int = Form(default=0),
             entity_identity: bool = Form(default=False),
             successor_reality: bool = Form(default=False),
             restructuring_not_sale: bool = Form(default=False),
             severe: bool = Form(default=False)):
    c2 = {"entity_identity": entity_identity, "successor_reality": successor_reality,
          "restructuring_not_sale": restructuring_not_sale}
    effective = apply_gate(label, evidence_tiers, c2)   # hard gate may downgrade SAME -> INDETERMINATE
    store.record(pair_id, annotator, effective, evidence_tiers,
                 c2 if label == "SAME" else None, rationale, duration_ms,
                 severe=severe if label == "DIFFERENT" else None)
    return RedirectResponse(url=f"/?annotator={annotator}", status_code=303)
