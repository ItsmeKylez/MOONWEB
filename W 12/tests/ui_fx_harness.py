"""Shared harness for the ui_smoke_fx / ui_smoke_pages tests: serves web/static with a MOCKED /api (no bot, no Discord)."""
import json, os, time
from urllib.parse import urlparse
STATIC = os.environ.get("STATIC", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "static"))
NOW = int(time.time())
USERS = {"7": {"id": "7", "name": "alice", "avatar": None}, "8": {"id": "8", "name": "bob", "avatar": None}}
def overview():
    return {"protections": {"antinuke": True, "antiraid": False, "antispam": True},
            "stats": {"open_tickets": 4, "cases_week": 12, "warns_total": 37, "whitelist": 5, "avg_rating": 4.6},
            "log_channels_set": 5, "log_channels_total": 8, "users": USERS,
            "recent_cases": [{"number": n, "action": a, "user_id": "8", "moderator_id": "7", "created_at": NOW - n*3600}
                             for n, a in ((3, "ban"), (2, "kick"), (1, "timeout"))]}
ANON = {"v": False}
PATCHES = []
LAST = {"query": ""}        # query string of the API request being answered (a test may read it)
def body_for(path):
    if path.endswith("/logs"):
        return {"channels": {}}
    if path == "/api/session":
        return {"user": USERS["7"], "guilds": [{"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}], "invite": "#"}
    if path.endswith("/meta"):
        return {"guild": {"id": "1", "name": "Zyn HQ", "icon": None, "members": 321}, "roles": [], "channels": [{"id": "10", "name": "general", "type": "text", "category": None}, {"id": "11", "name": "mod-log", "type": "text", "category": None}],
                "categories": [], "log_categories": [{"key": "mensajes", "label": "Messages"}, {"key": "miembros", "label": "Members"}, {"key": "moderacion", "label": "Moderation"}], "priorities": [], "schema": {"sections": {}, "nav": []}}
    if path.endswith("/overview"): return overview()
    return {}
async def install(page):
    async def handle(route):
        u = urlparse(route.request.url)
        if u.hostname in ("fonts.googleapis.com", "fonts.gstatic.com"): return await route.abort()
        if u.path.startswith("/api/"):
            if route.request.method != "GET": PATCHES.append((route.request.method, u.path, route.request.post_data))
            if u.path == "/api/session" and ANON["v"]:
                return await route.fulfill(status=401, content_type="application/json", body='{"error":"login"}')
            LAST["query"] = u.query
            b = body_for(u.path)
            st = 200
            if isinstance(b, tuple): st, b = b           # a test may return (status, body) to simulate an API error
            return await route.fulfill(status=st, content_type="application/json", body=json.dumps(b))
        p = "index.html" if u.path == "/" else u.path.replace("/static/", "").lstrip("/")
        f = os.path.join(STATIC, p)
        if os.path.isfile(f):
            ct = {"js": "text/javascript", "css": "text/css", "html": "text/html", "svg": "image/svg+xml"}.get(f.rsplit(".", 1)[-1], "text/plain")
            return await route.fulfill(status=200, content_type=ct, body=open(f, "rb").read())
        await route.fulfill(status=404, body="")
    await page.route("**/*", handle)
