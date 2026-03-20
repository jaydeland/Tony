#!/bin/bash
# Launch script for Tony
# Starts the Gardener harness and Dashboard

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Starting Tony ==="

# Verify requirements.txt exists
if [ ! -f "$SCRIPT_DIR/requirements.txt" ]; then
    echo "ERROR: requirements.txt not found in $SCRIPT_DIR"
    echo "Make sure you cloned the full repository."
    exit 1
fi

# Activate virtual environment if it exists
if [ -d ".venv" ]; then
    echo "Activating virtual environment..."
    source .venv/bin/activate
else
    echo "No virtual environment found. Creating..."
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r "$SCRIPT_DIR/requirements.txt"
fi

# Set environment variables
export PYTHONPATH="$SCRIPT_DIR:$PYTHONPATH"

# Install dependencies if needed
if [ ! -f ".venv/.installed" ]; then
    echo "Installing dependencies..."
    pip install -r "$SCRIPT_DIR/requirements.txt"
    touch .venv/.installed
fi

# Start the Dashboard and Gardener
echo "Starting Dashboard and Gardener harness..."
python -m thegardener.harness

# If running with --daemon, start in background
if [ "$1" = "--daemon" ]; then
    echo "Running in daemon mode..."
    nohup python -m thegardener.harness > gardener.log 2>&1 &
    echo "Gardener started with PID $!"
    echo "View logs with: tail -f gardener.log"
else
    # Interactive mode - run in foreground
    python -m thegardener.harness
fi
