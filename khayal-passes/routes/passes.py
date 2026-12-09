"""Training passes: each trainee gets a QR code worth N sessions (default 4).

Public (no login), so trainees can open their own pass:
    GET /p/{code}            the trainee's pass page with its QR code
    GET /p/{code}/qr.svg     the QR code image

Behind the dashboard login:
    GET /dashboard/passes    create passes (one or many) and see them all
    GET /dashboard/scan      the coach's camera scanner
    GET /dashboard/passes/print   printable QR cards
    /api/passes/...          JSON API used by those pages
"""

import io
import os
import time
import re
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

import segno
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models import PassRedemption, TrainingPass

router = APIRouter()
templates = Jinja2Templates(directory="templates")
# Changes on every deploy so phones fetch the new CSS/JS instead of a cached copy.
templates.env.globals["asset_v"] = os.getenv("RAILWAY_DEPLOYMENT_ID") or str(int(time.time()))

DEFAULT_SESSIONS = 4


def business_now() -> datetime:
    """Current wall-clock time in Cairo (or BUSINESS_TIMEZONE), naive."""

    return datetime.now(ZoneInfo(os.getenv("BUSINESS_TIMEZONE", "Africa/Cairo"))).replace(tzinfo=None)

# Packages offered in the dashboard form (free text is allowed too).
PACKAGES = [
    ("pyramids_4", "الأهرامات ٤ سيشن", 4),
    ("madinaty_4", "مدينتي ٤ سيشن", 4),
    ("madinaty_8", "مدينتي ٨ سيشن", 8),
    ("endurance_4", "القدرة والتحمل ٤ سيشن", 4),
]
PACKAGE_LABELS = {key: label for key, label, _ in PACKAGES}


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _new_code(db: Session) -> str:
    while True:
        code = secrets.token_urlsafe(9)  # 12 url-safe chars, unguessable
        if not db.query(TrainingPass).filter_by(code=code).first():
            return code


def _base_url(request: Request) -> str:
    """Public address of the app, used inside the QR codes.

    Set PUBLIC_BASE_URL (e.g. https://khayal.up.railway.app) to be sure;
    otherwise it is worked out from the request, honouring the proxy's
    X-Forwarded-Proto so Railway/Render links come out as https.
    """

    configured = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if configured:
        return configured
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


def pass_link(request: Request, code: str) -> str:
    return f"{_base_url(request)}/p/{code}"


def _get_by_code(db: Session, code: str) -> TrainingPass | None:
    return db.query(TrainingPass).filter_by(code=code).first()


def _extract_code(scanned: str) -> str:
    """Accept the full link from the QR (…/p/<code>) or just the code."""

    scanned = (scanned or "").strip()
    match = re.search(r"/p/([A-Za-z0-9_-]+)", scanned)
    return match.group(1) if match else scanned


def _serialize(p: TrainingPass, request: Request) -> dict:
    link = pass_link(request, p.code)
    return {
        "id": p.id,
        "code": p.code,
        "name": p.name,
        "phone": p.phone or "",
        "package": p.package or "",
        "package_label": PACKAGE_LABELS.get(p.package or "", p.package or ""),
        "total_sessions": p.total_sessions,
        "used": p.used,
        "remaining": p.remaining,
        "expired": p.expired,
        "approved": bool(p.approved),
        "self_registered": bool(p.self_registered),
        "redeemed_dates": [r.local_date for r in p.current_redemptions],
        "renewals": p.renewals or 0,
        "prior_used": p.prior_used or 0,
        "last_visit": p.redemptions[-1].local_date if p.redemptions else None,
        "link": link,
        "qr_url": f"/p/{p.code}/qr.svg",
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


# ---------- Public pages (no login) ----------


@router.get("/p/{code}")
def public_pass_page(code: str, request: Request, db: Session = Depends(get_db)):
    p = _get_by_code(db, code)
    if not p:
        return templates.TemplateResponse(request, "pass_public.html", {"p": None}, status_code=404)
    boxes = []
    for i in range(p.total_sessions):
        if i < (p.prior_used or 0):
            boxes.append("قبل كده")
        elif i < p.used:
            boxes.append(p.current_redemptions[i - (p.prior_used or 0)].local_date)
        else:
            boxes.append(None)
    return templates.TemplateResponse(
        request,
        "pass_public.html",
        {"p": p, "boxes": boxes, "package_label": PACKAGE_LABELS.get(p.package or "", p.package or "")},
    )


# ---------- Self sign-up (public) ----------

PACKAGE_SESSIONS = {key: sessions for key, _, sessions in PACKAGES}


@router.get("/join/qr.svg")
def join_qr(request: Request):
    buf = io.BytesIO()
    segno.make(f"{_base_url(request)}/join", error="m").save(buf, kind="svg", scale=10, border=2)
    return Response(buf.getvalue(), media_type="image/svg+xml")


@router.get("/join")
def join_page(request: Request):
    return templates.TemplateResponse(request, "join.html", {"packages": PACKAGES, "error": None, "form": {}})


@router.post("/join")
def join_submit(
    request: Request,
    name: str = Form(""),
    phone: str = Form(""),
    package: str = Form(""),
    already_taken: str = Form("0"),
    db: Session = Depends(get_db),
):
    name, digits = name.strip()[:128], _digits(phone)
    already_taken = int(already_taken) if already_taken.strip().isdigit() else 0
    error = None
    if not name:
        error = "اكتب اسمك"
    elif not 10 <= len(digits) <= 15:
        error = "اكتب رقم موبايل صحيح"
    elif package not in PACKAGE_SESSIONS:
        error = "اختار الباكدج"
    elif not 0 <= already_taken < PACKAGE_SESSIONS[package]:
        error = "عدد السيشنز اللي خدتها مش مظبوط"
    if error:
        form = {"name": name, "phone": phone, "package": package, "already_taken": already_taken}
        return templates.TemplateResponse(
            request, "join.html", {"packages": PACKAGES, "error": error, "form": form}, status_code=400
        )

    # Same phone with a pass that still has sessions: send them back to it
    # instead of making a second one (also how a trainee finds a lost link).
    for existing in db.query(TrainingPass).filter_by(phone=digits).order_by(TrainingPass.id.desc()).all():
        if not existing.expired:
            return RedirectResponse(f"/p/{existing.code}", status_code=303)

    # Finished their package before: renew the same pass (same QR code),
    # waiting for the coach to confirm payment like a new sign-up.
    finished = db.query(TrainingPass).filter_by(phone=digits).order_by(TrainingPass.id.desc()).first()
    if finished:
        _renew(finished, package, approved=False)
        finished.name = name
        db.commit()
        return RedirectResponse(f"/p/{finished.code}", status_code=303)

    p = TrainingPass(
        code=_new_code(db),
        name=name,
        phone=digits,
        package=package,
        total_sessions=PACKAGE_SESSIONS[package],
        approved=False,
        self_registered=True,
        prior_used=already_taken,
    )
    db.add(p)
    db.commit()
    return RedirectResponse(f"/p/{p.code}", status_code=303)


@router.get("/p/{code}/qr.svg")
def public_pass_qr(code: str, request: Request, db: Session = Depends(get_db)):
    if not _get_by_code(db, code):
        raise HTTPException(status_code=404, detail="Pass not found")
    buf = io.BytesIO()
    segno.make(pass_link(request, code), error="m").save(buf, kind="svg", scale=8, border=2)
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


# ---------- Dashboard pages (login required by main.py middleware) ----------


@router.get("/dashboard/passes")
def passes_page(request: Request):
    return templates.TemplateResponse(
        request,
        "passes.html",
        {"active_page": "passes", "packages": PACKAGES, "join_link": f"{_base_url(request)}/join"},
    )


@router.get("/dashboard/overview")
def overview_page(request: Request):
    return templates.TemplateResponse(
        request, "overview.html", {"active_page": "overview", "packages": PACKAGES, "today": business_now().date().isoformat()}
    )


@router.get("/dashboard/scan")
def scan_page(request: Request):
    return templates.TemplateResponse(request, "scan.html", {"active_page": "scan"})


@router.get("/dashboard/passes/print")
def print_passes(request: Request, ids: str = "", db: Session = Depends(get_db)):
    wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()]
    query = db.query(TrainingPass)
    passes = query.filter(TrainingPass.id.in_(wanted)).all() if wanted else query.order_by(TrainingPass.id.desc()).all()
    return templates.TemplateResponse(
        request, "pass_print.html", {"passes": passes, "labels": PACKAGE_LABELS}
    )


# ---------- JSON API ----------


class PassIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    phone: str = ""
    package: str = ""
    total_sessions: int = Field(default=DEFAULT_SESSIONS, ge=1, le=50)
    notes: str = ""
    already_taken: int = Field(default=0, ge=0, le=50)


class BulkIn(BaseModel):
    # One trainee per line: "name, phone" (phone optional).
    lines: str
    package: str = ""
    total_sessions: int = Field(default=DEFAULT_SESSIONS, ge=1, le=50)


class RedeemIn(BaseModel):
    scanned: str  # whatever the camera read: the pass link or the bare code


def _create(db: Session, data: PassIn) -> TrainingPass:
    p = TrainingPass(
        code=_new_code(db),
        name=data.name.strip(),
        phone=_digits(data.phone) or None,
        package=data.package.strip() or None,
        total_sessions=data.total_sessions,
        notes=data.notes.strip() or None,
        prior_used=min(data.already_taken, data.total_sessions),
    )
    db.add(p)
    return p


@router.get("/api/passes")
def list_passes(request: Request, db: Session = Depends(get_db)):
    passes = db.query(TrainingPass).order_by(TrainingPass.id.desc()).all()
    return [_serialize(p, request) for p in passes]


@router.post("/api/passes")
def create_pass(data: PassIn, request: Request, db: Session = Depends(get_db)):
    p = _create(db, data)
    db.commit()
    db.refresh(p)
    return _serialize(p, request)


@router.post("/api/passes/bulk")
def create_passes_bulk(data: BulkIn, request: Request, db: Session = Depends(get_db)):
    created = []
    for raw in data.lines.splitlines():
        line = raw.strip()
        if not line:
            continue
        # "name, phone": split on a comma, Arabic comma or tab (names may contain spaces).
        parts = re.split(r"[,\t،]", line)
        name = parts[0].strip()
        phone = parts[1].strip() if len(parts) > 1 else ""
        taken = parts[2].strip() if len(parts) > 2 else ""
        if not name:
            continue
        p = _create(db, PassIn(name=name[:128], phone=phone, package=data.package, total_sessions=data.total_sessions))
        if taken.isdigit():
            p.prior_used = min(int(taken), data.total_sessions)
        created.append(p)
    if not created:
        raise HTTPException(status_code=400, detail="Write at least one name, one trainee per line.")
    db.commit()
    for p in created:
        db.refresh(p)
    return [_serialize(p, request) for p in created]


@router.post("/api/passes/redeem")
def redeem(data: RedeemIn, request: Request, db: Session = Depends(get_db)):
    """Use one session on the scanned pass.

    Returns a `result` the scanner shows in colour:
      redeemed       one session used now
      already_today  this pass was already used today, nothing changed
                     (stops a double scan from eating two sessions)
      expired        no sessions left
      not_approved   signed up alone, coach hasn't confirmed payment yet
      not_found      not one of our QR codes
    """

    code = _extract_code(data.scanned)
    p = _get_by_code(db, code) if code else None
    if not p:
        return {"result": "not_found", "pass": None}

    today = business_now().date().isoformat()
    if p.expired:
        return {"result": "expired", "pass": _serialize(p, request)}
    if not p.approved:
        return {"result": "not_approved", "pass": _serialize(p, request)}
    if any(r.local_date == today for r in p.redemptions):
        return {"result": "already_today", "pass": _serialize(p, request)}

    p.redemptions.append(PassRedemption(redeemed_at=datetime.utcnow(), local_date=today))
    db.commit()
    db.refresh(p)
    return {"result": "redeemed", "pass": _serialize(p, request)}


@router.post("/api/passes/{pass_id}/approve")
def approve(pass_id: int, request: Request, db: Session = Depends(get_db)):
    """Coach confirms a self-registered trainee has paid."""

    p = db.get(TrainingPass, pass_id)
    if not p:
        raise HTTPException(status_code=404, detail="Pass not found")
    p.approved = True
    db.commit()
    db.refresh(p)
    return _serialize(p, request)


def _renew(p: TrainingPass, package: str, approved: bool) -> None:
    """Start a new package on the same pass: same QR code, fresh sessions."""

    p.cycle_start = len(p.redemptions)
    p.prior_used = 0
    p.package = package or p.package
    p.total_sessions = PACKAGE_SESSIONS.get(p.package or "", p.total_sessions)
    p.approved = approved
    p.renewals = (p.renewals or 0) + 1


class RenewIn(BaseModel):
    package: str = ""


@router.post("/api/passes/{pass_id}/renew")
def renew(pass_id: int, data: RenewIn, request: Request, db: Session = Depends(get_db)):
    """Coach renews a trainee's package from the dashboard (counts as paid)."""

    p = db.get(TrainingPass, pass_id)
    if not p:
        raise HTTPException(status_code=404, detail="Pass not found")
    if data.package and data.package not in PACKAGE_SESSIONS:
        raise HTTPException(status_code=400, detail="Unknown package")
    _renew(p, data.package, approved=True)
    db.commit()
    db.refresh(p)
    return _serialize(p, request)


@router.post("/api/passes/{pass_id}/undo")
def undo_last(pass_id: int, request: Request, db: Session = Depends(get_db)):
    """Give back the last used session (for a scan made by mistake)."""

    p = db.get(TrainingPass, pass_id)
    if not p:
        raise HTTPException(status_code=404, detail="Pass not found")
    if p.current_redemptions:
        db.delete(p.redemptions[-1])
        db.commit()
        db.refresh(p)
    return _serialize(p, request)


@router.delete("/api/passes/{pass_id}", status_code=204)
def delete_pass(pass_id: int, db: Session = Depends(get_db)):
    p = db.get(TrainingPass, pass_id)
    if not p:
        raise HTTPException(status_code=404, detail="Pass not found")
    db.delete(p)
    db.commit()
    return None
