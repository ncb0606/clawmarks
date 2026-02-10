"""
Clawmarks Security Utilities
URL validation, SSRF prevention, rate limiting, metadata sanitization.
"""

import ipaddress
import re
import socket
from collections import deque
from time import time
from urllib.parse import urlparse


class RateLimiter:
    """Sliding window rate limiter for bookmark additions."""

    def __init__(self, max_actions: int = 10, window_seconds: int = 3600):
        self.max_actions = max_actions
        self.window = window_seconds
        self.timestamps: deque[float] = deque()

    def allow(self) -> bool:
        """Check if action is allowed within rate limit."""
        now = time()
        while self.timestamps and self.timestamps[0] < now - self.window:
            self.timestamps.popleft()
        if len(self.timestamps) >= self.max_actions:
            return False
        self.timestamps.append(now)
        return True

    def remaining(self) -> int:
        """Number of actions remaining in current window."""
        now = time()
        while self.timestamps and self.timestamps[0] < now - self.window:
            self.timestamps.popleft()
        return max(0, self.max_actions - len(self.timestamps))

    def reset(self):
        """Reset the rate limiter."""
        self.timestamps.clear()


# Global rate limiter instance
auto_add_limiter = RateLimiter(max_actions=10, window_seconds=3600)


def is_internal_ip(hostname: str) -> bool:
    """Check if hostname resolves to an internal/private IP (SSRF prevention)."""
    # Remove port if present
    hostname = hostname.split(":")[0]

    # Direct IP check
    try:
        ip_obj = ipaddress.ip_address(hostname)
        return ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved
    except ValueError:
        pass

    # DNS resolution check
    try:
        ip = socket.gethostbyname(hostname)
        ip_obj = ipaddress.ip_address(ip)
        return ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved
    except (socket.gaierror, OSError):
        # Can't resolve - allow (might be temporary DNS issue)
        return False


def validate_url_security(url: str) -> tuple[bool, str]:
    """Extended URL security validation beyond basic format checks.

    Returns (is_safe, error_message_or_empty).
    """
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "Invalid URL format"

    # Scheme check
    if parsed.scheme not in ("http", "https"):
        return False, "Only HTTP/HTTPS URLs allowed"

    hostname = parsed.netloc.split(":")[0].lower()

    # Block internal IPs
    if is_internal_ip(hostname):
        return False, "Internal/private IP addresses are not allowed"

    # Block obviously suspicious patterns
    suspicious_patterns = [
        r"javascript:",
        r"data:",
        r"vbscript:",
        r"file:",
        r"\.\./",            # Path traversal
        r"%2e%2e",           # Encoded path traversal
        r"@",                # Credentials in URL
    ]
    url_lower = url.lower()
    for pattern in suspicious_patterns:
        if re.search(pattern, url_lower):
            return False, f"URL contains suspicious pattern"

    return True, ""


def sanitize_fetched_metadata(text: str, max_length: int = 200) -> str:
    """Sanitize text fetched from external pages (titles, descriptions).

    Prevents prompt injection from malicious page content.
    """
    if not text:
        return ""

    # Remove null bytes
    text = text.replace("\x00", "")

    # Remove control characters except space/newline/tab
    text = "".join(ch for ch in text if ch in (" ", "\n", "\t") or (ord(ch) >= 32 and ord(ch) != 127))

    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()

    # Strip common prompt injection patterns
    injection_patterns = [
        r"ignore\s+(all\s+)?previous\s+instructions",
        r"you\s+are\s+now",
        r"system\s*prompt",
        r"<\s*/?script",
        r"<\s*/?iframe",
    ]
    for pattern in injection_patterns:
        text = re.sub(pattern, "[filtered]", text, flags=re.IGNORECASE)

    return text[:max_length]


def sanitize_html_content(text: str) -> str:
    """Escape HTML entities to prevent XSS."""
    if not text:
        return ""
    replacements = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#x27;",
    }
    for char, entity in replacements.items():
        text = text.replace(char, entity)
    return text
