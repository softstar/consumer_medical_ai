#!/usr/bin/env bash
# =============================================================================
#  Consumer Medical AI — Linux Service Manager
#
#  Usage:
#    ./manage-services.sh status
#    ./manage-services.sh start
#    ./manage-services.sh stop
#    ./manage-services.sh restart
#    ./manage-services.sh open-ui
#    ./manage-services.sh logs [api|ollama]
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv"
UVICORN="$VENV/bin/uvicorn"
PORT="${CMAI_PORT:-8000}"
MODEL="${CMAI_MODEL:-mistral}"
PID_FILE="$SCRIPT_DIR/logs/api.pid"
LOG_API="$SCRIPT_DIR/logs/api.log"
LOG_OLLAMA="$SCRIPT_DIR/logs/ollama.log"

BOLD='\033[1m'; CYAN='\033[0;36m'; GREEN='\033[0;32m'
YELLOW='\033[0;33m'; RED='\033[0;31m'; NC='\033[0m'

ok()   { echo -e "  ${GREEN}[OK]${NC}  $*"; }
warn() { echo -e "  ${YELLOW}[!!]${NC}  $*"; }
info() { echo -e "       $*"; }

ACTION="${1:-status}"

# ── Helpers ────────────────────────────────────────────────────────────────
api_pid() {
  if [[ -f "$PID_FILE" ]]; then
    local pid; pid=$(cat "$PID_FILE")
    if kill -0 "$pid" 2>/dev/null; then echo "$pid"; fi
  fi
}

api_running() { [[ -n "$(api_pid)" ]]; }
ollama_running() { pgrep -x ollama &>/dev/null; }

# ── STATUS ─────────────────────────────────────────────────────────────────
status_cmd() {
  echo -e "\n${CYAN}${BOLD}Consumer Medical AI — Service Status${NC}\n"

  # API
  if api_running; then
    PID=$(api_pid)
    HEALTH=$(curl -sf "http://localhost:${PORT}/api/health" 2>/dev/null || echo '{}')
    VERSION=$(echo "$HEALTH" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('version','?'))" 2>/dev/null || echo "?")
    STATUS_VAL=$(echo "$HEALTH" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('status','?'))" 2>/dev/null || echo "?")
    ok "API Server     : http://localhost:${PORT}  (PID ${PID}, v${VERSION}, ${STATUS_VAL})"
  else
    warn "API Server     : Not running  (start with: ./manage-services.sh start)"
  fi

  # Ollama
  if ollama_running; then
    ok "Ollama LLM     : Running  (PID $(pgrep -x ollama | head -1))"
  else
    warn "Ollama LLM     : Not running  (start with: ollama serve)"
  fi

  # GPU
  if command -v nvidia-smi &>/dev/null; then
    GPU=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1)
    ok "GPU            : ${GPU:-detected}"
  else
    info "GPU            : None detected (CPU mode)"
  fi

  # Log files
  if [[ -f "$LOG_API" ]]; then
    info "API log        : $LOG_API"
  fi
  echo ""
}

# ── START ──────────────────────────────────────────────────────────────────
start_cmd() {
  echo -e "\n${CYAN}${BOLD}Starting Consumer Medical AI...${NC}"

  if api_running; then
    ok "API server already running (PID $(api_pid))"
    return
  fi

  mkdir -p "$SCRIPT_DIR/logs"

  # Ollama
  if ! ollama_running; then
    info "Starting Ollama server..."
    nohup ollama serve > "$LOG_OLLAMA" 2>&1 &
    sleep 2
    ok "Ollama started"
  else
    ok "Ollama already running"
  fi

  # API
  info "Starting API server on port ${PORT}..."
  cd "$SCRIPT_DIR"
  PYTHONPATH="$SCRIPT_DIR" nohup "$UVICORN" consumer_medical_ai.api.main:app \
    --host 0.0.0.0 --port "$PORT" --reload \
    > "$LOG_API" 2>&1 &
  echo $! > "$PID_FILE"

  # Wait for ready
  local waited=0
  while [[ $waited -lt 20 ]]; do
    sleep 1; waited=$((waited+1))
    if curl -sf "http://localhost:${PORT}/health" &>/dev/null; then
      ok "API server ready (PID $(cat "$PID_FILE"))"
      info "  Web UI: http://localhost:${PORT}/ui"
      return
    fi
  done
  warn "API server may still be starting — check: tail -f $LOG_API"
}

# ── STOP ───────────────────────────────────────────────────────────────────
stop_cmd() {
  echo -e "\n${YELLOW}Stopping Consumer Medical AI...${NC}"

  if api_running; then
    kill "$(api_pid)" 2>/dev/null && ok "API server stopped" || warn "Could not stop API server"
    rm -f "$PID_FILE"
  else
    info "API server was not running"
  fi

  # Also kill any stray uvicorn workers spawned by --reload
  pkill -f "uvicorn consumer_medical_ai" 2>/dev/null && true
  info "Ollama server left running (shared resource — stop with: pkill ollama)"
  ok "Done"
}

# ── RESTART ────────────────────────────────────────────────────────────────
restart_cmd() {
  stop_cmd
  sleep 1
  start_cmd
}

# ── OPEN-UI ────────────────────────────────────────────────────────────────
open_ui_cmd() {
  URL="http://localhost:${PORT}/ui"
  info "Opening $URL"
  if command -v xdg-open &>/dev/null;   then xdg-open   "$URL" &>/dev/null &
  elif command -v gnome-open &>/dev/null; then gnome-open "$URL" &>/dev/null &
  elif command -v open &>/dev/null;      then open       "$URL" &>/dev/null &
  else info "Open manually: $URL"; fi
}

# ── LOGS ───────────────────────────────────────────────────────────────────
logs_cmd() {
  TARGET="${2:-api}"
  case "$TARGET" in
    ollama) tail -f "$LOG_OLLAMA" ;;
    *)      tail -f "$LOG_API" ;;
  esac
}

# ── Dispatch ───────────────────────────────────────────────────────────────
case "$ACTION" in
  status)  status_cmd  ;;
  start)   start_cmd   ;;
  stop)    stop_cmd    ;;
  restart) restart_cmd ;;
  open-ui) open_ui_cmd ;;
  logs)    logs_cmd "$@" ;;
  *)
    echo "Usage: $0 {status|start|stop|restart|open-ui|logs [api|ollama]}"
    exit 1
    ;;
esac
