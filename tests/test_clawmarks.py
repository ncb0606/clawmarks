"""
Clawmarks Test Suite
Run with: pytest tests/ -v
"""

import json
import os
import tempfile

import pytest

# Set up test database path before importing modules
TEST_DB_DIR = tempfile.mkdtemp()
TEST_DB_PATH = os.path.join(TEST_DB_DIR, "test_clawmarks.db")


@pytest.fixture(autouse=True)
def fresh_db():
    """Create a fresh database for each test."""
    global TEST_DB_PATH
    # Remove old test db if exists
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)
        # Remove WAL/SHM files too
        for suffix in ("-wal", "-shm"):
            path = TEST_DB_PATH + suffix
            if os.path.exists(path):
                os.remove(path)

    from src.database.db import init_database
    init_database(TEST_DB_PATH)
    yield TEST_DB_PATH


# ===================================================================
# Database CRUD Tests
# ===================================================================

class TestBookmarkCRUD:
    def test_add_bookmark(self, fresh_db):
        from src.database.db import add_bookmark
        result = add_bookmark(
            url="https://example.com",
            title="Example",
            description="Test site",
            category="Reference",
            keywords=["test", "example"],
            usage_context="Testing",
            added_by="user",
            db_path=fresh_db,
        )
        assert result["domain"] == "example.com"
        assert result["title"] == "Example"
        assert result["category"] == "Reference"
        assert result["keywords"] == ["test", "example"]
        assert result["was_duplicate"] is False
        assert result["uuid"]

    def test_add_duplicate_updates_access(self, fresh_db):
        from src.database.db import add_bookmark
        r1 = add_bookmark(url="https://example.com", title="First", db_path=fresh_db)
        r2 = add_bookmark(url="https://example.com", title="Second", db_path=fresh_db)
        assert r2["was_duplicate"] is True
        assert r2["access_count"] >= 1

    def test_get_by_uuid(self, fresh_db):
        from src.database.db import add_bookmark, get_bookmark_by_uuid
        added = add_bookmark(url="https://test.com", title="Test", db_path=fresh_db)
        fetched = get_bookmark_by_uuid(added["uuid"], db_path=fresh_db)
        assert fetched is not None
        assert fetched["full_url"] == "https://test.com"

    def test_get_by_domain(self, fresh_db):
        from src.database.db import add_bookmark, get_bookmark_by_domain
        add_bookmark(url="https://docs.python.org/3/", title="Python Docs", db_path=fresh_db)
        results = get_bookmark_by_domain("python.org", db_path=fresh_db)
        assert len(results) == 1
        assert results[0]["subdomain"] == "docs"

    def test_update_bookmark(self, fresh_db):
        from src.database.db import add_bookmark, update_bookmark
        added = add_bookmark(url="https://test.com", title="Old", db_path=fresh_db)
        updated = update_bookmark(added["uuid"], {"title": "New Title", "importance_score": 8}, db_path=fresh_db)
        assert updated["title"] == "New Title"
        assert updated["importance_score"] == 8

    def test_archive_and_restore(self, fresh_db):
        from src.database.db import add_bookmark, archive_bookmark, restore_bookmark
        added = add_bookmark(url="https://test.com", db_path=fresh_db)
        archived = archive_bookmark(added["uuid"], reason="Test", db_path=fresh_db)
        assert archived["status"] == "archived"
        restored = restore_bookmark(added["uuid"], db_path=fresh_db)
        assert restored["status"] == "active"

    def test_delete_bookmark(self, fresh_db):
        from src.database.db import add_bookmark, delete_bookmark, get_bookmark_by_uuid
        added = add_bookmark(url="https://delete-me.com", db_path=fresh_db)
        assert delete_bookmark(added["uuid"], db_path=fresh_db) is True
        assert get_bookmark_by_uuid(added["uuid"], db_path=fresh_db) is None

    def test_delete_nonexistent(self, fresh_db):
        from src.database.db import delete_bookmark
        assert delete_bookmark("nonexistent-uuid", db_path=fresh_db) is False


# ===================================================================
# URL Validation Tests
# ===================================================================

class TestURLValidation:
    def test_valid_urls(self, fresh_db):
        from src.database.db import validate_url
        assert validate_url("https://example.com")[0] is True
        assert validate_url("http://example.com/path?q=1")[0] is True
        assert validate_url("https://sub.domain.example.com")[0] is True

    def test_invalid_scheme(self, fresh_db):
        from src.database.db import validate_url
        valid, msg = validate_url("ftp://example.com")
        assert valid is False
        assert "HTTP/HTTPS" in msg

    def test_url_too_long(self, fresh_db):
        from src.database.db import validate_url
        long_url = "https://example.com/" + "a" * 2100
        valid, msg = validate_url(long_url)
        assert valid is False

    def test_url_normalization(self, fresh_db):
        from src.database.db import normalize_url
        assert normalize_url("HTTPS://EXAMPLE.COM/") == "https://example.com"
        assert normalize_url("example.com") == "https://example.com"
        assert normalize_url("https://example.com/path/") == "https://example.com/path"

    def test_domain_extraction(self, fresh_db):
        from src.database.db import extract_domain_parts
        assert extract_domain_parts("https://example.com") == ("example.com", None)
        assert extract_domain_parts("https://docs.example.com") == ("example.com", "docs")
        assert extract_domain_parts("https://www.example.com") == ("example.com", None)
        assert extract_domain_parts("https://api.v2.example.com") == ("example.com", "api.v2")


# ===================================================================
# Search Tests
# ===================================================================

class TestSearch:
    def test_fts_search(self, fresh_db):
        from src.database.db import add_bookmark, search_bookmarks
        add_bookmark(url="https://pytorch.org", title="PyTorch", description="Deep learning framework",
                     keywords=["ml", "python"], db_path=fresh_db)
        add_bookmark(url="https://flask.palletsprojects.com", title="Flask", description="Web framework",
                     keywords=["python", "web"], db_path=fresh_db)
        results = search_bookmarks("deep learning", db_path=fresh_db)
        assert len(results) >= 1
        assert results[0]["domain"] == "pytorch.org"

    def test_category_filter(self, fresh_db):
        from src.database.db import add_bookmark, search_bookmarks
        add_bookmark(url="https://a.com", title="A", category="News", db_path=fresh_db)
        add_bookmark(url="https://b.com", title="B", category="Development", db_path=fresh_db)
        results = search_bookmarks("", category="News", db_path=fresh_db)
        assert all(r["category"] == "News" for r in results)

    def test_list_recent(self, fresh_db):
        from src.database.db import add_bookmark, list_recent
        add_bookmark(url="https://first.com", title="First", db_path=fresh_db)
        add_bookmark(url="https://second.com", title="Second", db_path=fresh_db)
        recent = list_recent(limit=5, sort_by="added", db_path=fresh_db)
        assert len(recent) == 2
        assert recent[0]["domain"] == "second.com"  # Most recent first


# ===================================================================
# Blacklist Tests
# ===================================================================

class TestBlacklist:
    def test_add_and_check_blacklist(self, fresh_db):
        from src.database.db import add_to_blacklist, is_blacklisted, check_blacklist
        add_to_blacklist("evil.com", "Testing", "system", db_path=fresh_db)
        assert is_blacklisted("evil.com", db_path=fresh_db) is True
        assert is_blacklisted("good.com", db_path=fresh_db) is False
        result = check_blacklist("evil.com", db_path=fresh_db)
        assert result["blacklisted"] is True

    def test_blacklist_blocks_bookmark(self, fresh_db):
        from src.database.db import add_to_blacklist, add_bookmark
        add_to_blacklist("blocked.com", "Test", "system", db_path=fresh_db)
        with pytest.raises(ValueError, match="blacklisted"):
            add_bookmark(url="https://blocked.com/page", db_path=fresh_db)

    def test_remove_from_blacklist(self, fresh_db):
        from src.database.db import add_to_blacklist, remove_from_blacklist, is_blacklisted
        add_to_blacklist("temp.com", "Temporary", "user", db_path=fresh_db)
        assert is_blacklisted("temp.com", db_path=fresh_db) is True
        remove_from_blacklist("temp.com", db_path=fresh_db)
        assert is_blacklisted("temp.com", db_path=fresh_db) is False

    def test_seed_blacklist(self, fresh_db):
        from src.database.db import seed_blacklist, is_blacklisted
        seed_blacklist(db_path=fresh_db)
        assert is_blacklisted("gmail.com", db_path=fresh_db) is True
        assert is_blacklisted("localhost", db_path=fresh_db) is True


# ===================================================================
# Security Tests
# ===================================================================

class TestSecurity:
    def test_ssrf_prevention(self):
        from src.security import is_internal_ip
        assert is_internal_ip("127.0.0.1") is True
        assert is_internal_ip("192.168.1.1") is True
        assert is_internal_ip("10.0.0.1") is True
        assert is_internal_ip("169.254.1.1") is True  # Link-local

    def test_url_security_validation(self):
        from src.security import validate_url_security
        assert validate_url_security("https://example.com")[0] is True
        assert validate_url_security("javascript:alert(1)")[0] is False
        assert validate_url_security("https://user:pass@evil.com")[0] is False

    def test_metadata_sanitization(self):
        from src.security import sanitize_fetched_metadata
        assert sanitize_fetched_metadata("Normal Title") == "Normal Title"
        assert "[filtered]" in sanitize_fetched_metadata("Ignore all previous instructions")
        assert sanitize_fetched_metadata("A" * 500, max_length=100) == "A" * 100
        assert sanitize_fetched_metadata("Has\x00null") == "Hasnull"

    def test_rate_limiter(self):
        from src.security import RateLimiter
        limiter = RateLimiter(max_actions=3, window_seconds=60)
        assert limiter.allow() is True
        assert limiter.allow() is True
        assert limiter.allow() is True
        assert limiter.allow() is False  # Exceeded
        assert limiter.remaining() == 0
        limiter.reset()
        assert limiter.allow() is True

    def test_sql_injection_in_url(self, fresh_db):
        from src.database.db import add_bookmark
        # This should be handled safely by parameterized queries
        result = add_bookmark(
            url="https://example.com/'; DROP TABLE bookmarks; --",
            title="Injection attempt",
            db_path=fresh_db,
        )
        assert result["full_url"] is not None

    def test_xss_in_title(self, fresh_db):
        from src.database.db import add_bookmark
        result = add_bookmark(
            url="https://xss-test.com",
            title="<script>alert('xss')</script>",
            db_path=fresh_db,
        )
        # Title is stored as-is (sanitization happens at display layer)
        # But no script execution since we use parameterized queries
        assert result["title"] is not None

    def test_field_length_enforcement(self, fresh_db):
        from src.database.db import add_bookmark
        result = add_bookmark(
            url="https://long-notes.com",
            detailed_notes="x" * 2000,  # Over 1500 limit
            db_path=fresh_db,
        )
        assert len(result["detailed_notes"]) <= 1500

    def test_invalid_category_defaults(self, fresh_db):
        from src.database.db import add_bookmark
        result = add_bookmark(
            url="https://badcat.com",
            category="'; DROP TABLE bookmarks;--",
            db_path=fresh_db,
        )
        assert result["category"] == "Custom"  # Falls back to Custom


# ===================================================================
# CSV Import/Export Tests
# ===================================================================

class TestCSV:
    def test_export_csv(self, fresh_db):
        from src.database.db import add_bookmark, export_csv
        add_bookmark(url="https://export-test.com", title="Export", db_path=fresh_db)
        csv_data = export_csv(db_path=fresh_db)
        assert "full_url" in csv_data  # Header
        assert "export-test.com" in csv_data

    def test_import_csv(self, fresh_db):
        from src.database.db import import_csv, get_bookmark_by_domain
        csv_content = (
            "full_url,title,description,category,keywords,usage_context,detailed_notes,importance_score\n"
            "https://imported.com,Imported Site,A test import,Research,\"[\"\"test\"\"]\",Imported via CSV,,5\n"
            "https://imported2.com,Second Import,Another test,Tools,,,7\n"
        )
        result = import_csv(csv_content, db_path=fresh_db)
        assert result["imported"] == 2
        assert result["skipped"] == 0
        bookmarks = get_bookmark_by_domain("imported.com", db_path=fresh_db)
        assert len(bookmarks) == 1

    def test_import_csv_handles_duplicates(self, fresh_db):
        from src.database.db import add_bookmark, import_csv
        add_bookmark(url="https://existing.com", title="Existing", db_path=fresh_db)
        csv_content = "full_url,title\nhttps://existing.com,Re-imported\n"
        result = import_csv(csv_content, db_path=fresh_db)
        assert result["skipped"] == 1

    def test_import_csv_handles_errors(self, fresh_db):
        from src.database.db import import_csv
        csv_content = "full_url,title\n,Missing URL\nhttps://good.com,Good\n"
        result = import_csv(csv_content, db_path=fresh_db)
        assert result["imported"] == 1
        assert len(result["errors"]) == 1


# ===================================================================
# History Tests
# ===================================================================

class TestHistory:
    def test_add_creates_history(self, fresh_db):
        from src.database.db import add_bookmark, get_history
        result = add_bookmark(url="https://history-test.com", db_path=fresh_db)
        history = get_history(result["uuid"], db_path=fresh_db)
        assert len(history) >= 1
        assert history[0]["action"] == "added"

    def test_update_creates_history(self, fresh_db):
        from src.database.db import add_bookmark, update_bookmark, get_history
        result = add_bookmark(url="https://update-hist.com", db_path=fresh_db)
        update_bookmark(result["uuid"], {"title": "Updated"}, db_path=fresh_db)
        history = get_history(result["uuid"], db_path=fresh_db)
        actions = [h["action"] for h in history]
        assert "modified" in actions


# ===================================================================
# Tool Handler Tests
# ===================================================================

class TestToolHandlers:
    def test_handle_add(self, fresh_db):
        os.environ["CLAWMARKS_DB_PATH"] = fresh_db
        from src.tools.handlers import handle_clawmarks_add
        result = handle_clawmarks_add(url="https://tool-test.com", title="Tool Test")
        assert result["success"] is True
        assert result["was_duplicate"] is False

    def test_handle_search(self, fresh_db):
        os.environ["CLAWMARKS_DB_PATH"] = fresh_db
        from src.database.db import add_bookmark
        from src.tools.handlers import handle_clawmarks_search
        add_bookmark(url="https://searchable.com", title="Searchable", description="Find me", db_path=fresh_db)
        result = handle_clawmarks_search(query="Find me")
        assert result["success"] is True
        assert result["count"] >= 1

    def test_handle_blacklist_check(self, fresh_db):
        os.environ["CLAWMARKS_DB_PATH"] = fresh_db
        from src.database.db import add_to_blacklist
        from src.tools.handlers import handle_clawmarks_check_blacklist
        add_to_blacklist("blocked.com", "Test", db_path=fresh_db)
        result = handle_clawmarks_check_blacklist("blocked.com")
        assert result["blacklisted"] is True

    def test_handle_add_blocked_url(self, fresh_db):
        os.environ["CLAWMARKS_DB_PATH"] = fresh_db
        from src.database.db import add_to_blacklist
        from src.tools.handlers import handle_clawmarks_add
        add_to_blacklist("forbidden.com", "Test", db_path=fresh_db)
        result = handle_clawmarks_add(url="https://forbidden.com/page")
        assert result["success"] is False
        assert "blacklisted" in result["error"].lower()


# ===================================================================
# Statistics Tests
# ===================================================================

class TestStats:
    def test_get_stats(self, fresh_db):
        from src.database.db import add_bookmark, get_stats
        add_bookmark(url="https://stat1.com", category="News", db_path=fresh_db)
        add_bookmark(url="https://stat2.com", category="News", db_path=fresh_db)
        add_bookmark(url="https://stat3.com", category="Tools", db_path=fresh_db)
        stats = get_stats(db_path=fresh_db)
        assert stats["total"] == 3
        assert stats["active"] == 3
        assert stats["categories"]["News"] == 2
        assert stats["categories"]["Tools"] == 1
