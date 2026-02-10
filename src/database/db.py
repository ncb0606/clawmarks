"""
Clawmarks Database Operations
Core CRUD, search, history, and blacklist management.
All queries are parameterized to prevent SQL injection.
"""

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_DB_PATH = os.path.expanduser("~/.openclaw/data/clawmarks/clawmarks.db")
DB_PATH = os.environ.get("CLAWMARKS_DB_PATH", DEFAULT_DB_PATH)
SCHEMA_FILE = Path(__file__).parent / "schema.sql"

MAX_LENGTHS = {
    "url": 2048,
    "title": 500,
    "description": 1000,
    "usage_context": 500,
    "detailed_notes": 1500,
    "keywords": 500,
}

ALLOWED_CATEGORIES = [
    "Development", "Research", "Tools", "Documentation",
    "News", "Reference", "Custom",
]

# ---------------------------------------------------------------------------
# Connection Management
# ---------------------------------------------------------------------------

@contextmanager
def get_connection(db_path: str | None = None):
    """Thread-safe connection context manager with WAL mode."""
    path = db_path or DB_PATH
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_database(db_path: str | None = None):
    """Initialize the database from schema.sql."""
    path = db_path or DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    schema_sql = SCHEMA_FILE.read_text()
    with get_connection(path) as conn:
        conn.executescript(schema_sql)


def get_schema_version(db_path: str | None = None) -> int:
    """Return current schema version."""
    with get_connection(db_path) as conn:
        try:
            row = conn.execute(
                "SELECT MAX(version) FROM schema_version"
            ).fetchone()
            return row[0] or 0
        except sqlite3.OperationalError:
            return 0

# ---------------------------------------------------------------------------
# URL Helpers
# ---------------------------------------------------------------------------

def normalize_url(url: str) -> str:
    """Normalize URL for consistent storage and duplicate detection."""
    url = url.strip()
    # Only add scheme if not already present
    url_lower = url.lower()
    if not url_lower.startswith(("http://", "https://", "//")):
        url = "https://" + url
    parsed = urlparse(url)
    # Lowercase scheme and host
    scheme = parsed.scheme.lower() if parsed.scheme else "https"
    netloc = parsed.netloc.lower()
    # Strip trailing slash from path unless path is meaningful
    path = parsed.path
    if path == "/" or (path.endswith("/") and len(path) > 1):
        path = path.rstrip("/")
    # Reconstruct
    normalized = f"{scheme}://{netloc}{path}"
    if parsed.query:
        normalized += f"?{parsed.query}"
    if parsed.fragment:
        normalized += f"#{parsed.fragment}"
    return normalized


def extract_domain_parts(url: str) -> tuple[str, str | None]:
    """Extract domain and subdomain from URL.

    Returns (domain, subdomain) where domain is the registrable domain
    and subdomain is the prefix (e.g., 'docs' from 'docs.example.com').
    """
    parsed = urlparse(url)
    hostname = parsed.netloc.lower()
    # Remove port
    hostname = hostname.split(":")[0]
    parts = hostname.split(".")
    if len(parts) <= 2:
        return hostname, None
    # Simple heuristic: last two parts are the domain
    # Handles most cases; doesn't handle co.uk etc. perfectly
    domain = ".".join(parts[-2:])
    subdomain = ".".join(parts[:-2])
    if subdomain == "www":
        return domain, None
    return domain, subdomain or None

# ---------------------------------------------------------------------------
# Input Validation
# ---------------------------------------------------------------------------

def validate_field_length(field: str, value: str) -> bool:
    """Check a field value against maximum length."""
    max_len = MAX_LENGTHS.get(field, 1000)
    return len(value) <= max_len


def validate_url(url: str) -> tuple[bool, str]:
    """Validate and sanitize URL.

    Returns (is_valid, sanitized_url_or_error_message).
    """
    if len(url) > MAX_LENGTHS["url"]:
        return False, "URL exceeds maximum length of 2048 characters"
    try:
        parsed = urlparse(url)
    except Exception as exc:
        return False, f"Invalid URL format: {exc}"
    if parsed.scheme not in ("http", "https", ""):
        return False, "Only HTTP/HTTPS URLs are allowed"
    if not parsed.netloc and not parsed.path:
        return False, "URL must have a valid domain"
    normalized = normalize_url(url)
    return True, normalized


def validate_keywords(keywords: list | str | None) -> list[str]:
    """Normalize keywords to a list of strings."""
    if keywords is None:
        return []
    if isinstance(keywords, str):
        try:
            keywords = json.loads(keywords)
        except json.JSONDecodeError:
            keywords = [k.strip() for k in keywords.split(",") if k.strip()]
    return [str(k).strip()[:100] for k in keywords][:20]  # Max 20 keywords, 100 chars each


def sanitize_text(text: str | None, max_length: int = 1000) -> str:
    """Strip control characters and enforce length."""
    if text is None:
        return ""
    # Remove null bytes and control chars except newline/tab
    cleaned = "".join(
        ch for ch in text
        if ch in ("\n", "\t") or (ord(ch) >= 32)
    )
    return cleaned[:max_length]

# ---------------------------------------------------------------------------
# Bookmark CRUD
# ---------------------------------------------------------------------------

def add_bookmark(
    url: str,
    title: str = "",
    description: str = "",
    category: str = "Custom",
    keywords: list[str] | None = None,
    usage_context: str = "",
    detailed_notes: str = "",
    added_by: str = "user",
    importance_score: int = 5,
    metadata: dict | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Add a new bookmark. Returns the bookmark dict or raises on error."""
    # Validate URL
    valid, result = validate_url(url)
    if not valid:
        raise ValueError(result)
    normalized_url = result

    # Check blacklist
    domain, subdomain = extract_domain_parts(normalized_url)
    if is_blacklisted(domain, db_path=db_path):
        raise ValueError(f"Domain '{domain}' is blacklisted")

    # Sanitize inputs
    title = sanitize_text(title, MAX_LENGTHS["title"])
    description = sanitize_text(description, MAX_LENGTHS["description"])
    usage_context = sanitize_text(usage_context, MAX_LENGTHS["usage_context"])
    detailed_notes = sanitize_text(detailed_notes, MAX_LENGTHS["detailed_notes"])
    kw_list = validate_keywords(keywords)
    kw_json = json.dumps(kw_list)

    # Validate category
    if category not in ALLOWED_CATEGORIES:
        category = "Custom"

    # Clamp importance
    importance_score = max(1, min(10, importance_score))

    bookmark_uuid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    with get_connection(db_path) as conn:
        # Check for duplicate
        existing = conn.execute(
            "SELECT uuid, full_url, access_count FROM bookmarks WHERE full_url = ? AND status = 'active'",
            (normalized_url,),
        ).fetchone()

        if existing:
            # Update existing: bump access, merge notes
            conn.execute(
                """UPDATE bookmarks SET
                    last_accessed = ?,
                    access_count = access_count + 1,
                    detailed_notes = CASE
                        WHEN ? != '' AND detailed_notes NOT LIKE '%' || ? || '%'
                        THEN SUBSTR(detailed_notes || char(10) || ?, 1, 1500)
                        ELSE detailed_notes
                    END
                WHERE uuid = ?""",
                (now, detailed_notes, detailed_notes, detailed_notes, existing["uuid"]),
            )
            _log_history(conn, existing["uuid"], "accessed", "Duplicate add - updated existing", added_by)
            updated = get_bookmark_by_uuid(existing["uuid"], db_path=db_path)
            if updated:
                updated["was_duplicate"] = True
            return updated or {}

        conn.execute(
            """INSERT INTO bookmarks
                (uuid, domain, subdomain, full_url, title, description, category,
                 keywords, usage_context, detailed_notes, date_added, last_accessed,
                 access_count, added_by, importance_score, status, metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'active', ?)""",
            (
                bookmark_uuid, domain, subdomain, normalized_url, title,
                description, category, kw_json, usage_context, detailed_notes,
                now, now, added_by, importance_score,
                json.dumps(metadata) if metadata else None,
            ),
        )
        _log_history(conn, bookmark_uuid, "added", usage_context or "New bookmark", added_by)

    bookmark = get_bookmark_by_uuid(bookmark_uuid, db_path=db_path)
    if bookmark:
        bookmark["was_duplicate"] = False
    return bookmark or {}


def get_bookmark_by_uuid(bookmark_uuid: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Retrieve a single bookmark by UUID."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM bookmarks WHERE uuid = ?", (bookmark_uuid,)
        ).fetchone()
        if row:
            return _row_to_dict(row)
    return None


def get_bookmark_by_domain(domain: str, db_path: str | None = None) -> list[dict[str, Any]]:
    """Retrieve bookmarks matching a domain (includes subdomains)."""
    domain = domain.lower().strip()
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM bookmarks WHERE domain = ? AND status = 'active' ORDER BY access_count DESC",
            (domain,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def update_bookmark(
    bookmark_uuid: str,
    fields: dict[str, Any],
    triggered_by: str = "user",
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Update specified fields on a bookmark. Returns updated bookmark."""
    UPDATABLE = {
        "title", "description", "category", "keywords", "usage_context",
        "detailed_notes", "importance_score", "status", "metadata",
    }
    to_update = {k: v for k, v in fields.items() if k in UPDATABLE}
    if not to_update:
        raise ValueError("No valid fields to update")

    # Sanitize
    if "title" in to_update:
        to_update["title"] = sanitize_text(to_update["title"], MAX_LENGTHS["title"])
    if "description" in to_update:
        to_update["description"] = sanitize_text(to_update["description"], MAX_LENGTHS["description"])
    if "usage_context" in to_update:
        to_update["usage_context"] = sanitize_text(to_update["usage_context"], MAX_LENGTHS["usage_context"])
    if "detailed_notes" in to_update:
        to_update["detailed_notes"] = sanitize_text(to_update["detailed_notes"], MAX_LENGTHS["detailed_notes"])
    if "keywords" in to_update:
        to_update["keywords"] = json.dumps(validate_keywords(to_update["keywords"]))
    if "importance_score" in to_update:
        to_update["importance_score"] = max(1, min(10, int(to_update["importance_score"])))
    if "category" in to_update and to_update["category"] not in ALLOWED_CATEGORIES:
        to_update["category"] = "Custom"

    set_clause = ", ".join(f"{k} = ?" for k in to_update)
    values = list(to_update.values())
    values.append(bookmark_uuid)

    with get_connection(db_path) as conn:
        conn.execute(
            f"UPDATE bookmarks SET {set_clause} WHERE uuid = ?",
            values,
        )
        _log_history(
            conn, bookmark_uuid, "modified",
            f"Updated: {', '.join(to_update.keys())}", triggered_by,
        )
    return get_bookmark_by_uuid(bookmark_uuid, db_path=db_path)


def archive_bookmark(
    bookmark_uuid: str,
    reason: str = "",
    status: str = "archived",
    triggered_by: str = "user",
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Archive (soft delete) a bookmark."""
    if status not in ("archived", "suggest_delete"):
        status = "archived"
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE bookmarks SET status = ? WHERE uuid = ?",
            (status, bookmark_uuid),
        )
        _log_history(conn, bookmark_uuid, "archived", reason or f"Status set to {status}", triggered_by)
    return get_bookmark_by_uuid(bookmark_uuid, db_path=db_path)


def delete_bookmark(bookmark_uuid: str, triggered_by: str = "user", db_path: str | None = None) -> bool:
    """Permanently delete a bookmark. Returns True if deleted."""
    with get_connection(db_path) as conn:
        # Log before delete (cascade will remove history, so log won't persist — that's fine)
        cursor = conn.execute("DELETE FROM bookmarks WHERE uuid = ?", (bookmark_uuid,))
        return cursor.rowcount > 0


def restore_bookmark(bookmark_uuid: str, triggered_by: str = "user", db_path: str | None = None) -> dict[str, Any] | None:
    """Restore an archived bookmark to active status."""
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE bookmarks SET status = 'active' WHERE uuid = ?",
            (bookmark_uuid,),
        )
        _log_history(conn, bookmark_uuid, "restored", "Restored to active", triggered_by)
    return get_bookmark_by_uuid(bookmark_uuid, db_path=db_path)

# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

def search_bookmarks(
    query: str,
    category: str | None = None,
    limit: int = 10,
    include_archived: bool = False,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Full-text search with optional category filter."""
    limit = max(1, min(100, limit))
    query = sanitize_text(query, 200)

    conditions = []
    params: list[Any] = []

    if not include_archived:
        conditions.append("b.status = 'active'")
    if category:
        conditions.append("b.category = ?")
        params.append(category)

    where = " AND ".join(conditions) if conditions else "1=1"

    with get_connection(db_path) as conn:
        if query.strip():
            # FTS5 search with rank
            fts_query = query.replace('"', '""')
            sql = f"""
                SELECT b.*, rank
                FROM bookmarks_fts fts
                JOIN bookmarks b ON b.rowid = fts.rowid
                WHERE bookmarks_fts MATCH ? AND {where}
                ORDER BY rank
                LIMIT ?
            """
            params = [fts_query] + params + [limit]
        else:
            sql = f"""
                SELECT b.*, 0 as rank
                FROM bookmarks b
                WHERE {where}
                ORDER BY b.access_count DESC, b.last_accessed DESC
                LIMIT ?
            """
            params.append(limit)

        rows = conn.execute(sql, params).fetchall()

        # Record access for returned results
        now = datetime.now(timezone.utc).isoformat()
        for row in rows:
            conn.execute(
                "UPDATE bookmarks SET last_accessed = ?, access_count = access_count + 1 WHERE uuid = ?",
                (now, row["uuid"]),
            )

        return [_row_to_dict(r) for r in rows]


def list_recent(
    limit: int = 10,
    sort_by: str = "accessed",
    include_archived: bool = False,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """List recently accessed or added bookmarks."""
    limit = max(1, min(50, limit))
    order_col = "last_accessed" if sort_by == "accessed" else "date_added"
    status_filter = "" if include_archived else "WHERE status = 'active'"

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM bookmarks {status_filter} ORDER BY {order_col} DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def list_all_bookmarks(
    status: str | None = "active",
    category: str | None = None,
    sort_by: str = "date_added",
    sort_order: str = "DESC",
    limit: int = 100,
    offset: int = 0,
    db_path: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """List bookmarks with filtering and pagination. Returns (bookmarks, total_count)."""
    conditions = []
    params: list[Any] = []

    if status:
        conditions.append("status = ?")
        params.append(status)
    if category:
        conditions.append("category = ?")
        params.append(category)

    where = "WHERE " + " AND ".join(conditions) if conditions else ""

    allowed_sorts = {"date_added", "last_accessed", "access_count", "importance_score", "domain", "title", "category"}
    if sort_by not in allowed_sorts:
        sort_by = "date_added"
    if sort_order.upper() not in ("ASC", "DESC"):
        sort_order = "DESC"

    with get_connection(db_path) as conn:
        count_row = conn.execute(f"SELECT COUNT(*) FROM bookmarks {where}", params).fetchone()
        total = count_row[0]

        rows = conn.execute(
            f"SELECT * FROM bookmarks {where} ORDER BY {sort_by} {sort_order} LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()

        return [_row_to_dict(r) for r in rows], total

# ---------------------------------------------------------------------------
# Access History
# ---------------------------------------------------------------------------

def get_history(
    bookmark_uuid: str | None = None,
    limit: int = 50,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Get access history, optionally filtered by bookmark."""
    with get_connection(db_path) as conn:
        if bookmark_uuid:
            rows = conn.execute(
                "SELECT * FROM access_history WHERE bookmark_uuid = ? ORDER BY timestamp DESC LIMIT ?",
                (bookmark_uuid, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM access_history ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


def _log_history(
    conn: sqlite3.Connection,
    bookmark_uuid: str,
    action: str,
    context: str,
    triggered_by: str,
):
    """Internal: log an access history entry within an existing transaction."""
    conn.execute(
        """INSERT INTO access_history (bookmark_uuid, timestamp, action, context, triggered_by)
        VALUES (?, ?, ?, ?, ?)""",
        (bookmark_uuid, datetime.now(timezone.utc).isoformat(), action, context, triggered_by),
    )

# ---------------------------------------------------------------------------
# Blacklist
# ---------------------------------------------------------------------------

def is_blacklisted(domain: str, db_path: str | None = None) -> bool:
    """Check if a domain is on the blacklist."""
    domain = domain.lower().strip()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM blacklist WHERE domain = ?", (domain,)
        ).fetchone()
        return row is not None


def check_blacklist(domain: str, db_path: str | None = None) -> dict[str, Any]:
    """Check blacklist and return details."""
    domain = domain.lower().strip()
    # Also extract domain from full URL if given
    if "/" in domain or ":" in domain:
        parsed_domain, _ = extract_domain_parts(domain)
        domain = parsed_domain
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM blacklist WHERE domain = ?", (domain,)
        ).fetchone()
        if row:
            return {"blacklisted": True, "domain": domain, "reason": row["reason"]}
        return {"blacklisted": False, "domain": domain, "reason": None}


def add_to_blacklist(domain: str, reason: str = "", added_by: str = "user", db_path: str | None = None) -> bool:
    """Add a domain to the blacklist. Returns True if added."""
    domain = domain.lower().strip()
    with get_connection(db_path) as conn:
        try:
            conn.execute(
                "INSERT INTO blacklist (domain, reason, date_added, added_by) VALUES (?, ?, ?, ?)",
                (domain, reason, datetime.now(timezone.utc).isoformat(), added_by),
            )
            return True
        except sqlite3.IntegrityError:
            return False  # Already exists


def remove_from_blacklist(domain: str, db_path: str | None = None) -> bool:
    """Remove a domain from the blacklist. Returns True if removed."""
    domain = domain.lower().strip()
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM blacklist WHERE domain = ?", (domain,))
        return cursor.rowcount > 0


def list_blacklist(db_path: str | None = None) -> list[dict[str, Any]]:
    """List all blacklisted domains."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM blacklist ORDER BY domain").fetchall()
        return [dict(r) for r in rows]


def seed_blacklist(domains: list[dict[str, str]] | None = None, db_path: str | None = None):
    """Seed blacklist with default domains."""
    defaults = [
        {"domain": "gmail.com", "reason": "Email service - not a resource"},
        {"domain": "console.google.com", "reason": "Google admin console"},
        {"domain": "accounts.google.com", "reason": "Login page"},
        {"domain": "login.microsoftonline.com", "reason": "Login page"},
        {"domain": "signin.aws.amazon.com", "reason": "Login page"},
        {"domain": "localhost", "reason": "Local development"},
        {"domain": "127.0.0.1", "reason": "Loopback address"},
    ]
    entries = domains or defaults
    for entry in entries:
        add_to_blacklist(entry["domain"], entry.get("reason", ""), "system", db_path)

# ---------------------------------------------------------------------------
# CSV Import/Export
# ---------------------------------------------------------------------------

def export_csv(db_path: str | None = None, include_archived: bool = False) -> str:
    """Export bookmarks as CSV string."""
    import csv
    import io

    status_filter = "" if include_archived else "WHERE status = 'active'"
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT uuid, domain, subdomain, full_url, title, description, category, "
            f"keywords, usage_context, detailed_notes, date_added, last_accessed, "
            f"access_count, added_by, importance_score, status FROM bookmarks {status_filter} "
            f"ORDER BY domain"
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "uuid", "domain", "subdomain", "full_url", "title", "description",
        "category", "keywords", "usage_context", "detailed_notes", "date_added",
        "last_accessed", "access_count", "added_by", "importance_score", "status",
    ])
    for row in rows:
        writer.writerow(list(row))
    return output.getvalue()


def import_csv(
    csv_content: str,
    triggered_by: str = "csv_import",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Import bookmarks from CSV string.

    Returns summary: {imported: int, skipped: int, errors: list[str]}
    """
    import csv
    import io

    reader = csv.DictReader(io.StringIO(csv_content))
    imported = 0
    skipped = 0
    errors: list[str] = []

    for i, row in enumerate(reader, start=2):  # Line 2+ (header is 1)
        url = row.get("full_url", "").strip()
        if not url:
            errors.append(f"Row {i}: missing URL")
            continue

        try:
            keywords_raw = row.get("keywords", "[]")
            try:
                kw = json.loads(keywords_raw)
            except json.JSONDecodeError:
                kw = [k.strip() for k in keywords_raw.split(",") if k.strip()]

            result = add_bookmark(
                url=url,
                title=row.get("title", ""),
                description=row.get("description", ""),
                category=row.get("category", "Custom"),
                keywords=kw,
                usage_context=row.get("usage_context", ""),
                detailed_notes=row.get("detailed_notes", ""),
                added_by=triggered_by,
                importance_score=int(row.get("importance_score", 5)),
                db_path=db_path,
            )
            if result.get("was_duplicate"):
                skipped += 1
            else:
                imported += 1
        except Exception as exc:
            errors.append(f"Row {i}: {exc}")

    return {"imported": imported, "skipped": skipped, "errors": errors}

# ---------------------------------------------------------------------------
# 404 Scanning
# ---------------------------------------------------------------------------

def get_bookmarks_for_scan(limit: int = 50, db_path: str | None = None) -> list[dict[str, Any]]:
    """Get active bookmarks for link checking, oldest-checked first."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT uuid, full_url, title FROM bookmarks WHERE status = 'active' "
            "ORDER BY last_accessed ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def get_stats(db_path: str | None = None) -> dict[str, Any]:
    """Get database statistics."""
    with get_connection(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0]
        active = conn.execute("SELECT COUNT(*) FROM bookmarks WHERE status='active'").fetchone()[0]
        archived = conn.execute("SELECT COUNT(*) FROM bookmarks WHERE status='archived'").fetchone()[0]
        blacklisted = conn.execute("SELECT COUNT(*) FROM blacklist").fetchone()[0]
        categories = conn.execute(
            "SELECT category, COUNT(*) as cnt FROM bookmarks WHERE status='active' GROUP BY category ORDER BY cnt DESC"
        ).fetchall()
        return {
            "total": total,
            "active": active,
            "archived": archived,
            "blacklisted_domains": blacklisted,
            "categories": {r["category"]: r["cnt"] for r in categories},
        }

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a Row to dict, parsing JSON fields."""
    d = dict(row)
    # Parse keywords JSON
    if d.get("keywords"):
        try:
            d["keywords"] = json.loads(d["keywords"])
        except (json.JSONDecodeError, TypeError):
            d["keywords"] = []
    else:
        d["keywords"] = []
    # Parse metadata JSON
    if d.get("metadata"):
        try:
            d["metadata"] = json.loads(d["metadata"])
        except (json.JSONDecodeError, TypeError):
            d["metadata"] = {}
    else:
        d["metadata"] = {}
    # Remove internal rowid from output
    d.pop("rowid", None)
    d.pop("rank", None)
    return d
