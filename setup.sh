#!/bin/bash
# setup.sh — One-time setup for the ORCA Transit Dashboard.
# Run this once after cloning/downloading the project.

set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo ""
echo "🚌  ORCA Transit Dashboard Setup"
echo "================================"
echo ""

# Check Python
PYTHON_BIN=$(command -v python || command -v python3 || echo "")
if [ -z "$PYTHON_BIN" ]; then
    echo "❌  Python is required. Install from https://python.org"
    exit 1
fi
echo "✓  Python $($PYTHON_BIN --version | cut -d' ' -f2)"

# Install Python dependencies
echo "→  Installing Python dependencies..."
$PYTHON_BIN -m pip install playwright python-dotenv --quiet 2>&1 | grep -v "^$" || true

echo "→  Installing Playwright browser (Chromium)..."
$PYTHON_BIN -m playwright install chromium --quiet 2>/dev/null || playwright install chromium --quiet
echo "✓  Dependencies installed"

# Create data directory
mkdir -p data
echo "✓  data/ directory ready"

# Create .env if missing
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo ""
    echo "⚠️   Created .env — you need to add your myorca.com credentials:"
    echo ""
    echo "    nano $SCRIPT_DIR/.env"
    echo ""
else
    echo "✓  .env already exists"
fi

# Make scripts executable
chmod +x fetch_orca.py update.sh 2>/dev/null || true

echo ""
echo "✅  Setup complete! Next steps:"
echo ""
echo "  1. Add your credentials:"
echo "     nano $SCRIPT_DIR/.env"
echo ""
echo "  2. Test the ORCA fetcher (opens browser so you can see it working):"
echo "     python $SCRIPT_DIR/fetch_orca.py --login"
echo ""
echo "  3. Start the dashboard:"
echo "     python $SCRIPT_DIR/server.py"
echo "     Then open http://localhost:8080"
echo ""
echo "  4. Set up daily auto-fetch (runs every morning at 8 AM):"
echo "     bash $SCRIPT_DIR/install_launchd.sh"
echo ""
