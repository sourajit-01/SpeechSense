"""Same-origin Python entry point for the SpeechSense Vercel build."""
import re
from urllib.parse import parse_qsl, urlencode

from backend.main import app

route_pattern = re.compile(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*")

class SpeechSenseRoute:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in {"http", "websocket"} and scope["path"].rstrip("/") in {"/api", "/api/index"}:
            fields = parse_qsl(scope.get("query_string", b"").decode(), keep_blank_values=True)
            route = next((v for k, v in fields if k == "__speech_route"), "")
            if route_pattern.fullmatch(route):
                path = "/api/" + route
                scope = {**scope, "path": path, "raw_path": path.encode(),
                         "query_string": urlencode([(k, v) for k, v in fields if k != "__speech_route"]).encode()}
        await self.app(scope, receive, send)

app.add_middleware(SpeechSenseRoute)
