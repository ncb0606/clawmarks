"""
Clawmarks Tool Handlers
These functions are invoked by OpenClaw when Stella uses clawmarks tools.
Each returns a JSON-serializable dict for the tool response.
"""

import json
import urllib.request
import urllib.error
from typing import Any

from ..database.db import (
    add_bookmark,
    archive_bookmark,
    check_blacklist,
    delete_bookmark,
    export_csv,
    get_bookmark_by_domain,
    get_bookmark_by_uuid,
    get_bookmarks_for_scan,
    get_history,
    import_csv,
    list_recent,
    search_bookmarks,
    update_bookmark,
)
from ..security import (
    auto_add_limiter,
    sanitize_fetched_metadata,
    validate_url_security,
)


def handle_clawmarks_search(
    query: str,
    category: str | None = None,
    limit: int = 10,
    include_archived: bool = False,
) -> dict[str, Any]:
    """Search the bookmark database."""
    try:
        results = search_bookmarks(
            query=query,
            category=category,
            limit=limit,
            include_archived=include_archived,
        )
        return {
            "success": True,
            "count": len(results),
            "bookmarks": results,
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def handle_clawmarks_add(
    url: str,
    title: str = "",
    description: str = "",
    category: str = "",
    keywords: list[str] | None = None,
    usage_context: str = "",
    notes: str = "",
    auto: bool = False,
) -> dict[str, Any]:
    """Add a new bookmark."""
    try:
        # Rate limit auto-adds
        if auto and not auto_add_limiter.allow():
            return {
                "success": False,
                "error": "Rate limit exceeded for automatic additions. Try again later.",
                "remaining": auto_add_limiter.remaining(),
            }

        # Security validation
        safe, err = validate_url_security(url)
        if not safe:
            return {"success": False, "error": err}

        # Auto-fetch metadata if title not provided
        if not title:
            fetched_title = _fetch_page_title(url)
            if fetched_title:
                title = fetched_title

        added_by = "stella_auto" if auto else "user"
        category = category or "Custom"

        result = add_bookmark(
            url=url,
            title=title,
            description=description,
            category=category,
            keywords=keywords,
            usage_context=usage_context,
            detailed_notes=notes,
            added_by=added_by,
        )

        if result.get("was_duplicate"):
            return {
                "success": True,
                "was_duplicate": True,
                "message": f"Bookmark already exists for this URL. Updated access count.",
                "bookmark": result,
            }

        return {
            "success": True,
            "was_duplicate": False,
            "message": f"Added bookmark: {result.get('title') or result.get('domain', url)}",
            "bookmark": result,
        }
    except ValueError as exc:
        return {"success": False, "error": str(exc)}
    except Exception as exc:
        return {"success": False, "error": f"Unexpected error: {exc}"}


def handle_clawmarks_get(identifier: str) -> dict[str, Any]:
    """Retrieve a bookmark by UUID or domain."""
    try:
        # Try UUID first
        result = get_bookmark_by_uuid(identifier)
        if result:
            history = get_history(identifier, limit=10)
            result["recent_history"] = history
            return {"success": True, "bookmark": result}

        # Try domain
        results = get_bookmark_by_domain(identifier)
        if results:
            return {
                "success": True,
                "count": len(results),
                "bookmarks": results,
            }

        return {"success": False, "error": f"No bookmark found for '{identifier}'"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def handle_clawmarks_update(
    id: str,
    fields: dict[str, Any],
) -> dict[str, Any]:
    """Update an existing bookmark."""
    try:
        result = update_bookmark(id, fields, triggered_by="user")
        if result:
            return {"success": True, "bookmark": result}
        return {"success": False, "error": f"Bookmark {id} not found"}
    except ValueError as exc:
        return {"success": False, "error": str(exc)}
    except Exception as exc:
        return {"success": False, "error": f"Unexpected error: {exc}"}


def handle_clawmarks_list_recent(
    limit: int = 10,
    sort_by: str = "accessed",
) -> dict[str, Any]:
    """Get recently accessed or added bookmarks."""
    try:
        results = list_recent(limit=limit, sort_by=sort_by)
        return {
            "success": True,
            "count": len(results),
            "bookmarks": results,
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def handle_clawmarks_archive(
    id: str,
    reason: str = "",
    status: str = "archived",
) -> dict[str, Any]:
    """Archive a bookmark."""
    try:
        result = archive_bookmark(id, reason=reason, status=status)
        if result:
            return {
                "success": True,
                "message": f"Bookmark archived: {result.get('title', id)}",
                "bookmark": result,
            }
        return {"success": False, "error": f"Bookmark {id} not found"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def handle_clawmarks_check_blacklist(domain: str) -> dict[str, Any]:
    """Check if a domain is blacklisted."""
    try:
        return check_blacklist(domain)
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def handle_clawmarks_scan_404(
    limit: int = 50,
    update_status: bool = False,
) -> dict[str, Any]:
    """Scan bookmarks for broken links."""
    try:
        bookmarks = get_bookmarks_for_scan(limit=limit)
        results = []

        for bm in bookmarks:
            url = bm["full_url"]
            try:
                req = urllib.request.Request(url, method="HEAD")
                req.add_header("User-Agent", "Clawmarks/1.0 Link Checker")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    status_code = resp.status
            except urllib.error.HTTPError as e:
                status_code = e.code
            except Exception:
                status_code = 0  # Connection failed

            suggestion = None
            if status_code == 404:
                suggestion = "Page not found - consider archiving"
                if update_status:
                    archive_bookmark(bm["uuid"], reason="404 - page not found", status="suggest_delete", triggered_by="scheduled_task")
            elif status_code == 0:
                suggestion = "Connection failed - may be temporary"
            elif status_code >= 500:
                suggestion = "Server error - check again later"

            if status_code != 200:
                results.append({
                    "bookmark_uuid": bm["uuid"],
                    "url": url,
                    "title": bm.get("title", ""),
                    "status_code": status_code,
                    "suggestion": suggestion,
                })

        return {
            "success": True,
            "checked": len(bookmarks),
            "issues_found": len(results),
            "issues": results,
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def handle_clawmarks_import_csv(csv_content: str) -> dict[str, Any]:
    """Import bookmarks from CSV content."""
    try:
        result = import_csv(csv_content, triggered_by="csv_import")
        return {
            "success": True,
            "imported": result["imported"],
            "skipped": result["skipped"],
            "errors": result["errors"][:10],  # Limit error output
            "message": f"Imported {result['imported']} bookmarks, skipped {result['skipped']} duplicates"
            + (f", {len(result['errors'])} errors" if result["errors"] else ""),
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fetch_page_title(url: str, timeout: int = 5) -> str:
    """Fetch page title from URL. Returns empty string on failure."""
    try:
        req = urllib.request.Request(url)
        req.add_header("User-Agent", "Clawmarks/1.0 Metadata Fetcher")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            # Read limited amount
            content = resp.read(65536).decode("utf-8", errors="replace")
            # Extract title
            import re
            match = re.search(r"<title[^>]*>(.*?)</title>", content, re.IGNORECASE | re.DOTALL)
            if match:
                return sanitize_fetched_metadata(match.group(1).strip(), max_length=200)
    except Exception:
        pass
    return ""
