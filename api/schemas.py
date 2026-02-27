"""
consumer_medical_ai/api/schemas.py
Pydantic v2 request/response schemas for the FastAPI application.
"""
from __future__ import annotations
from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, EmailStr, Field


# ── Auth ───────────────────────────────────────────────────────────────────
class UserCreate(BaseModel):
    email:     str
    password:  str = Field(min_length=8)
    full_name: str = ""

class UserOut(BaseModel):
    id:         str
    email:      str
    full_name:  str
    is_active:  bool
    created_at: datetime
    model_config = {"from_attributes": True}

class Token(BaseModel):
    access_token: str
    token_type:   str = "bearer"

class TokenData(BaseModel):
    email: Optional[str] = None


# ── Bill ───────────────────────────────────────────────────────────────────
class LineItemOut(BaseModel):
    id:              str
    service_date:    str
    cpt_code:        str
    hcpcs_code:      str
    description:     str
    quantity:        int
    charged_amount:  float
    allowed_amount:  float
    covered_amount:  float
    patient_amount:  float
    medicare_rate:   float
    is_flagged:      bool
    model_config = {"from_attributes": True}

class AnomalyOut(BaseModel):
    id:           str
    anomaly_type: str
    cpt_code:     str
    description:  str
    charged:      float
    reference:    float
    overage_pct:  float
    confidence:   float
    evidence:     str
    created_at:   datetime
    model_config = {"from_attributes": True}

class BillSummary(BaseModel):
    id:            str
    filename:      str
    status:        str
    provider_name: str
    bill_date:     str
    total_charged: float
    patient_owed:  float
    created_at:    datetime
    model_config = {"from_attributes": True}

class BillDetail(BillSummary):
    total_covered:   float
    raw_text:        str
    extracted_data:  dict[str, Any]
    analysis:        dict[str, Any]
    line_items:      list[LineItemOut]
    anomalies:       list[AnomalyOut]
    model_config = {"from_attributes": True}


# ── Letter ─────────────────────────────────────────────────────────────────
class LetterRequest(BaseModel):
    bill_id:      str
    patient_name: str
    letter_type:  str = "insurance_appeal"  # insurance_appeal | provider_dispute | no_surprises_act
    fmt:          str = "pdf"               # pdf | docx

class LetterOut(BaseModel):
    id:         str
    bill_id:    str
    status:     str
    letter_type: str
    file_path:  str
    created_at: datetime
    model_config = {"from_attributes": True}


# ── Health ─────────────────────────────────────────────────────────────────
class HealthResponse(BaseModel):
    status:    str
    version:   str
    ollama_ok: bool
    db_ok:     bool
