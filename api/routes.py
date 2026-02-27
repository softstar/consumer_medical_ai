"""
consumer_medical_ai/api/routes.py
FastAPI route handlers for all API endpoints.
"""
from __future__ import annotations
import logging
import shutil
import threading
import uuid
from pathlib import Path

from fastapi import (
    APIRouter, Depends, File, Form, HTTPException,
    UploadFile, status, BackgroundTasks
)
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ..core.auth import (
    authenticate_user, create_access_token,
    get_current_user, hash_password, get_user_by_email
)
from ..core.database import (
    Bill, AppealLetter, BillStatus, LetterStatus, get_db
)
from ..core.settings import get_settings
from .schemas import (
    BillDetail, BillSummary, HealthResponse, LetterOut,
    LetterRequest, Token, UserCreate, UserOut
)
from ..core.database import User

logger   = logging.getLogger(__name__)
settings = get_settings()
router   = APIRouter()

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp"}


# ════════════════════════════════════════════════════════════════════════════
#  HEALTH
# ════════════════════════════════════════════════════════════════════════════
@router.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(db: Session = Depends(get_db)):
    # Check Ollama
    ollama_ok = False
    try:
        import httpx
        r = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=3)
        ollama_ok = r.status_code == 200
    except Exception:
        pass
    # Check DB
    db_ok = False
    try:
        db.execute(__import__("sqlalchemy").text("SELECT 1"))
        db_ok = True
    except Exception:
        pass
    return HealthResponse(
        status="ok" if (db_ok) else "degraded",
        version=settings.app_version,
        ollama_ok=ollama_ok,
        db_ok=db_ok,
    )


# ════════════════════════════════════════════════════════════════════════════
#  AUTH
# ════════════════════════════════════════════════════════════════════════════
@router.post("/auth/token", response_model=Token, tags=["Auth"])
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form.username, form.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token({"sub": user.email})
    return Token(access_token=token)


@router.post("/auth/register", response_model=UserOut, status_code=201, tags=["Auth"])
def register(payload: UserCreate, db: Session = Depends(get_db)):
    if get_user_by_email(db, payload.email):
        raise HTTPException(400, "Email already registered")
    user = User(
        email=payload.email,
        hashed_pw=hash_password(payload.password),
        full_name=payload.full_name,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/auth/me", response_model=UserOut, tags=["Auth"])
def me(current_user: User = Depends(get_current_user)):
    return current_user


# ════════════════════════════════════════════════════════════════════════════
#  BILLS
# ════════════════════════════════════════════════════════════════════════════
@router.post("/bills", response_model=BillSummary, status_code=201, tags=["Bills"])
async def upload_bill(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload a medical bill (PDF or image) and trigger background processing."""
    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"File type '{suffix}' not supported. Use: PDF, PNG, JPG, TIFF")

    # Save file
    bill_id   = str(uuid.uuid4())
    dest_dir  = settings.upload_dir / current_user.id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{bill_id}{suffix}"

    with open(dest_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    # Create DB record
    bill = Bill(
        id=bill_id,
        owner_id=current_user.id,
        filename=file.filename,
        file_path=str(dest_path),
    )
    db.add(bill)
    db.commit()
    db.refresh(bill)

    # Kick off background processing
    background_tasks.add_task(_process_bill_bg, bill_id)
    logger.info(f"Bill {bill_id} uploaded by {current_user.email}")
    return bill


def _process_bill_bg(bill_id: str) -> None:
    """Background processing — runs in a thread so it doesn't block the response."""
    from ..core.database import SessionLocal
    from ..services.pipeline import run_pipeline
    db = SessionLocal()
    try:
        run_pipeline(bill_id, db)
    except Exception as e:
        logger.error(f"Background pipeline error for {bill_id}: {e}")
    finally:
        db.close()


@router.get("/bills", response_model=list[BillSummary], tags=["Bills"])
def list_bills(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Bill).filter(Bill.owner_id == current_user.id)\
               .order_by(Bill.created_at.desc()).all()


@router.get("/bills/{bill_id}", response_model=BillDetail, tags=["Bills"])
def get_bill(
    bill_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    bill = db.query(Bill).filter(Bill.id == bill_id, Bill.owner_id == current_user.id).first()
    if not bill:
        raise HTTPException(404, "Bill not found")
    return bill


@router.delete("/bills/{bill_id}", status_code=204, tags=["Bills"])
def delete_bill(
    bill_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    bill = db.query(Bill).filter(Bill.id == bill_id, Bill.owner_id == current_user.id).first()
    if not bill:
        raise HTTPException(404, "Bill not found")
    # Delete file
    try:
        Path(bill.file_path).unlink(missing_ok=True)
    except Exception:
        pass
    db.delete(bill)
    db.commit()


# ════════════════════════════════════════════════════════════════════════════
#  LETTERS
# ════════════════════════════════════════════════════════════════════════════
@router.post("/letters", response_model=LetterOut, status_code=201, tags=["Letters"])
def generate_letter(
    payload: LetterRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Generate an appeal letter for an analysed bill."""
    from ..ai.llm_service import generate_appeal_letter, retrieve_policy_context
    from ..services.letter_service import save_letter
    from ..core.database import Anomaly

    bill = db.query(Bill).filter(
        Bill.id == payload.bill_id, Bill.owner_id == current_user.id
    ).first()
    if not bill:
        raise HTTPException(404, "Bill not found")
    if bill.status != BillStatus.ANALYZED:
        raise HTTPException(400, f"Bill is not yet analysed (status: {bill.status})")

    # Gather anomaly summaries
    anomalies = db.query(Anomaly).filter(Anomaly.bill_id == bill.id).all()
    summaries = [
        f"{a.anomaly_type.value.upper()}: CPT {a.cpt_code} — {a.evidence[:200]}"
        for a in anomalies
    ]

    # RAG context
    policy_ctx = retrieve_policy_context(
        f"insurance appeal {bill.provider_name} {' '.join(a.cpt_code for a in anomalies[:3])}"
    )

    # Generate letter text
    letter_text = generate_appeal_letter(
        patient_name=payload.patient_name or current_user.full_name or "Patient",
        provider_name=bill.provider_name,
        bill_date=bill.bill_date,
        total_charged=bill.total_charged,
        anomaly_summaries=summaries,
        policy_context=policy_ctx,
        letter_type=payload.letter_type,
    )

    # Render to file
    file_path = save_letter(
        letter_text=letter_text,
        bill_id=bill.id,
        letter_dir=str(settings.letter_dir),
        patient_name=payload.patient_name or current_user.full_name,
        provider_name=bill.provider_name,
        fmt=payload.fmt,
    )

    # Persist
    letter = AppealLetter(
        bill_id=bill.id,
        status=LetterStatus.READY,
        letter_type=payload.letter_type,
        content=letter_text,
        file_path=file_path,
    )
    db.add(letter)
    db.commit()
    db.refresh(letter)
    return letter


@router.get("/letters/{letter_id}/download", tags=["Letters"])
def download_letter(
    letter_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Download a generated appeal letter file."""
    letter = db.query(AppealLetter).filter(AppealLetter.id == letter_id).first()
    if not letter:
        raise HTTPException(404, "Letter not found")
    # Verify ownership via bill
    bill = db.query(Bill).filter(
        Bill.id == letter.bill_id, Bill.owner_id == current_user.id
    ).first()
    if not bill:
        raise HTTPException(403, "Access denied")
    if not Path(letter.file_path).exists():
        raise HTTPException(404, "Letter file not found")

    suffix    = Path(letter.file_path).suffix.lower()
    mime_type = "application/pdf" if suffix == ".pdf" else \
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(
        letter.file_path,
        media_type=mime_type,
        filename=f"appeal_letter_{bill.bill_date or 'undated'}{suffix}",
    )
