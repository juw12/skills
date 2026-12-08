"""Product Hunt through its official MCP server (https://mcp.producthunt.com/mcp).

Why: Product Hunt offers this route for AI assistants; it is not web scraping.
Scopes asked: mcp:account launches:read launches:write (never the ads scopes, so no money can be spent).
Tokens live in ~/.config/hone-grow/producthunt.json and are never printed.

    python ph_mcp.py connect [--port 8765] [--url-file FILE]   one-time sign-in in a browser (OAuth + PKCE)
    python ph_mcp.py call TOOL '{"json": "arguments"}'         call one tool, print the JSON result
    python ph_mcp.py call TOOL @arguments.json
    python ph_mcp.py upload LAUNCH_ID thumbnail|gallery FILE KEY   stage one image, print its asset id

Rule kept from Product Hunt's own tool text: submit_launch is called first WITHOUT a confirmation token
(a preview, nothing is submitted). The token is sent only after Juwen has seen that preview and said yes.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import mimetypes
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

MCP_URL = "https://mcp.producthunt.com/mcp"
METADATA_URL = "https://www.producthunt.com/.well-known/oauth-authorization-server/mcp/oauth"
SCOPES = "mcp:account launches:read launches:write"
USER_AGENT = "hone-launch/0.1 (MCP client of github.com/juw12; python)"
STORE = Path.home() / ".config" / "hone-grow" / "producthunt.json"
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""


def _opener():
    handlers = [urllib.request.ProxyHandler({"https": PROXY, "http": PROXY})] if PROXY else []
    return urllib.request.build_opener(*handlers)


def _request(url, data=None, headers=None, method=None, timeout=90):
    all_headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/event-stream"}
    all_headers.update(headers or {})
    request = urllib.request.Request(url, data=data, headers=all_headers, method=method)
    try:
        response = _opener().open(request, timeout=timeout)
        return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def _load():
    return json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}


def _save(data):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(data, indent=1), encoding="utf-8")


def _form(url, fields):
    return _request(url, data=urllib.parse.urlencode(fields).encode("utf-8"), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")


def connect(port=8765, url_file=None, wait_seconds=240):
    status, body = _request(METADATA_URL)
    if status != 200:
        raise SystemExit(f"metadata: HTTP {status}")
    metadata = json.loads(body)
    store = _load()
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    if store.get("redirect_uri") != redirect_uri or not store.get("client_id"):
        registration = {
            "client_name": "hone launch (Juwen Lie's own tool)",
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": SCOPES,
        }
        status, body = _request(metadata["registration_endpoint"], data=json.dumps(registration).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
        if status not in (200, 201):
            raise SystemExit(f"register: HTTP {status} {body[:300]}")
        store = {"client_id": json.loads(body)["client_id"], "redirect_uri": redirect_uri}
        _save(store)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    state = secrets.token_urlsafe(24)
    authorize_url = metadata["authorization_endpoint"] + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": store["client_id"], "redirect_uri": redirect_uri, "scope": SCOPES,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "resource": MCP_URL,
    })
    if url_file:
        Path(url_file).write_text(authorize_url, encoding="utf-8")
    else:
        print("Open this in the browser where you are signed in to Product Hunt:\n" + authorize_url, flush=True)

    received = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            received.update({key: values[0] for key, values in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<p>Product Hunt is connected to hone launch. You can close this tab.</p>")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 2
    deadline = time.time() + wait_seconds
    while time.time() < deadline and "code" not in received and "error" not in received:
        server.handle_request()
    server.server_close()
    if received.get("state") != state or "code" not in received:
        raise SystemExit("no sign-in received: " + str({key: value for key, value in received.items() if key != "code"}))
    status, body = _form(metadata["token_endpoint"], {
        "grant_type": "authorization_code", "code": received["code"], "redirect_uri": redirect_uri,
        "client_id": store["client_id"], "code_verifier": verifier, "resource": MCP_URL,
    })
    if status != 200:
        raise SystemExit(f"token: HTTP {status} {body[:300]}")
    _store_tokens(store, json.loads(body), metadata)
    print("connected; scopes:", json.loads(body).get("scope", SCOPES))


def _store_tokens(store, tokens, metadata):
    store["access_token"] = tokens["access_token"]
    if tokens.get("refresh_token"):
        store["refresh_token"] = tokens["refresh_token"]
    store["expires_at"] = time.time() + float(tokens.get("expires_in", 3600)) - 60
    store["token_endpoint"] = metadata["token_endpoint"]
    _save(store)


def _token():
    store = _load()
    if not store.get("access_token"):
        raise SystemExit("not connected: run `ph_mcp.py connect` first")
    if time.time() > store.get("expires_at", 0) and store.get("refresh_token"):
        status, body = _form(store["token_endpoint"], {"grant_type": "refresh_token", "refresh_token": store["refresh_token"], "client_id": store["client_id"], "resource": MCP_URL})
        if status != 200:
            raise SystemExit(f"refresh: HTTP {status} {body[:200]}; run connect again")
        _store_tokens(store, json.loads(body), {"token_endpoint": store["token_endpoint"]})
        store = _load()
    return store["access_token"]


def call(tool, arguments=None):
    """Call one MCP tool. Returns the structured result (dict) or {'error': ...}."""
    payload = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "tools/call", "params": {"name": tool, "arguments": arguments or {}}}
    status, body = _request(MCP_URL, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", "Authorization": "Bearer " + _token()}, method="POST")
    if body.lstrip().startswith("event:") or body.lstrip().startswith("data:"):
        body = "".join(line[5:].strip() for line in body.splitlines() if line.startswith("data:"))
    try:
        message = json.loads(body)
    except ValueError:
        return {"error": f"HTTP {status}", "body": body[:500]}
    if "error" in message:
        return {"error": message["error"]}
    result = message.get("result", {})
    if result.get("structuredContent") is not None:
        answer = result["structuredContent"]
    else:
        text = "".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text")
        try:
            answer = json.loads(text)
        except ValueError:
            answer = {"text": text}
    if result.get("isError") and isinstance(answer, dict):
        answer.setdefault("is_error", True)
    return answer


def upload(launch_id, kind, file_path, key):
    """Stage one local image for a launch; returns the asset id once it is ready."""
    staged = call("prepare_launch_asset", {"launch_id": str(launch_id), "kind": kind, "idempotency_key": key})
    data = staged.get("data", staged)
    asset = data.get("asset", data)
    ticket = data.get("upload") or asset.get("upload")
    if ticket and ticket.get("url"):
        file_bytes = Path(file_path).read_bytes()
        boundary = "----hone" + uuid.uuid4().hex
        content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{Path(file_path).name}\"\r\nContent-Type: {content_type}\r\n\r\n").encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
        headers = dict(ticket.get("headers") or {})
        headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
        status, response_body = _request(ticket["url"], data=body, headers=headers, method="POST", timeout=180)
        if status not in (200, 201, 202, 204):
            return {"error": f"upload HTTP {status}", "body": response_body[:300], "staged": staged}
    for _ in range(20):
        staged = call("prepare_launch_asset", {"launch_id": str(launch_id), "kind": kind, "idempotency_key": key})
        data = staged.get("data", staged)
        asset = data.get("asset", data)
        if asset.get("status") in ("ready", "failed") or data.get("status") in ("ready", "failed"):
            break
        time.sleep(3)
    return staged


def main(argv):
    if len(argv) >= 1 and argv[0] == "connect":
        port = int(argv[argv.index("--port") + 1]) if "--port" in argv else 8765
        url_file = argv[argv.index("--url-file") + 1] if "--url-file" in argv else None
        connect(port, url_file)
    elif len(argv) >= 2 and argv[0] == "call":
        raw = argv[2] if len(argv) > 2 else "{}"
        arguments = json.loads(Path(raw[1:]).read_text(encoding="utf-8")) if raw.startswith("@") else json.loads(raw)
        print(json.dumps(call(argv[1], arguments), indent=1, ensure_ascii=False))
    elif len(argv) == 5 and argv[0] == "upload":
        print(json.dumps(upload(argv[1], argv[2], argv[3], argv[4]), indent=1, ensure_ascii=False))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
