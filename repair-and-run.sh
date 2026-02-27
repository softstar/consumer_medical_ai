#!/usr/bin/env bash
# =============================================================================
#  Consumer Medical AI — Repair & Relaunch
#
#  Run this if install-and-run.sh fails with a broken venv error:
#    cd /opt/consumer_medical_ai   (or wherever you installed it)
#    chmod +x repair-and-run.sh
#    ./repair-and-run.sh
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv"
PORT="${CMAI_PORT:-8000}"
MODEL="${CMAI_MODEL:-mistral}"

BOLD='\033[1m'; CYAN='\033[0;36m'; GREEN='\033[0;32m'
YELLOW='\033[0;33m'; RED='\033[0;31m'; NC='\033[0m'

ok()   { echo -e "  ${GREEN}[OK]${NC}  $*"; }
warn() { echo -e "  ${YELLOW}[!!]${NC}  $*"; }
info() { echo -e "       $*"; }
step() { echo -e "\n${CYAN}${BOLD}[STEP]${NC} $*"; }
die()  { echo -e "\n${RED}[ERR]${NC}  $*\n"; exit 1; }

echo -e "${CYAN}${BOLD}"
echo "  ╔══════════════════════════════════════════════════════════════╗"
echo "  ║   Consumer Medical AI — Repair & Relaunch                   ║"
echo "  ╚══════════════════════════════════════════════════════════════╝"
echo -e "${NC}"
info "Project directory: $SCRIPT_DIR"

# ── Find working Python 3.11+ ───────────────────────────────────────────────
step "Finding Python 3.11+"
PYTHON_BIN=""
for candidate in python3.12 python3.11 python3 python; do
  if command -v "$candidate" &>/dev/null; then
    MINOR=$("$candidate" -c "import sys; print(sys.version_info.minor)" 2>/dev/null || echo 0)
    MAJOR=$("$candidate" -c "import sys; print(sys.version_info.major)" 2>/dev/null || echo 0)
    if [[ "$MAJOR" -eq 3 && "$MINOR" -ge 11 ]]; then
      PYTHON_BIN="$candidate"
      ok "Using: $("$candidate" --version) at $(command -v "$candidate")"
      break
    fi
  fi
done
[[ -z "$PYTHON_BIN" ]] && die "Python 3.11+ not found. Install with: sudo apt install python3.11 python3.11-venv"

# ── Wipe and recreate venv ───────────────────────────────────────────────────
step "Rebuilding virtual environment"
if [[ -d "$VENV" ]]; then
  warn "Removing broken venv at $VENV"
  rm -rf "$VENV"
fi

"$PYTHON_BIN" -m venv "$VENV"
ok "Fresh venv created at $VENV"

PYTHON="$VENV/bin/python"
PIP="$VENV/bin/pip"
UVICORN="$VENV/bin/uvicorn"

# Sanity-check
"$PYTHON" -c "import sys; print('  venv python:', sys.version)"
"$PIP" --version | head -1 | sed 's/^/  pip: /'

# ── Upgrade pip ─────────────────────────────────────────────────────────────
step "Upgrading pip"
"$PIP" install --upgrade pip --quiet
ok "pip upgraded"

# ── Install Python packages ──────────────────────────────────────────────────
step "Installing Python dependencies (this takes a few minutes)"

REQS="$SCRIPT_DIR/requirements.txt"
if [[ -f "$REQS" ]]; then
  info "Installing from requirements.txt..."
  "$PIP" install -r "$REQS" 2>&1 | grep -E "^(Successfully|ERROR|WARNING: pip|Collecting)" | head -40 || true
  ok "requirements.txt packages installed"
else
  warn "requirements.txt not found — installing core packages"
  "$PIP" install \
    "fastapi>=0.110.0" \
    "uvicorn[standard]>=0.29.0" \
    "sqlalchemy>=2.0.0" \
    "alembic>=1.13.0" \
    "pydantic>=2.6.0" \
    "pydantic-settings>=2.2.0" \
    "python-multipart>=0.0.9" \
    "aiofiles>=23.2.0" \
    "httpx>=0.27.0" \
    "jinja2>=3.1.0" \
    "python-jose[cryptography]>=3.3.0" \
    "passlib[bcrypt]>=1.7.4" \
    "pytesseract>=0.3.10" \
    "Pillow>=10.3.0" \
    "pdf2image>=1.17.0" \
    "pdfplumber>=0.11.0" \
    "pypdf>=4.1.0" \
    "python-docx>=1.1.0" \
    "reportlab>=4.1.0" \
    "weasyprint>=61.0" \
    "scikit-learn>=1.4.0" \
    "numpy>=1.26.0" \
    "pandas>=2.2.0" \
    "sentence-transformers>=2.7.0" \
    "chromadb>=0.5.0" \
    "langchain>=0.2.0" \
    "langchain-community>=0.2.0" \
    "ollama>=0.2.0" \
    "requests>=2.31.0" \
    "python-dotenv>=1.0.0" \
    "rich>=13.7.0" \
    "click>=8.1.0" \
    "tenacity>=8.2.0" \
    "cachetools>=5.3.0" \
    "python-dateutil>=2.9.0" \
    2>&1 | grep -E "^(Successfully|ERROR)" | head -20 || true
  ok "Core packages installed"
fi

# ── Install the project package itself ──────────────────────────────────────
step "Installing project package"
if [[ -f "$SCRIPT_DIR/pyproject.toml" ]] || [[ -f "$SCRIPT_DIR/setup.py" ]]; then
  "$PIP" install -e "$SCRIPT_DIR" --no-deps --quiet
  ok "Package installed in editable mode"
else
  # No pyproject.toml yet — just ensure PYTHONPATH will work
  info "No pyproject.toml found — will use PYTHONPATH instead"
fi

# ── Verify critical imports ──────────────────────────────────────────────────
step "Verifying installs"
FAILED=0
for pkg in fastapi uvicorn sqlalchemy pydantic; do
  if "$PYTHON" -c "import $pkg" 2>/dev/null; then
    ok "$pkg"
  else
    warn "$pkg — MISSING (install may have failed)"
    FAILED=$((FAILED+1))
  fi
done
[[ $FAILED -gt 0 ]] && warn "$FAILED package(s) missing — check pip output above"

# ── .env setup ───────────────────────────────────────────────────────────────
step "Checking configuration"
ENV_FILE="$SCRIPT_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  if [[ -f "$SCRIPT_DIR/config/.env.example" ]]; then
    cp "$SCRIPT_DIR/config/.env.example" "$ENV_FILE"
    SECRET=$("$PYTHON" -c "import secrets; print(secrets.token_hex(32))")
    sed -i "s|CHANGE_ME_USE_A_LONG_RANDOM_STRING_AT_LEAST_32_CHARS|$SECRET|" "$ENV_FILE"
    ok ".env created with random SECRET_KEY"
  else
    warn "No .env.example found — creating minimal .env"
    cat > "$ENV_FILE" << ENVEOF
APP_NAME=Consumer Medical AI
APP_VERSION=0.1.0
DEBUG=false
SECRET_KEY=$("$PYTHON" -c "import secrets; print(secrets.token_hex(32))")
API_PORT=${PORT}
DATABASE_URL=sqlite:///./data/medical_ai.db
OLLAMA_BASE_URL=http://localhost:11434
LLM_MODEL=${MODEL}
LLM_MAX_TOKENS=2048
LLM_TEMPERATURE=0.1
TESSERACT_CMD=
POPPLER_PATH=
ENVEOF
    ok ".env created"
  fi
else
  ok ".env already exists"
fi

# ── Database ─────────────────────────────────────────────────────────────────
step "Initialising database"
mkdir -p "$SCRIPT_DIR/data" "$SCRIPT_DIR/logs"

if [[ ! -f "$SCRIPT_DIR/data/medical_ai.db" ]]; then
  cd "$SCRIPT_DIR"
  PYTHONPATH="$SCRIPT_DIR" "$PYTHON" scripts/init_db.py
  ok "Database initialised at data/medical_ai.db"
else
  ok "Database already exists"
fi

# ── Ollama ────────────────────────────────────────────────────────────────────
step "Checking Ollama"
if ! command -v ollama &>/dev/null; then
  warn "Ollama not found. Installing..."
  curl -fsSL https://ollama.com/install.sh | sh
  ok "Ollama installed"
else
  ok "Ollama found: $(ollama --version 2>/dev/null || echo 'installed')"
fi

if ! pgrep -x ollama &>/dev/null; then
  info "Starting Ollama server..."
  nohup ollama serve > "$SCRIPT_DIR/logs/ollama.log" 2>&1 &
  sleep 3
  ok "Ollama started"
else
  ok "Ollama already running"
fi

# Pull model if needed
if ! ollama list 2>/dev/null | grep -q "^${MODEL}"; then
  info "Pulling ${MODEL} model (first time — may take several minutes)..."
  ollama pull "$MODEL"
  ok "Model '${MODEL}' ready"
else
  ok "Model '${MODEL}' already present"
fi

# ── Launch ─────────────────────────────────────────────────────────────────────
step "Launching Consumer Medical AI on port ${PORT}"
cd "$SCRIPT_DIR"

# Kill any stale uvicorn from previous attempts
pkill -f "uvicorn consumer_medical_ai" 2>/dev/null && sleep 1 || true

PYTHONPATH="$SCRIPT_DIR" nohup "$UVICORN" \
  consumer_medical_ai.api.main:app \
  --host 0.0.0.0 \
  --port "${PORT}" \
  --reload \
  > "$SCRIPT_DIR/logs/api.log" 2>&1 &
echo $! > "$SCRIPT_DIR/logs/api.pid"
ok "API server starting (PID $(cat "$SCRIPT_DIR/logs/api.pid"))"

# Wait for ready
info "Waiting for API to be ready..."
for i in $(seq 1 30); do
  sleep 1
  if curl -sf "http://localhost:${PORT}/health" &>/dev/null; then
    ok "API is up!"
    break
  fi
  if [[ $i -eq 30 ]]; then
    warn "API did not respond in 30s — check: tail -f $SCRIPT_DIR/logs/api.log"
  fi
done

# Open browser
URL="http://localhost:${PORT}/ui"
if command -v xdg-open &>/dev/null; then xdg-open "$URL" &>/dev/null & fi || true

echo ""
echo -e "${GREEN}${BOLD}"
echo "  ╔══════════════════════════════════════════════════════════╗"
echo "  ║  Consumer Medical AI is running!                         ║"
echo "  ║                                                          ║"
echo "  ║  Web UI  : http://localhost:${PORT}/ui                      ║"
echo "  ║  API Docs: http://localhost:${PORT}/docs                    ║"
echo "  ║  Logs    : tail -f $SCRIPT_DIR/logs/api.log"
echo "  ║  Stop    : ./manage-services.sh stop                     ║"
echo "  ╚══════════════════════════════════════════════════════════╝"
echo -e "${NC}"
info "Demo login: demo@consumermedicalai.local / demo1234"
echo ""
tail -f "$SCRIPT_DIR/logs/api.log"
