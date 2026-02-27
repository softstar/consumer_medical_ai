"""
consumer_medical_ai/ai/llm_service.py
Orchestrates the LLM pipeline for:
  1. RAG-powered policy analysis (Chroma + sentence-transformers + Ollama)
  2. Appeal letter generation (structured prompt → Mistral via Ollama)

Uses the locally-running Ollama server (no cloud dependency).
Model: mistral (default) — configure in .env with LLM_MODEL.
"""

from __future__ import annotations
import logging
import textwrap
from datetime import date
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


# ── Lazy imports (heavy — only loaded when first used) ─────────────────────
_chroma_client    = None
_embedding_fn     = None
_collection       = None


def _get_chroma_collection():
    """Initialise Chroma vector store (lazy, singleton)."""
    global _chroma_client, _embedding_fn, _collection
    if _collection is not None:
        return _collection

    from ..core.settings import get_settings
    import chromadb
    from chromadb.utils import embedding_functions

    s = get_settings()
    _chroma_client = chromadb.PersistentClient(path=str(s.chroma_dir))
    _embedding_fn  = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="all-MiniLM-L6-v2"
    )
    _collection = _chroma_client.get_or_create_collection(
        name="policy_documents",
        embedding_function=_embedding_fn,
        metadata={"hnsw:space": "cosine"},
    )
    logger.info(f"Chroma collection ready. Documents: {_collection.count()}")
    return _collection


def index_policy_document(text: str, doc_id: str, metadata: dict | None = None) -> None:
    """Add a policy/EOB document to the vector store for RAG retrieval."""
    collection = _get_chroma_collection()
    # Split into ~500-char chunks with 50-char overlap
    chunks, size, overlap = [], 500, 50
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        start += size - overlap

    ids   = [f"{doc_id}_chunk_{i}" for i in range(len(chunks))]
    metas = [{**(metadata or {}), "doc_id": doc_id, "chunk": i} for i in range(len(chunks))]
    collection.add(documents=chunks, ids=ids, metadatas=metas)
    logger.info(f"Indexed {len(chunks)} chunks for doc '{doc_id}'")


def retrieve_policy_context(query: str, n_results: int = 5) -> str:
    """Semantic search over indexed policy documents. Returns concatenated context."""
    try:
        collection = _get_chroma_collection()
        if collection.count() == 0:
            return ""
        results = collection.query(query_texts=[query], n_results=min(n_results, collection.count()))
        docs = results.get("documents", [[]])[0]
        return "\n\n---\n\n".join(docs)
    except Exception as e:
        logger.warning(f"RAG retrieval failed: {e}")
        return ""


# ── Ollama LLM call ────────────────────────────────────────────────────────
def _call_ollama(prompt: str, system: str = "") -> str:
    """Call the locally-running Ollama server."""
    from ..core.settings import get_settings
    import ollama

    s = get_settings()
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    try:
        response = ollama.chat(
            model=s.llm_model,
            messages=messages,
            options={
                "temperature": s.llm_temperature,
                "num_predict": s.llm_max_tokens,
            }
        )
        return response["message"]["content"].strip()
    except Exception as e:
        logger.error(f"Ollama call failed: {e}")
        return f"[LLM ERROR: {e}. Ensure Ollama is running: ollama serve]"


# ── Letter templates ────────────────────────────────────────────────────────
SYSTEM_PROMPT = textwrap.dedent("""
    You are an expert medical billing advocate and healthcare attorney assistant.
    You help patients write formal, factual, and effective appeal letters
    to challenge medical billing errors and wrongful insurance denials.
    Always cite specific CPT codes, dollar amounts, policy language, and
    applicable laws (No Surprises Act, ERISA, state balance billing protections).
    Write in a professional, assertive but respectful tone.
    Do not invent facts — only use information provided in the prompt.
""").strip()


def generate_appeal_letter(
    patient_name:      str,
    provider_name:     str,
    bill_date:         str,
    total_charged:     float,
    anomaly_summaries: list[str],
    policy_context:    str = "",
    letter_type:       str = "insurance_appeal",
) -> str:
    """
    Generate a formal appeal letter using the LLM.
    letter_type: 'insurance_appeal' | 'provider_dispute' | 'no_surprises_act'
    """
    anomalies_block = "\n".join(f"  - {s}" for s in anomaly_summaries) or "  - General billing concerns"

    if letter_type == "no_surprises_act":
        instruction = (
            "Write a formal dispute letter invoking the No Surprises Act (42 U.S.C. § 300gg-111) "
            "and requesting itemised billing documentation. Reference the patient's right to an "
            "independent dispute resolution (IDR) process."
        )
    elif letter_type == "provider_dispute":
        instruction = (
            "Write a formal billing dispute letter addressed to the provider's billing department. "
            "Request a detailed itemised bill, correction of identified errors, and a reduction "
            "of charges to the applicable Medicare or benchmark rate."
        )
    else:  # insurance_appeal
        instruction = (
            "Write a formal insurance appeal letter addressed to the insurance company's "
            "Appeals Department. Dispute the billing errors, request reprocessing of the claim, "
            "and invoke the patient's rights under their plan documents and applicable law."
        )

    policy_section = (
        f"\n\nRelevant policy context retrieved from documents:\n{policy_context}"
        if policy_context else ""
    )

    prompt = textwrap.dedent(f"""
        {instruction}

        PATIENT INFORMATION:
        - Patient Name: {patient_name}
        - Provider: {provider_name}
        - Bill Date: {bill_date}
        - Total Charged: ${total_charged:,.2f}
        - Today's Date: {date.today().strftime("%B %d, %Y")}

        IDENTIFIED BILLING ISSUES:
        {anomalies_block}
        {policy_section}

        Write the complete formal letter now. Include:
        1. A formal salutation and opening statement
        2. Identification of each billing error with specific CPT codes and amounts
        3. Reference to applicable Medicare rates or benchmark pricing
        4. Legal basis for the dispute (No Surprises Act, plan documents, state law)
        5. A specific demand (correction, reprocessing, or refund)
        6. A professional closing with request for written response within 30 days
        7. Signature block for {patient_name}
    """).strip()

    logger.info(f"Generating {letter_type} letter for {patient_name}")
    return _call_ollama(prompt, SYSTEM_PROMPT)


def analyze_bill_with_llm(
    raw_text:      str,
    extracted_data: dict,
    anomaly_summary: str,
) -> str:
    """
    Ask the LLM to provide a plain-English analysis of the bill and its anomalies.
    Returns a patient-friendly explanation.
    """
    # Retrieve any relevant policy context
    policy_ctx = retrieve_policy_context(
        f"medical billing dispute {' '.join(extracted_data.get('cpt_codes', [])[:5])}"
    )

    cpt_list = ", ".join(extracted_data.get("cpt_codes", [])[:10]) or "not identified"
    prompt = textwrap.dedent(f"""
        Analyse the following medical bill information and explain it in plain English
        for a patient. Focus on what might be wrong and why it matters financially.

        BILL SUMMARY:
        - Provider: {extracted_data.get('provider_name', 'Unknown')}
        - Date: {extracted_data.get('bill_date', 'Unknown')}
        - Total Charged: ${extracted_data.get('total_charged', 0):,.2f}
        - Patient Responsibility: ${extracted_data.get('patient_owed', 0):,.2f}
        - CPT Codes Billed: {cpt_list}

        DETECTED ISSUES:
        {anomaly_summary or "None detected by automated analysis."}

        {"POLICY CONTEXT: " + policy_ctx[:800] if policy_ctx else ""}

        Provide a clear, empathetic 3-4 paragraph explanation covering:
        1. What this bill is for (in plain language)
        2. What issues were found and why they matter
        3. What the patient should do next
        4. What savings might be achievable
    """).strip()

    return _call_ollama(prompt, SYSTEM_PROMPT)
