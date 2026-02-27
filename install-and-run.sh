#!/usr/bin/env bash
# =============================================================================
#  Consumer Medical AI — Linux Installer & Launcher
#  Supports: Ubuntu 20.04+, Debian 11+, Fedora 37+, RHEL/CentOS 8+, Arch
#
#  Usage:
#    ./install-and-run.sh              # Install everything + launch
#    ./install-and-run.sh --install-only   # Install deps only
#    ./install-and-run.sh --launch-only    # Skip install, launch immediately
#    ./install-and-run.sh --reset-db       # Wipe DB then launch
#    ./install-and-run.sh --port 9000      # Custom port (default: 8000)
#    ./install-and-run.sh --model llama3   # Different Ollama model
#    ./install-and-run.sh --cpu-only       # Skip GPU checks
#
#  Single-line install (run as your normal user, not root):
#    bash <(curl -fsSL https://raw.githubusercontent.com/consumermedicalai/main/install.sh)
# =============================================================================

set -euo pipefail

# ── Defaults ──────────────────────────────────────────────────────────────
PORT=8000
MODEL="mistral"
INSTALL_ONLY=false
LAUNCH_ONLY=false
RESET_DB=false
CPU_ONLY=false
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv"
PYTHON="$VENV/bin/python"
PIP="$VENV/bin/pip"
UVICORN="$VENV/bin/uvicorn"

# ── Argument parsing ───────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --install-only)  INSTALL_ONLY=true ;;
    --launch-only)   LAUNCH_ONLY=true  ;;
    --reset-db)      RESET_DB=true     ;;
    --cpu-only)      CPU_ONLY=true     ;;
    --port)          PORT="$2"; shift  ;;
    --model)         MODEL="$2"; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
  shift
done

# ── Colour helpers ─────────────────────────────────────────────────────────
BOLD='\033[1m'; CYAN='\033[0;36m'; GREEN='\033[0;32m'
YELLOW='\033[0;33m'; RED='\033[0;31m'; NC='\033[0m'

step()  { echo -e "\n${CYAN}${BOLD}[STEP]${NC} $*"; }
ok()    { echo -e "  ${GREEN}[OK]${NC}  $*"; }
warn()  { echo -e "  ${YELLOW}[!!]${NC}  $*"; }
err()   { echo -e "  ${RED}[ERR]${NC} $*"; }
info()  { echo -e "       $*"; }

banner() {
echo -e "${CYAN}${BOLD}"
cat << 'EOF'
  ╔══════════════════════════════════════════════════════════════╗
  ║       CONSUMER MEDICAL AI  —  Linux Installer               ║
  ║   Open-Source Patient Billing Intelligence Platform          ║
  ║   Contact: Softstar-Siletz@outlook.com                       ║
  ╚══════════════════════════════════════════════════════════════╝
EOF
echo -e "${NC}"
}

banner

# ── Detect Linux distribution ──────────────────────────────────────────────
detect_distro() {
  if   command -v apt-get &>/dev/null; then echo "debian"
  elif command -v dnf     &>/dev/null; then echo "fedora"
  elif command -v yum     &>/dev/null; then echo "rhel"
  elif command -v pacman  &>/dev/null; then echo "arch"
  elif command -v zypper  &>/dev/null; then echo "suse"
  else echo "unknown"; fi
}

DISTRO=$(detect_distro)
info "Detected package manager: ${DISTRO}"

# ── Package installer helper ───────────────────────────────────────────────
install_pkg() {
  # $@ = package names (distro-specific names resolved by caller)
  case "$DISTRO" in
    debian) sudo apt-get install -y -q "$@" ;;
    fedora) sudo dnf install -y -q "$@"     ;;
    rhel)   sudo yum install -y -q "$@"     ;;
    arch)   sudo pacman -S --noconfirm "$@" ;;
    suse)   sudo zypper install -y "$@"     ;;
    *)      warn "Unknown distro — please install manually: $*" ;;
  esac
}

# ── Check / install system dependencies ───────────────────────────────────
if [[ "$LAUNCH_ONLY" == false ]]; then

  # ── Python 3.11+ ──────────────────────────────────────────────────────
  step "Checking Python 3.11+"
  PYTHON_OK=false
  for candidate in python3.12 python3.11 python3; do
    if command -v "$candidate" &>/dev/null; then
      VER=$("$candidate" -c "import sys; print(sys.version_info.minor)")
      MAJOR=$("$candidate" -c "import sys; print(sys.version_info.major)")
      if [[ "$MAJOR" -eq 3 && "$VER" -ge 11 ]]; then
        PYTHON_BIN="$candidate"
        ok "Found: $("$candidate" --version)"
        PYTHON_OK=true
        break
      fi
    fi
  done

  if [[ "$PYTHON_OK" == false ]]; then
    warn "Python 3.11+ not found. Installing..."
    case "$DISTRO" in
      debian)
        sudo apt-get update -q
        install_pkg python3.11 python3.11-venv python3.11-dev python3-pip
        PYTHON_BIN=python3.11
        ;;
      fedora|rhel)
        install_pkg python3.11 python3.11-devel
        PYTHON_BIN=python3.11
        ;;
      arch)
        install_pkg python
        PYTHON_BIN=python3
        ;;
      *)
        err "Please install Python 3.11+ manually and re-run."
        exit 1
        ;;
    esac
    ok "Python installed: $($PYTHON_BIN --version)"
  fi

  # ── System packages ────────────────────────────────────────────────────
  step "Installing system packages"

  case "$DISTRO" in
    debian)
      sudo apt-get update -q
      install_pkg \
        tesseract-ocr tesseract-ocr-eng \
        poppler-utils \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b \
        libffi-dev libjpeg-dev libpng-dev \
        curl wget git
      ;;
    fedora)
      install_pkg \
        tesseract tesseract-langpack-eng \
        poppler-utils \
        pango harfbuzz \
        libffi-devel libjpeg-devel libpng-devel \
        curl wget git
      ;;
    rhel)
      # Enable EPEL for tesseract on RHEL/CentOS
      sudo yum install -y epel-release 2>/dev/null || true
      install_pkg \
        tesseract tesseract-langpack-eng \
        poppler-utils \
        pango harfbuzz \
        curl wget git
      ;;
    arch)
      install_pkg \
        tesseract tesseract-data-eng \
        poppler \
        pango harfbuzz \
        curl wget git
      ;;
  esac
  ok "System packages installed"

  # Verify Tesseract
  if command -v tesseract &>/dev/null; then
    ok "Tesseract: $(tesseract --version 2>&1 | head -1)"
  else
    warn "Tesseract not found in PATH — OCR will fall back to pdfplumber"
  fi

  # Verify pdftoppm (poppler)
  if command -v pdftoppm &>/dev/null; then
    ok "Poppler (pdftoppm): $(pdftoppm -v 2>&1 | head -1)"
  else
    warn "pdftoppm not found — PDF rendering may be limited"
  fi

  # ── Virtual environment ────────────────────────────────────────────────
  step "Setting up Python virtual environment"

  # Destroy and recreate if the venv is missing pip (common after interrupted installs)
  if [[ -d "$VENV" ]] && [[ ! -f "$VENV/bin/pip" ]]; then
    warn "Existing venv at $VENV is broken (no pip) — removing and recreating"
    rm -rf "$VENV"
  fi

  if [[ -d "$VENV" ]] && [[ -f "$VENV/bin/pip" ]]; then
    # Do a quick sanity-check to make sure the python binary actually works
    if ! "$PYTHON" -c "import sys" 2>/dev/null; then
      warn "venv python is broken — removing and recreating"
      rm -rf "$VENV"
    fi
  fi

  if [[ ! -d "$VENV" ]]; then
    "$PYTHON_BIN" -m venv "$VENV"
    ok "Virtual environment created at $VENV"
  else
    ok "Virtual environment OK at $VENV"
  fi

  # Hard-verify pip now exists before proceeding
  [[ -f "$VENV/bin/pip" ]] || { die "venv creation failed — $VENV/bin/pip not found. Try: sudo apt install python3-venv"; }

  # ── pip dependencies ───────────────────────────────────────────────────
  step "Installing Python dependencies"
  "$PIP" install --upgrade pip --quiet

  REQS="$SCRIPT_DIR/requirements.txt"
  if [[ -f "$REQS" ]]; then
    "$PIP" install -r "$REQS" --quiet
    ok "All Python packages installed"
  else
    warn "requirements.txt not found — installing core packages directly"
    "$PIP" install --quiet \
      "fastapi>=0.110.0" "uvicorn[standard]>=0.29.0" \
      "sqlalchemy>=2.0.0" "pydantic>=2.6.0" "pydantic-settings>=2.2.0" \
      "python-multipart>=0.0.9" "aiofiles>=23.2.0" "httpx>=0.27.0" \
      "pytesseract>=0.3.10" "Pillow>=10.3.0" "pdf2image>=1.17.0" \
      "pdfplumber>=0.11.0" "python-docx>=1.1.0" "reportlab>=4.1.0" "weasyprint>=61.0" \
      "python-jose[cryptography]>=3.3.0" "passlib[bcrypt]>=1.7.4" \
      "scikit-learn>=1.4.0" "numpy>=1.26.0" "pandas>=2.2.0" \
      "chromadb>=0.5.0" "sentence-transformers>=2.7.0" \
      "langchain>=0.2.0" "langchain-community>=0.2.0" "ollama>=0.2.0" \
      "rich>=13.7.0" "click>=8.1.0" "python-dotenv>=1.0.0"
    ok "Core packages installed"
  fi

  # Install the project package itself in editable mode so
  # 'consumer_medical_ai' is importable from anywhere in the venv
  "$PIP" install -e "$SCRIPT_DIR" --quiet --no-deps
  ok "Package installed in editable mode (importable as 'consumer_medical_ai')"

  # ── Ollama ─────────────────────────────────────────────────────────────
  step "Checking Ollama (local LLM runtime)"
  if ! command -v ollama &>/dev/null; then
    warn "Ollama not found. Installing..."
    curl -fsSL https://ollama.com/install.sh | sh
    ok "Ollama installed"
  else
    ok "Ollama already installed: $(ollama --version 2>/dev/null || echo 'version unknown')"
  fi

  # ── GPU check ──────────────────────────────────────────────────────────
  if [[ "$CPU_ONLY" == false ]]; then
    if command -v nvidia-smi &>/dev/null; then
      GPU_INFO=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1)
      ok "NVIDIA GPU detected: $GPU_INFO"
      info "Ollama will use GPU acceleration automatically."
    else
      info "No NVIDIA GPU detected — running in CPU mode (inference will be slower)."
    fi
  fi

  # ── Pull LLM model ─────────────────────────────────────────────────────
  step "Checking Ollama model: $MODEL"
  # Start ollama serve temporarily to check/pull model
  if ! pgrep -x ollama &>/dev/null; then
    ollama serve &>/dev/null &
    OLLAMA_TEMP_PID=$!
    sleep 3
  fi

  if ! ollama list 2>/dev/null | grep -q "^${MODEL}"; then
    info "Pulling $MODEL model (may take several minutes on first run)..."
    ollama pull "$MODEL"
    ok "Model '$MODEL' ready"
  else
    ok "Model '$MODEL' already available"
  fi

  # ── .env setup ─────────────────────────────────────────────────────────
  step "Configuring environment"
  ENV_FILE="$SCRIPT_DIR/.env"
  if [[ ! -f "$ENV_FILE" ]]; then
    cp "$SCRIPT_DIR/config/.env.example" "$ENV_FILE"
    # Generate a random secret key
    SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
    sed -i "s|CHANGE_ME_USE_A_LONG_RANDOM_STRING_AT_LEAST_32_CHARS|$SECRET|" "$ENV_FILE"
    ok ".env created with random SECRET_KEY"
  else
    ok ".env already exists"
  fi

fi  # end LAUNCH_ONLY guard

# ── Database init ──────────────────────────────────────────────────────────
step "Initialising database"
mkdir -p "$SCRIPT_DIR/data" "$SCRIPT_DIR/logs"

if [[ "$RESET_DB" == true && -f "$SCRIPT_DIR/data/medical_ai.db" ]]; then
  rm -f "$SCRIPT_DIR/data/medical_ai.db"
  warn "Database reset — all previous data deleted"
fi

if [[ ! -f "$SCRIPT_DIR/data/medical_ai.db" ]]; then
  cd "$SCRIPT_DIR"
  "$PYTHON" scripts/init_db.py
  ok "Database initialised"
else
  ok "Database already exists"
fi

# ── Launch ─────────────────────────────────────────────────────────────────
if [[ "$INSTALL_ONLY" == false ]]; then

  step "Launching Consumer Medical AI Platform"

  # Ensure Ollama is running
  if ! pgrep -x ollama &>/dev/null; then
    info "Starting Ollama server..."
    nohup ollama serve > "$SCRIPT_DIR/logs/ollama.log" 2>&1 &
    sleep 2
    ok "Ollama server started (PID $!)"
  else
    ok "Ollama server already running"
  fi

  # API — set PYTHONPATH so 'consumer_medical_ai' package is importable
  info "Starting API server on port ${PORT}..."
  cd "$SCRIPT_DIR"
  PYTHONPATH="$SCRIPT_DIR" nohup "$UVICORN" consumer_medical_ai.api.main:app \
    --host 0.0.0.0 \
    --port "$PORT" \
    --reload \
    > "$SCRIPT_DIR/logs/api.log" 2>&1 &
  API_PID=$!
  echo "$API_PID" > "$SCRIPT_DIR/logs/api.pid"

  # Wait for API to be ready
  info "Waiting for API to be ready..."
  MAX_WAIT=30
  WAITED=0
  while [[ $WAITED -lt $MAX_WAIT ]]; do
    sleep 1
    WAITED=$((WAITED + 1))
    if curl -sf "http://localhost:${PORT}/health" &>/dev/null; then
      ok "API server ready"
      break
    fi
  done

  # Open browser (best-effort)
  UI_URL="http://localhost:${PORT}/ui"
  if command -v xdg-open &>/dev/null; then
    xdg-open "$UI_URL" &>/dev/null &
  elif command -v gnome-open &>/dev/null; then
    gnome-open "$UI_URL" &>/dev/null &
  fi

  echo ""
  echo -e "${GREEN}${BOLD}"
  echo "  ╔══════════════════════════════════════════════════════════╗"
  echo "  ║  Consumer Medical AI is running!                         ║"
  echo "  ║                                                          ║"
  echo "  ║  Web UI  : http://localhost:${PORT}/ui                      ║"
  echo "  ║  API     : http://localhost:${PORT}                         ║"
  echo "  ║  API Docs: http://localhost:${PORT}/docs                    ║"
  echo "  ║                                                          ║"
  echo "  ║  Logs    : logs/api.log  |  logs/ollama.log              ║"
  echo "  ║  Stop    : ./manage-services.sh stop                     ║"
  echo "  ╚══════════════════════════════════════════════════════════╝"
  echo -e "${NC}"
  info "Demo login: demo@consumermedicalai.local / demo1234"
  echo ""

  # Tail logs so the user sees output (Ctrl+C to detach, server keeps running)
  info "Tailing API log (Ctrl+C to detach — server continues running)..."
  tail -f "$SCRIPT_DIR/logs/api.log"
fi
