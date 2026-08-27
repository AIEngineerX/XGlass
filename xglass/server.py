"""Web interface.

A scan makes hundreds of upstream requests and takes the better part of a
minute, so it runs as a background job the browser polls, rather than a request
that hangs until it finishes.

Binds to localhost by default. Read SECURITY.md before exposing it publicly.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import __version__, scoring
from .scan import DEFAULT_LIMIT, ScanResult, scan
from .sources import MAX_IMAGE_BYTES, SourceError, decode_image, require_handle

BASE = Path(__file__).parent
JOB_TTL = 30 * 60          # seconds a finished scan stays retrievable
MAX_JOBS = 64              # in-memory ceiling; oldest evicted first
MAX_LIMIT = 500
MAX_CONCURRENT_SCANS = 2   # process-wide; upstream is a volunteer service

app = FastAPI(title="XGlass", version=__version__, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE / "templates"))


@dataclass
class Job:
    id: str
    handle: str
    state: str = "running"                # running | done | error
    done: int = 0
    total: int = 0
    current: str = ""
    result: Optional[ScanResult] = None
    error: str = ""
    created: float = field(default_factory=time.monotonic)


_jobs: Dict[str, Job] = {}
_jobs_lock = threading.Lock()


def _evict() -> None:
    now = time.monotonic()
    with _jobs_lock:
        for jid in [j for j, job in _jobs.items()
                    if now - job.created > JOB_TTL and job.state != "running"]:
            _jobs.pop(jid, None)
        while len(_jobs) > MAX_JOBS:
            oldest = min(_jobs.values(), key=lambda j: j.created)
            _jobs.pop(oldest.id, None)


def _run(job: Job, image, limit: int) -> None:
    def progress(done: int, total: int, current: str) -> None:
        job.done, job.total, job.current = done, total, current

    try:
        job.result = scan(job.handle, reference_image=image, limit=limit, progress=progress)
        job.state = "done"
    except SourceError as exc:
        job.state, job.error = "error", str(exc)
    except Exception as exc:                                   # pragma: no cover
        job.state, job.error = "error", f"Scan failed: {type(exc).__name__}"


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(
        "index.html", {"request": request, "version": __version__}
    )


@app.middleware("http")
async def _headers(request: Request, call_next):
    """A scan URL is effectively a bearer token — do not leak it via Referer."""
    response = await call_next(request)
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response


@app.post("/api/scan")
async def start_scan(
    handle: str = Form(...),
    # Constrained here so a non-numeric value is a 422, not a 500 from int().
    limit: int = Form(DEFAULT_LIMIT, ge=20, le=MAX_LIMIT),
    picture: Optional[UploadFile] = File(None),
):
    try:
        target = require_handle(handle)
    except SourceError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # One scan at a time per process. Without this, a handful of tabs can queue
    # thousands of upstream requests against a free community API.
    with _jobs_lock:
        running = sum(1 for j in _jobs.values() if j.state == "running")
    if running >= MAX_CONCURRENT_SCANS:
        raise HTTPException(
            status_code=429,
            detail="A scan is already running. Wait for it to finish.")

    image = None
    if picture is not None and picture.filename:
        data = await picture.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="That picture is too large (8 MB max).")
        try:
            image = decode_image(data)
        except SourceError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    _evict()
    job = Job(id=uuid.uuid4().hex[:16], handle=target)
    with _jobs_lock:
        _jobs[job.id] = job
    threading.Thread(target=_run, args=(job, image, limit), daemon=True).start()
    return {"job": job.id}


@app.get("/api/scan/{job_id}")
def scan_status(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="That scan has expired.")
    body = {
        "state": job.state,
        "done": job.done,
        "total": job.total,
        "current": job.current,
        "handle": job.handle,
    }
    if job.state == "error":
        body["error"] = job.error
    if job.state == "done" and job.result:
        body["matches"] = len(job.result.matches)
        body["url"] = f"/scan/{job.id}"
    return body


def _serialise(result: ScanResult) -> dict:
    """Full detail, weights included — for people who want to audit the scoring."""
    return {
        "reference": {
            "handle": result.reference.handle,
            "name": result.reference.name,
            "followers": result.reference.followers,
            "avatar": result.reference.avatar_url,
        },
        "reference_source": result.reference_source,
        "checked": result.checked,
        "existing": result.existing,
        "threshold": result.threshold,
        "duration_seconds": round(result.duration, 1),
        "matches": [
            {
                "handle": v.profile.handle,
                "name": v.profile.name,
                "url": v.profile.profile_url,
                "followers": v.reach,
                "joined": v.profile.joined.isoformat() if v.profile.joined else None,
                "verified": v.profile.verified,
                "verified_type": v.profile.verified_type,
                "user_id": v.profile.user_id,
                "past_handles": list(v.profile.past_handles),
                "renamed_at": v.profile.renamed_at.isoformat() if v.profile.renamed_at else None,
                "bio": v.profile.bio,
                "link": v.profile.link,
                "avatar": v.profile.avatar_url,
                "tier": v.tier,
                "tier_label": v.tier_label,
                "match_note": v.match_note,
                "distance": v.distance,
                "score": v.score,
                "urgency": v.urgency,
                "cluster": v.cluster,
                "evidence": [
                    {"code": s.code, "text": s.text, "weight": s.weight} for s in v.signals
                ],
            }
            for v in result.matches
        ],
        "clusters": [
            {
                "name": c["name"],
                "reach": c["reach"],
                "members": [m.profile.handle for m in c["members"]],
            }
            for c in result.clusters
        ],
    }


@app.get("/api/scan/{job_id}/json")
def scan_json(job_id: str):
    job = _jobs.get(job_id)
    if not job or job.state != "done" or not job.result:
        raise HTTPException(status_code=404, detail="No finished scan with that id.")
    return JSONResponse(_serialise(job.result))


@app.get("/scan/{job_id}", response_class=HTMLResponse)
def scan_page(request: Request, job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="That scan has expired.")
    if job.state == "error":
        raise HTTPException(status_code=400, detail=job.error)
    if job.state != "done" or not job.result:
        return templates.TemplateResponse(
            "waiting.html", {"request": request, "job": job_id, "handle": job.handle}
        )
    return templates.TemplateResponse(
        "results.html",
        {
            "request": request,
            "job": job_id,
            "r": job.result,
            "tier_order": scoring.TIER_ORDER,
            "tier_label": scoring.TIER_LABEL,
            "tier_meaning": scoring.TIER_MEANING,
            "version": __version__,
        },
    )


@app.get("/scan/{job_id}/reference.jpg")
def scan_reference(job_id: str):
    """The picture the scan actually searched for.

    Serving the account's current avatar here would be wrong whenever someone
    uploaded a different one, which is the whole point of the upload field.
    """
    job = _jobs.get(job_id)
    if not job or not job.result or not job.result.reference_thumb:
        raise HTTPException(status_code=404, detail="No reference picture for that scan.")
    return Response(content=job.result.reference_thumb, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=600"})


@app.get("/healthz")
def healthz():
    return {"ok": True, "version": __version__}


def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    import uvicorn
    uvicorn.run("xglass.server:app", host=host, port=port, reload=reload)
