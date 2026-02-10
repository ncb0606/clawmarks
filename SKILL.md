---
name: clawmarks
description: Bookmark management system for storing and retrieving useful web domains with search, categorization, and history tracking
metadata: {"openclaw": {"requires": {"bins": ["python3"], "env": ["CLAWMARKS_DB_PATH"]}, "primaryEnv": "CLAWMARKS_DB_PATH", "emoji": "🔖", "homepage": "https://github.com/ncb0606/clawmarks"}}
user-invocable: true
disable-model-invocation: false
---

# Clawmarks — Your Bookmark Database

You have access to a persistent bookmark database called Clawmarks. It stores website domains, URLs, descriptions, categories, and notes that you can reference during any task. The full database is NOT loaded into context — use the tools below to query it on demand.

## Tools

### clawmarks_search
Search the bookmark database using keywords, categories, or natural language queries.
- `query` (string, required): Search terms
- `category` (string, optional): Filter by category (Development, Research, Tools, Documentation, News, Reference, Custom)
- `limit` (integer, optional): Max results, default 10
- `include_archived` (boolean, optional): Include archived bookmarks, default false

### clawmarks_add
Add a new bookmark. Checks blacklist and duplicates automatically.
- `url` (string, required): The URL to bookmark
- `title` (string, optional): Page title (auto-fetched if omitted)
- `description` (string, optional): Brief description
- `category` (string, optional): Category (auto-categorize if omitted)
- `keywords` (array of strings, optional): Search keywords
- `usage_context` (string, optional): One sentence: why this was bookmarked
- `notes` (string, optional): Additional detail, max ~300 words
- `auto` (boolean, optional): Set true when adding without user prompting

### clawmarks_get
Retrieve a bookmark by UUID or domain name.
- `identifier` (string, required): Bookmark UUID or domain name

### clawmarks_update
Update fields on an existing bookmark.
- `id` (string, required): Bookmark UUID
- `fields` (object, required): Fields to update (title, description, category, keywords, usage_context, detailed_notes, importance_score)

### clawmarks_list_recent
Get recently accessed or recently added bookmarks.
- `limit` (integer, optional): Number of results, default 10, max 50
- `sort_by` (string, optional): "accessed" or "added", default "accessed"

### clawmarks_archive
Soft-delete a bookmark (can be restored).
- `id` (string, required): Bookmark UUID
- `reason` (string, optional): Reason for archiving
- `status` (string, optional): "archived" or "suggest_delete", default "archived"

### clawmarks_check_blacklist
Check if a domain is on the blacklist (domains that should never be bookmarked).
- `domain` (string, required): Domain to check (extracts from full URL if needed)

### clawmarks_scan_404
Check bookmarks for broken links.
- `limit` (integer, optional): Number to check, default 50
- `update_status` (boolean, optional): Auto-archive broken links, default false

### clawmarks_import_csv
Import bookmarks from CSV content. Requires at minimum a `full_url` column.
- `csv_content` (string, required): The CSV content as a string

## Behaviors

### Automatic Bookmarking
- When the user sends you a URL or you discover a useful/important URL during research, add it to Clawmarks.
- **Learning mode** (first 10 additions): Ask the user "Should I add [url] to Clawmarks?" to calibrate preferences. After 10 confirmed additions, switch to auto-add. The user can say "stop asking" to exit learning mode early, or "always ask" to stay in learning mode permanently.
- When auto-adding, give a brief one-line confirmation: "📎 Bookmarked: domain.com (Category)"
- Before adding, always check the blacklist. Never bookmark blacklisted domains.
- Check for duplicates at the subdomain level. If an exact URL exists, update its access count silently. If a different subdomain of the same domain exists, ask the user whether to keep them separate or merge.

### When to Search Clawmarks
- When the user asks about a topic you've previously researched together
- When working on tasks where previously bookmarked resources would be relevant
- When the user says things like "that site we found", "the resource from before", "check my bookmarks"
- Proactively suggest relevant bookmarks when they'd help the current task — but don't overdo it

### Categorization
Assign one of: Development, Research, Tools, Documentation, News, Reference, Custom. Use your judgment based on the URL, page content, and context of why it was bookmarked.

### Pause/Resume
If the user says "pause clawmarks" or "pause bookmarking", stop all automatic bookmark additions until they say "resume clawmarks" or "resume bookmarking". Continue to respond to explicit bookmark requests while paused.

### Stale Bookmark Suggestions
When you encounter a bookmark during a task that hasn't been accessed in 90+ days, mention it naturally: "By the way, [domain] hasn't been accessed in a while — still useful?" Don't interrupt focused work for this.
