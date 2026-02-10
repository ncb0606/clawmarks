"""
Clawmarks Web UI
Flask application for browsing, managing, and importing/exporting bookmarks.
"""

import io
import os
import secrets

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from functools import wraps

from ..database.db import (
    add_bookmark,
    archive_bookmark,
    check_blacklist,
    delete_bookmark,
    export_csv,
    get_bookmark_by_uuid,
    get_history,
    get_stats,
    import_csv,
    list_all_bookmarks,
    list_blacklist,
    restore_bookmark,
    search_bookmarks,
    update_bookmark,
    add_to_blacklist,
    remove_from_blacklist,
    ALLOWED_CATEGORIES,
)

app = Flask(
    __name__,
    template_folder=os.path.join(os.path.dirname(__file__), "templates"),
    static_folder=os.path.join(os.path.dirname(__file__), "static"),
)
app.secret_key = os.environ.get("CLAWMARKS_SECRET_KEY", secrets.token_hex(32))

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

WEB_HOST = os.environ.get("CLAWMARKS_WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.environ.get("CLAWMARKS_WEB_PORT", "8765"))
AUTH_REQUIRED = os.environ.get("CLAWMARKS_AUTH_REQUIRED", "true").lower() == "true"
WEB_USER = os.environ.get("CLAWMARKS_USER", "")
WEB_PASS = os.environ.get("CLAWMARKS_PASSWORD", "")

# CSP Headers
@app.after_request
def add_security_headers(response):
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def check_auth(username: str, password: str) -> bool:
    """Verify credentials using constant-time comparison."""
    if not WEB_USER or not WEB_PASS:
        return False
    return (
        secrets.compare_digest(username, WEB_USER)
        and secrets.compare_digest(password, WEB_PASS)
    )


def auth_required(f):
    """Decorator for routes requiring authentication."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not AUTH_REQUIRED:
            return f(*args, **kwargs)
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return Response(
                "Authentication required",
                401,
                {"WWW-Authenticate": 'Basic realm="Clawmarks"'},
            )
        return f(*args, **kwargs)
    return decorated

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
@auth_required
def index():
    """Main bookmark listing page."""
    page = request.args.get("page", 1, type=int)
    per_page = 50
    status = request.args.get("status", "active")
    category = request.args.get("category", "")
    sort_by = request.args.get("sort_by", "date_added")
    sort_order = request.args.get("sort_order", "DESC")
    search_query = request.args.get("q", "")

    if search_query:
        bookmarks = search_bookmarks(
            query=search_query,
            category=category or None,
            limit=per_page,
            include_archived=(status != "active"),
        )
        total = len(bookmarks)
    else:
        bookmarks, total = list_all_bookmarks(
            status=status or None,
            category=category or None,
            sort_by=sort_by,
            sort_order=sort_order,
            limit=per_page,
            offset=(page - 1) * per_page,
        )

    total_pages = max(1, (total + per_page - 1) // per_page)
    stats = get_stats()

    return render_template(
        "index.html",
        bookmarks=bookmarks,
        total=total,
        page=page,
        total_pages=total_pages,
        per_page=per_page,
        status=status,
        category=category,
        sort_by=sort_by,
        sort_order=sort_order,
        search_query=search_query,
        categories=ALLOWED_CATEGORIES,
        stats=stats,
    )


@app.route("/bookmark/<uuid>")
@auth_required
def view_bookmark(uuid: str):
    """View a single bookmark with history."""
    bookmark = get_bookmark_by_uuid(uuid)
    if not bookmark:
        flash("Bookmark not found", "error")
        return redirect(url_for("index"))
    history = get_history(uuid, limit=50)
    return render_template(
        "view.html",
        bookmark=bookmark,
        history=history,
        categories=ALLOWED_CATEGORIES,
    )


@app.route("/bookmark/add", methods=["GET", "POST"])
@auth_required
def add_bookmark_route():
    """Add a new bookmark."""
    if request.method == "POST":
        url = request.form.get("url", "").strip()
        if not url:
            flash("URL is required", "error")
            return render_template("add.html", categories=ALLOWED_CATEGORIES)
        try:
            keywords_raw = request.form.get("keywords", "")
            keywords = [k.strip() for k in keywords_raw.split(",") if k.strip()]
            result = add_bookmark(
                url=url,
                title=request.form.get("title", ""),
                description=request.form.get("description", ""),
                category=request.form.get("category", "Custom"),
                keywords=keywords,
                usage_context=request.form.get("usage_context", ""),
                detailed_notes=request.form.get("detailed_notes", ""),
                added_by="user",
                importance_score=int(request.form.get("importance_score", 5)),
            )
            if result.get("was_duplicate"):
                flash(f"Bookmark already exists — updated access count", "warning")
            else:
                flash(f"Bookmark added: {result.get('title') or url}", "success")
            return redirect(url_for("index"))
        except Exception as exc:
            flash(str(exc), "error")
    return render_template("add.html", categories=ALLOWED_CATEGORIES)


@app.route("/bookmark/<uuid>/edit", methods=["GET", "POST"])
@auth_required
def edit_bookmark(uuid: str):
    """Edit an existing bookmark."""
    bookmark = get_bookmark_by_uuid(uuid)
    if not bookmark:
        flash("Bookmark not found", "error")
        return redirect(url_for("index"))

    if request.method == "POST":
        try:
            keywords_raw = request.form.get("keywords", "")
            keywords = [k.strip() for k in keywords_raw.split(",") if k.strip()]
            fields = {
                "title": request.form.get("title", ""),
                "description": request.form.get("description", ""),
                "category": request.form.get("category", "Custom"),
                "keywords": keywords,
                "usage_context": request.form.get("usage_context", ""),
                "detailed_notes": request.form.get("detailed_notes", ""),
                "importance_score": int(request.form.get("importance_score", 5)),
            }
            update_bookmark(uuid, fields, triggered_by="web_ui")
            flash("Bookmark updated", "success")
            return redirect(url_for("view_bookmark", uuid=uuid))
        except Exception as exc:
            flash(str(exc), "error")

    return render_template(
        "edit.html",
        bookmark=bookmark,
        categories=ALLOWED_CATEGORIES,
    )


@app.route("/bookmark/<uuid>/archive", methods=["POST"])
@auth_required
def archive_bookmark_route(uuid: str):
    """Archive a bookmark."""
    reason = request.form.get("reason", "Archived via web UI")
    archive_bookmark(uuid, reason=reason, triggered_by="web_ui")
    flash("Bookmark archived", "success")
    return redirect(url_for("index"))


@app.route("/bookmark/<uuid>/restore", methods=["POST"])
@auth_required
def restore_bookmark_route(uuid: str):
    """Restore an archived bookmark."""
    restore_bookmark(uuid, triggered_by="web_ui")
    flash("Bookmark restored", "success")
    return redirect(url_for("index"))


@app.route("/bookmark/<uuid>/delete", methods=["POST"])
@auth_required
def delete_bookmark_route(uuid: str):
    """Permanently delete a bookmark."""
    deleted = delete_bookmark(uuid, triggered_by="web_ui")
    if deleted:
        flash("Bookmark permanently deleted", "success")
    else:
        flash("Bookmark not found", "error")
    return redirect(url_for("index"))


@app.route("/export/csv")
@auth_required
def export_csv_route():
    """Download bookmarks as CSV."""
    include_archived = request.args.get("include_archived", "false") == "true"
    csv_data = export_csv(include_archived=include_archived)
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=clawmarks_export.csv"},
    )


@app.route("/import/csv", methods=["GET", "POST"])
@auth_required
def import_csv_route():
    """Import bookmarks from CSV."""
    if request.method == "POST":
        file = request.files.get("csv_file")
        if not file or not file.filename:
            flash("No file selected", "error")
            return render_template("import.html")
        if not file.filename.endswith(".csv"):
            flash("File must be a .csv", "error")
            return render_template("import.html")
        try:
            content = file.read().decode("utf-8", errors="replace")
            result = import_csv(content, triggered_by="csv_import")
            flash(
                f"Imported {result['imported']} bookmarks, "
                f"skipped {result['skipped']} duplicates"
                + (f", {len(result['errors'])} errors" if result["errors"] else ""),
                "success" if not result["errors"] else "warning",
            )
            if result["errors"]:
                for err in result["errors"][:5]:
                    flash(err, "error")
        except Exception as exc:
            flash(f"Import failed: {exc}", "error")
        return redirect(url_for("index"))
    return render_template("import.html")


@app.route("/blacklist")
@auth_required
def blacklist_page():
    """View and manage blacklist."""
    domains = list_blacklist()
    return render_template("blacklist.html", domains=domains)


@app.route("/blacklist/add", methods=["POST"])
@auth_required
def add_blacklist_route():
    """Add a domain to blacklist."""
    domain = request.form.get("domain", "").strip().lower()
    reason = request.form.get("reason", "")
    if domain:
        added = add_to_blacklist(domain, reason, "user")
        if added:
            flash(f"Added {domain} to blacklist", "success")
        else:
            flash(f"{domain} is already blacklisted", "warning")
    return redirect(url_for("blacklist_page"))


@app.route("/blacklist/<int:id>/remove", methods=["POST"])
@auth_required
def remove_blacklist_route(id: int):
    """Remove a domain from blacklist."""
    domain = request.form.get("domain", "").strip()
    if domain:
        remove_from_blacklist(domain)
        flash(f"Removed {domain} from blacklist", "success")
    return redirect(url_for("blacklist_page"))


@app.route("/history")
@auth_required
def history_page():
    """View access history."""
    limit = request.args.get("limit", 100, type=int)
    entries = get_history(limit=limit)
    return render_template("history.html", entries=entries)


@app.route("/health")
def health_check():
    """Health check endpoint (no auth required)."""
    try:
        stats = get_stats()
        return jsonify({"status": "healthy", "bookmarks": stats["active"]})
    except Exception as exc:
        return jsonify({"status": "unhealthy", "error": str(exc)}), 500


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

def run_web_ui():
    """Start the web UI server."""
    if AUTH_REQUIRED and (not WEB_USER or not WEB_PASS):
        print("ERROR: CLAWMARKS_USER and CLAWMARKS_PASSWORD must be set when auth is enabled.")
        print("Set them as environment variables or disable auth with CLAWMARKS_AUTH_REQUIRED=false")
        return

    print(f"🔖 Clawmarks Web UI starting on http://{WEB_HOST}:{WEB_PORT}")
    app.run(host=WEB_HOST, port=WEB_PORT, debug=False)


if __name__ == "__main__":
    run_web_ui()
