# 🔖 Clawmarks

Persistent bookmark management skill for OpenClaw. Enables your AI agent to automatically capture, categorize, search, and retrieve web resources, building institutional knowledge over time.

## Features

- **Automatic bookmarking** — Agent detects and saves URLs from conversations and research
- **Full-text search** — Find bookmarks by keywords, category, or natural language
- **Learning mode** — Calibrates to your preferences before going full auto
- **Blacklist** — Prevent login pages, email, and other non-resource domains from being bookmarked
- **Access history** — Track when and why bookmarks were accessed
- **Web UI** — Browse, search, add, edit, and delete bookmarks from your browser
- **CSV import/export** — Bulk backup and restore
- **Security hardened** — Parameterized queries, input validation, SSRF prevention, rate limiting
- **404 scanning** — Detect and flag broken links

## Quick Start

```bash
# Clone the repo
git clone https://github.com/ncb0606/clawmarks.git
cd clawmarks

# Run installer
chmod +x install.sh
./install.sh

# Restart OpenClaw gateway
# Tell your agent: "refresh skills"
```

The installer will:
1. Copy skill files to `~/.openclaw/skills/clawmarks/`
2. Create a Python virtual environment with dependencies
3. Initialize the SQLite database with seed bookmarks
4. Seed the default blacklist
5. Generate a random web UI password
6. Print a config snippet to add to your `openclaw.json`

After the installer finishes, copy the printed JSON snippet into your `openclaw.json` under `skills.entries`, then restart the gateway.

## Web UI

After installation, start the web UI:

```bash
cd ~/.openclaw/skills/clawmarks
source venv/bin/activate
python -m src.web_ui.app
```

Then open `http://127.0.0.1:8765` in your browser. Login with the credentials shown during installation.

To expose on your LAN or Tailscale, set `CLAWMARKS_WEB_HOST=0.0.0.0` in your OpenClaw config.

## Agent Tools

Your agent has access to these tools:

| Tool | Description |
|------|-------------|
| `clawmarks_search` | Search bookmarks by keywords, category, or natural language |
| `clawmarks_add` | Add a new bookmark (with blacklist/duplicate checks) |
| `clawmarks_get` | Retrieve a bookmark by UUID or domain |
| `clawmarks_update` | Update bookmark fields |
| `clawmarks_list_recent` | Get recently accessed or added bookmarks |
| `clawmarks_archive` | Soft-delete a bookmark |
| `clawmarks_check_blacklist` | Check if a domain is blacklisted |
| `clawmarks_scan_404` | Scan for broken links |
| `clawmarks_import_csv` | Import bookmarks from CSV |

## Configuration

Environment variables (set in `openclaw.json` under skill env):

| Variable | Default | Description |
|----------|---------|-------------|
| `CLAWMARKS_DB_PATH` | `~/.openclaw/data/clawmarks/clawmarks.db` | Database file path |
| `CLAWMARKS_WEB_HOST` | `127.0.0.1` | Web UI bind address |
| `CLAWMARKS_WEB_PORT` | `8765` | Web UI port |
| `CLAWMARKS_USER` | (required) | Web UI username |
| `CLAWMARKS_PASSWORD` | (required) | Web UI password |
| `CLAWMARKS_AUTH_REQUIRED` | `true` | Enable/disable web UI auth |

See `config.example.yaml` for the full configuration reference.

## CSV Format

Export and import use this CSV format:

```csv
full_url,title,description,category,keywords,usage_context,detailed_notes,importance_score
https://example.com,Example,A test site,Reference,"[""test""]",Testing,Some notes,5
```

At minimum, only `full_url` is required for import. All other fields are optional.

## Testing

```bash
cd ~/.openclaw/skills/clawmarks
source venv/bin/activate
pip install pytest
pytest tests/ -v
```

## Security

- All database queries use parameterized statements (no string interpolation)
- URLs validated for scheme, length, and SSRF (internal IP blocking)
- Fetched page metadata sanitized for prompt injection patterns
- Web UI protected with HTTP Basic Auth and CSP headers
- Rate limiting on automatic additions (10/hour default)
- Field length enforcement on all inputs

## File Structure

```
clawmarks/
├── SKILL.md              # OpenClaw skill definition
├── install.sh            # One-command installer
├── requirements.txt      # Python dependencies
├── config.example.yaml   # Configuration reference
├── README.md
├── src/
│   ├── database/
│   │   ├── schema.sql    # SQLite schema with FTS5
│   │   └── db.py         # Database operations
│   ├── security.py       # Security utilities
│   ├── tools/
│   │   └── handlers.py   # OpenClaw tool handlers
│   └── web_ui/
│       ├── app.py         # Flask application
│       └── templates/     # HTML templates
└── tests/
    └── test_clawmarks.py  # pytest test suite
```

## License

MIT
