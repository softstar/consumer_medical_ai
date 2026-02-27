"""
consumer_medical_ai/services/pipeline.py
End-to-end bill processing pipeline:
  OCR extraction → field parsing → line-item enrichment
  → anomaly detection → LLM analysis → letter generation
"""
from __future__ import annotations
import logging
import shutil
from pathlib import Path

from sqlalchemy.orm import Session

from ..core.database import Bill, LineItem, Anomaly, BillStatus, AnomalyType
from ..core.settings import get_settings
from .ocr_service import process_bill_file
from .anomaly_service import analyze_bill

logger = logging.getLogger(__name__)
settings = get_settings()


def run_pipeline(bill_id: str, db: Session) -> Bill:
    """
    Full processing pipeline for a single bill.
    Updates the Bill record in-place and returns it.
    """
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise ValueError(f"Bill {bill_id} not found")

    bill.status = BillStatus.PROCESSING
    db.commit()

    try:
        # ── Stage 1: OCR ───────────────────────────────────────────────────
        logger.info(f"[{bill_id}] Stage 1: OCR")
        raw_text, extracted = process_bill_file(bill.file_path)

        bill.raw_text       = raw_text
        bill.extracted_data = extracted
        bill.provider_name  = extracted.get("provider_name", "")
        bill.bill_date      = extracted.get("bill_date", "")
        bill.total_charged  = extracted.get("total_charged", 0.0)
        bill.total_covered  = extracted.get("total_covered", 0.0)
        bill.patient_owed   = extracted.get("patient_owed", 0.0)

        # ── Stage 2: Persist line items ────────────────────────────────────
        logger.info(f"[{bill_id}] Stage 2: Saving {len(extracted.get('line_items', []))} line items")
        for raw_item in extracted.get("line_items", []):
            li = LineItem(
                bill_id=bill.id,
                cpt_code=raw_item.get("cpt_code", ""),
                description=raw_item.get("description", ""),
                charged_amount=raw_item.get("charged_amount", 0.0),
            )
            db.add(li)
        db.flush()

        # ── Stage 3: Anomaly detection ─────────────────────────────────────
        logger.info(f"[{bill_id}] Stage 3: Anomaly detection")
        line_items = db.query(LineItem).filter(LineItem.bill_id == bill_id).all()
        report = analyze_bill(line_items, bill.total_charged, db)

        for anom in report.anomalies:
            db.add(Anomaly(
                bill_id=bill.id,
                anomaly_type=anom.anomaly_type,
                cpt_code=anom.cpt_code,
                description=anom.description,
                charged=anom.charged,
                reference=anom.reference,
                overage_pct=anom.overage_pct,
                confidence=anom.confidence,
                evidence=anom.evidence,
            ))

        # ── Stage 4: LLM analysis ──────────────────────────────────────────
        logger.info(f"[{bill_id}] Stage 4: LLM analysis")
        try:
            from ..ai.llm_service import analyze_bill_with_llm
            llm_explanation = analyze_bill_with_llm(
                raw_text=raw_text,
                extracted_data=extracted,
                anomaly_summary=report.summary,
            )
        except Exception as e:
            logger.warning(f"LLM analysis skipped: {e}")
            llm_explanation = report.summary

        bill.analysis = {
            "summary":          report.summary,
            "llm_explanation":  llm_explanation,
            "risk_score":       report.risk_score,
            "potential_savings": report.potential_savings,
            "anomaly_count":    len(report.anomalies),
        }
        bill.status = BillStatus.ANALYZED
        db.commit()
        logger.info(f"[{bill_id}] Pipeline complete. Risk={report.risk_score:.2f}")

    except Exception as e:
        logger.exception(f"[{bill_id}] Pipeline failed: {e}")
        bill.status        = BillStatus.ERROR
        bill.error_message = str(e)
        db.commit()
        raise

    return bill
