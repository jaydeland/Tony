#!/usr/bin/env bash
#
# plant.sh - Bootstrap new Gardener instances
#
# This script:
# 1. Checks for required system dependencies (Python, git, gh CLI, ssh-keygen)
# 2. Creates/activates virtual environment if needed
# 3. Installs required Python packages
# 4. Runs the bootstrap.py script to create a new Gardener instance
#
# Usage:
#   ./plant.sh              # Interactive mode with prompts
#   ./plant.sh --name NAME  # Quick setup with Gardener name
#   ./plant.sh --help       # Show help
#

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# ============================================================================
# Helper Functions
# ============================================================================

log_info() {
    echo -e "${BLUE}✓${NC} $1"
}

log_success() {
    echo -e "${GREEN}✓${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}!${NC} $1"
}

log_error() {
    echo -e "${RED}✗${NC} $1"
}

check_command() {
    if ! command -v "$1" &> /dev/null; then
        return 1
    fi
    return 0
}

# ============================================================================
# Usage
# ============================================================================

usage() {
    cat << EOF
${BLUE}plant.sh${NC} - Bootstrap new Gardener instances

${BLUE}Usage:${NC}
  ./plant.sh [OPTIONS]

${BLUE}Options:${NC}
  --name NAME       Gardener name (skips interview)
  --provider PROV   AI Provider: anthropic, openai, ollama (default: anthropic)
  --target PATH     Target directory for new Gardener (default: ./NAME)
  --skip-ssh        Skip SSH deploy key setup
  --skip-interview  Skip interactive interview
  --source REPO     Source repository (default: jasondeland/openseed3)
  --config FILE     Load config from JSON file
  --venv PATH       Use virtual environment at PATH (default: .venv)
  --no-venv         Don't use virtual environment
  -h, --help        Show this help message

${BLUE}Examples:${NC}
  ./plant.sh                           # Interactive setup
  ./plant.sh --name my-gardener        # Quick setup with name
  ./plant.sh --name team-gardener --provider openai
  ./plant.sh --config bootstrap_config.json

${BLUE}Description:${NC}
  This script bootstraps a new Gardener instance by:
  1. Checking system dependencies (Python, git, gh CLI, ssh-keygen)
  2. Setting up Python virtual environment
  3. Installing required Python packages
  4. Running the bootstrap agent to:
     - Clone the openseed3 repository
     - Set up SSH deploy keys
     - Interview user for seed.md configuration
     - Generate customized seed.md

EOF
    exit 0
}

# ============================================================================
# Parse Arguments
# ============================================================================

VENV_PATH=".venv"
USE_VENV=true
BOOTSTRAP_ARGS=()

while [[ $# -gt 0 ]]; do
    case $1 in
        --name)
            BOOTSTRAP_ARGS+=("--name" "$2")
            shift 2
            ;;
        --provider)
            BOOTSTRAP_ARGS+=("--provider" "$2")
            shift 2
            ;;
        --target)
            BOOTSTRAP_ARGS+=("--target" "$2")
            shift 2
            ;;
        --skip-ssh)
            BOOTSTRAP_ARGS+=("--skip-ssh")
            shift
            ;;
        --skip-interview)
            BOOTSTRAP_ARGS+=("--skip-interview")
            shift
            ;;
        --source)
            BOOTSTRAP_ARGS+=("--source" "$2")
            shift 2
            ;;
        --config)
            BOOTSTRAP_ARGS+=("--config" "$2")
            shift 2
            ;;
        --venv)
            VENV_PATH="$2"
            shift 2
            ;;
        --no-venv)
            USE_VENV=false
            shift
            ;;
        -h|--help)
            usage
            ;;
        *)
            log_error "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

# ============================================================================
# Header
# ============================================================================

echo ""
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║                    🌱 plant.sh                            ║"
echo "║         Bootstrap new Gardener instances                  ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo ""

# ============================================================================
# Step 1: Check System Dependencies
# ============================================================================

log_info "Checking system dependencies..."

MISSING_DEPS=()

# Check Python
if check_command python3; then
    PYTHON_CMD="python3"
    log_success "Python 3 found: $($PYTHON_CMD --version)"
elif check_command python; then
    PYTHON_CMD="python"
    log_success "Python found: $($PYTHON_CMD --version)"
else
    MISSING_DEPS+=("python3")
    log_error "Python 3 not found"
fi

# Check git
if check_command git; then
    log_success "git found: $(git --version)"
else
    MISSING_DEPS+=("git")
    log_error "git not found"
fi

# Check gh CLI
if check_command gh; then
    log_success "GitHub CLI found: $(gh --version 2>&1 | head -1)"
else
    MISSING_DEPS+=("gh CLI")
    log_warning "GitHub CLI (gh) not found - install with: brew install gh"
fi

# Check ssh-keygen
if check_command ssh-keygen; then
    log_success "ssh-keygen found"
else
    MISSING_DEPS+=("ssh-keygen")
    log_error "ssh-keygen not found"
fi

if [[ ${#MISSING_DEPS[@]} -gt 0 ]]; then
    log_error "Missing required dependencies: ${MISSING_DEPS[*]}"
    echo ""
    echo "Please install missing dependencies and try again."
    echo ""
    echo "On macOS: brew install python3 git gh openssh"
    echo "On Ubuntu: sudo apt install python3 git openssh-client"
    echo ""
    exit 1
fi

echo ""

# ============================================================================
# Step 2: Setup Virtual Environment
# ============================================================================

if [[ "$USE_VENV" == "true" ]]; then
    log_info "Setting up Python virtual environment..."

    # Detect system Python first (needed for creating venv)
    SYSTEM_PYTHON=$(which python3 || which python)

    if [[ ! -d "$VENV_PATH" ]] || [[ ! -f "$VENV_PATH/bin/pip" ]]; then
        if [[ -d "$VENV_PATH" ]]; then
            log_warning "Virtual environment appears corrupted, recreating..."
            rm -rf "$VENV_PATH"
        fi
        log_info "Creating virtual environment at $VENV_PATH..."
        $SYSTEM_PYTHON -m venv "$VENV_PATH"
        log_success "Virtual environment created"
    else
        log_success "Virtual environment exists at $VENV_PATH"
    fi

    # Activate virtual environment
    source "$VENV_PATH/bin/activate"
    log_success "Virtual environment activated"

    # Use venv's pip and python
    PIP_CMD="$VENV_PATH/bin/pip"
    PYTHON_CMD="$VENV_PATH/bin/python"
else
    log_info "Using system Python..."
    PYTHON_CMD=$(which python3 || which python)
    PIP_CMD="pip3"
fi

echo ""

# ============================================================================
# Step 3: Install Python Dependencies
# ============================================================================

log_info "Installing Python dependencies..."

# Ensure pip is available
if ! $PIP_CMD --version &> /dev/null; then
    log_error "pip not found, trying to install..."
    $PYTHON_CMD -m ensurepip --upgrade 2>/dev/null || true
fi

# Check if bootstrap.py needs anthropic (default provider)
PROVIDER="${BOOTSTRAP_ARGS[1]:-anthropic}"

# Install base requirements
if [[ -f "requirements.txt" ]]; then
    log_info "Installing from requirements.txt..."
    $PIP_CMD install -r requirements.txt --quiet
    log_success "Base requirements installed"
fi

# Install provider-specific package
case $PROVIDER in
    openai)
        log_info "Installing OpenAI provider..."
        $PIP_CMD install 'strands-agents[openai]' --quiet 2>/dev/null || \
            $PIP_CMD install openai --quiet
        ;;
    ollama)
        log_info "Installing Ollama provider..."
        $PIP_CMD install 'strands-agents[ollama]' --quiet 2>/dev/null || \
            $PIP_CMD install strands-agents --quiet
        ;;
    anthropic|*)
        log_info "Installing Anthropic provider..."
        $PIP_CMD install 'strands-agents[anthropic]' --quiet 2>/dev/null || \
            $PIP_CMD install anthropic --quiet
        ;;
esac

# Install strands if not already installed
if ! $PYTHON_CMD -c "import strands" 2>/dev/null; then
    log_info "Installing strands-agents..."
    $PIP_CMD install strands-agents --quiet
fi

log_success "Python dependencies installed"

echo ""

# ============================================================================
# Step 4: Run Bootstrap Script
# ============================================================================

log_info "Starting Gardener bootstrap..."

echo ""
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║              🌱 Planting your Gardener...                 ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo ""

# Run bootstrap.py with collected arguments
$PYTHON_CMD bootstrap/bootstrap.py "${BOOTSTRAP_ARGS[@]}"

EXIT_CODE=$?

echo ""

# ============================================================================
# Step 5: Post-Bootstrap
# ============================================================================

if [[ $EXIT_CODE -eq 0 ]]; then
    log_success "Gardener bootstrap complete!"
    echo ""
    echo "╔═══════════════════════════════════════════════════════════╗"
    echo "║                   🎉 Success!                             ║"
    echo "╚═══════════════════════════════════════════════════════════╝"
    echo ""
    echo "Next steps:"
    echo "  1. cd into your new Gardener directory"
    echo "  2. Review and customize seed.md"
    echo "  3. Install any additional dependencies"
    echo "  4. Run: python bootstrap/bootstrap.py --help"
    echo ""
else
    log_error "Bootstrap failed with exit code $EXIT_CODE"
    echo ""
    echo "╔═══════════════════════════════════════════════════════════╗"
    echo "║                  ⚠️ Failed                               ║"
    echo "╚═══════════════════════════════════════════════════════════╝"
    echo ""
    echo "Check the error message above for details."
    echo "Common issues:"
    echo "  - Missing API key (set ANTHROPIC_API_KEY or OPENAI_API_KEY)"
    echo "  - Network issues cloning repository"
    echo "  - Missing system dependencies"
    echo ""
fi

exit $EXIT_CODE
