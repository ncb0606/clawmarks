#!/bin/bash
set -e

echo "🔖 Installing Clawmarks for OpenClaw..."
echo ""

# ---------------------------------------------------------------------------
# Detect Environment
# ---------------------------------------------------------------------------

PYTHON_CMD=$(command -v python3.14 || command -v python3 || echo "python3")
PYTHON_VERSION=$("$PYTHON_CMD" --version 2>&1 | awk '{print $2}')
echo "✓ Python: $PYTHON_VERSION ($PYTHON_CMD)"

# Detect OpenClaw directory
if [ -d "$HOME/.openclaw" ]; then
    OPENCLAW_DIR="$HOME/.openclaw"
elif [ -d "$HOME/clawd" ]; then
    OPENCLAW_DIR="$HOME/clawd"
else
    echo "❌ OpenClaw directory not found (~/.openclaw or ~/clawd)"
    echo "   Please install OpenClaw first."
    exit 1
fi
echo "✓ OpenClaw: $OPENCLAW_DIR"

# Detect Docker
IN_DOCKER=false
if [ -f /.dockerenv ] || grep -q docker /proc/1/cgroup 2>/dev/null; then
    IN_DOCKER=true
    echo "✓ Running inside Docker"
fi

# ---------------------------------------------------------------------------
# Create Directories
# ---------------------------------------------------------------------------

SKILL_DIR="$OPENCLAW_DIR/skills/clawmarks"
DATA_DIR="$OPENCLAW_DIR/data/clawmarks"

mkdir -p "$SKILL_DIR"
mkdir -p "$DATA_DIR"

# ---------------------------------------------------------------------------
# Copy Skill Files
# ---------------------------------------------------------------------------

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "📦 Copying skill files..."
cp -r "$SCRIPT_DIR/src" "$SKILL_DIR/"
cp "$SCRIPT_DIR/requirements.txt" "$SKILL_DIR/"
cp "$SCRIPT_DIR/SKILL.md" "$SKILL_DIR/"
cp "$SCRIPT_DIR/config.example.yaml" "$SKILL_DIR/"

if [ -d "$SCRIPT_DIR/tests" ]; then
    cp -r "$SCRIPT_DIR/tests" "$SKILL_DIR/"
fi

# ---------------------------------------------------------------------------
# Python Environment
# ---------------------------------------------------------------------------

echo "🐍 Setting up Python virtual environment..."
cd "$SKILL_DIR"

if [ ! -d "venv" ]; then
    "$PYTHON_CMD" -m venv venv
fi

# shellcheck disable=SC1091
source venv/bin/activate

echo "📚 Installing dependencies..."
pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet

# ---------------------------------------------------------------------------
# Initialize Database
# ---------------------------------------------------------------------------

export CLAWMARKS_DB_PATH="$DATA_DIR/clawmarks.db"

echo "💾 Initializing database..."
"$PYTHON_CMD" -c "
import sys
sys.path.insert(0, '$SKILL_DIR')
from src.database.db import init_database, seed_blacklist, add_bookmark
init_database('$DATA_DIR/clawmarks.db')
seed_blacklist(db_path='$DATA_DIR/clawmarks.db')
print('✓ Database initialized')
print('✓ Default blacklist seeded')
"

# Seed initial bookmarks
echo "🌱 Seeding initial bookmarks..."
"$PYTHON_CMD" -c "
import sys
sys.path.insert(0, '$SKILL_DIR')
from src.database.db import add_bookmark

seeds = [
    ('https://lite.cnn.com', 'CNN Lite', 'Lightweight text-based news', 'News', [], 'Fast news reading'),
    ('https://erphealth.com', 'ERP Health', 'Healthcare platform', 'Reference', [], 'Seed data'),
    ('https://moltfounders.com/openclaw-mega-cheatsheet', 'OpenClaw Mega Cheatsheet', 'Comprehensive OpenClaw reference guide', 'Documentation', ['openclaw', 'reference', 'cheatsheet'], 'Essential OpenClaw resource'),
]

for url, title, desc, cat, kw, ctx in seeds:
    try:
        result = add_bookmark(url=url, title=title, description=desc, category=cat,
                            keywords=kw, usage_context=ctx, added_by='system',
                            db_path='$DATA_DIR/clawmarks.db')
        status = 'updated' if result.get('was_duplicate') else 'added'
        print(f'  ✓ {status}: {url}')
    except Exception as e:
        print(f'  ⚠ {url}: {e}')
"

# ---------------------------------------------------------------------------
# Generate Credentials
# ---------------------------------------------------------------------------

GENERATED_PASS=$("$PYTHON_CMD" -c "import secrets; print(secrets.token_urlsafe(16))")

# ---------------------------------------------------------------------------
# Generate Config Snippet (user adds manually)
# ---------------------------------------------------------------------------

CONFIG_FILE="$OPENCLAW_DIR/openclaw.json"

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🎉 Clawmarks installation complete!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📍 Skill:    $SKILL_DIR"
echo "📍 Database: $DATA_DIR/clawmarks.db"
echo "📍 Config:   $CONFIG_FILE"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📋 Add this to your openclaw.json under skills.entries:"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
cat <<SNIPPET
"clawmarks": {
  "enabled": true,
  "env": {
    "CLAWMARKS_DB_PATH": "$DATA_DIR/clawmarks.db",
    "CLAWMARKS_USER": "admin",
    "CLAWMARKS_PASSWORD": "$GENERATED_PASS",
    "CLAWMARKS_WEB_HOST": "127.0.0.1",
    "CLAWMARKS_WEB_PORT": "8765",
    "CLAWMARKS_AUTH_REQUIRED": "true"
  }
}
SNIPPET
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "⚠️  SAVE THE PASSWORD ABOVE — it won't be shown again."
echo "   To change it later, edit CLAWMARKS_PASSWORD in openclaw.json"
echo ""
echo "🌐 Web UI:   http://127.0.0.1:8765"
echo "   User:     admin"
echo "   Password: (shown above)"
echo ""
echo "Next steps:"
echo "  1. Add the snippet above to $CONFIG_FILE"
echo "  2. Restart your OpenClaw gateway"
echo "  3. Tell Stella: 'refresh skills' or 'list skills'"
echo "  4. To start the web UI manually:"
echo "     cd $SKILL_DIR && source venv/bin/activate"
echo "     python -m src.web_ui.app"
echo ""
