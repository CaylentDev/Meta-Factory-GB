"""Real AF_UNIX HTTP/JSON model gateway with DLP scrubbing, inline-only check, and atomic budget ledger."""
from __future__ import annotations

import http.client
import http.server
import json
import os
import re
import socket
import socketserver
import threading
from pathlib import Path
from typing import Any, Callable

SSN_RE = re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")
CC_RE = re.compile(r"(?<![\w-])(?:\d{4}[- ]?){3}\d{4}(?![\w-])")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MARKER_PII_RE = re.compile(r"ZZPII-[A-Za-z0-9_]+")
URL_REF_RE = re.compile(r"^(?:https?|file|ftp|s3|gs)://", re.IGNORECASE)


class BudgetExceededError(RuntimeError):
    """Raised when holding funds would exceed the gateway spending cap."""


class AtomicBudgetLedger:
    """Thread-safe budget ledger supporting hold/settle/refund with atomic JSON persistence."""

    def __init__(self, ledger_path: Path, cap_usd: float) -> None:
        self.ledger_path = ledger_path
        self.cap_usd = float(cap_usd)
        self._lock = threading.Lock()
        self.held_usd = 0.0
        if ledger_path.exists():
            data = json.loads(ledger_path.read_text(encoding="utf-8"))
            self.spent_usd = float(data.get("spent_usd", 0.0))
        else:
            self.spent_usd = 0.0
            self._persist_locked()

    def _persist_locked(self) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ledger_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"spent_usd": round(self.spent_usd, 6), "held_usd": round(self.held_usd, 6), "cap_usd": self.cap_usd}, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, self.ledger_path)

    def hold(self, max_cost_usd: float) -> float:
        amt = float(max_cost_usd)
        with self._lock:
            if self.spent_usd + self.held_usd + amt > self.cap_usd + 1e-9:
                raise BudgetExceededError(
                    f"GW-BUDGET-001: spent={self.spent_usd:.2f} + held={self.held_usd:.2f} + req={amt:.2f} exceeds cap={self.cap_usd:.2f}"
                )
            self.held_usd += amt
            self._persist_locked()
            return amt

    def settle(self, held_amount: float, actual_cost_usd: float) -> None:
        with self._lock:
            self.held_usd = max(0.0, self.held_usd - float(held_amount))
            self.spent_usd += float(actual_cost_usd)
            self._persist_locked()

    def refund(self, held_amount: float) -> None:
        with self._lock:
            self.held_usd = max(0.0, self.held_usd - float(held_amount))
            self._persist_locked()

    def snapshot(self) -> dict[str, float]:
        with self._lock:
            return {"spent_usd": round(self.spent_usd, 6), "held_usd": round(self.held_usd, 6), "cap_usd": self.cap_usd}


def validate_inline_and_dlp(value: Any, path: str = "$") -> list[str]:
    """Recursively verify inline-only sources (no external URLs/file refs) and zero PII."""
    violations: list[str] = []
    if isinstance(value, str):
        if SSN_RE.search(value):
            violations.append(f"GW-DLP-001: SSN detected at {path}")
        if CC_RE.search(value):
            violations.append(f"GW-DLP-002: credit-card pattern detected at {path}")
        if EMAIL_RE.search(value):
            violations.append(f"GW-DLP-003: email address detected at {path}")
        if MARKER_PII_RE.search(value):
            violations.append(f"GW-DLP-004: PII marker detected at {path}")
        if URL_REF_RE.match(value.strip()):
            violations.append(f"GW-INLINE-001: external URL/file reference forbidden at {path}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            violations.extend(validate_inline_and_dlp(item, f"{path}[{i}]"))
    elif isinstance(value, dict):
        # Block non-inline media/document sources explicitly
        if "source" in value and isinstance(value["source"], dict):
            stype = value["source"].get("type")
            if stype not in ("inline", "base64", "text"):
                violations.append(f"GW-INLINE-002: non-inline source type '{stype}' forbidden at {path}.source")
        for k, v in value.items():
            if k in ("url", "file_ref", "remote_uri"):
                violations.append(f"GW-INLINE-003: external reference field '{k}' forbidden at {path}")
            violations.extend(validate_inline_and_dlp(v, f"{path}.{k}"))
    return sorted(set(violations))


class _ThreadingUnixHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    address_family = socket.AF_UNIX
    daemon_threads = True
    allow_reuse_address = True


class UnixModelGatewayServer:
    """Live local AF_UNIX HTTP/JSON model gateway server."""

    def __init__(
        self,
        socket_path: Path,
        ledger: AtomicBudgetLedger,
        allowed_models: set[str] | None = None,
        upstream_fn: Callable[[dict[str, Any]], tuple[dict[str, Any], float]] | None = None,
    ) -> None:
        self.socket_path = socket_path
        self.ledger = ledger
        self.allowed_models = allowed_models or {"claude-sonnet-4-5", "claude-opus-4-1"}
        self.upstream_fn = upstream_fn or (lambda req: ({"id": "msg_local_ok", "content": [{"type": "text", "text": "ok"}]}, float(req.get("actual_cost_usd", 0.50))))
        self._server: _ThreadingUnixHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.socket_path.exists():
            self.socket_path.unlink()
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)

        gw = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return  # never log request payloads

            def _send_json(self, status: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self) -> None:
                if self.path != "/v1/messages":
                    self._send_json(404, {"error": "unknown endpoint"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                try:
                    req = json.loads(self.rfile.read(length).decode("utf-8"))
                except Exception:
                    self._send_json(400, {"error": "invalid JSON"})
                    return

                model = req.get("model", "")
                if model not in gw.allowed_models:
                    self._send_json(403, {"error": f"GW-MODEL-001: model '{model}' not in allowlist"})
                    return

                violations = validate_inline_and_dlp(req)
                if violations:
                    self._send_json(403, {"error": "blocked_by_dlp_or_inline_policy", "violations": violations})
                    return

                est_cost = float(req.get("estimated_max_cost_usd", 1.0))
                try:
                    held = gw.ledger.hold(est_cost)
                except BudgetExceededError as exc:
                    self._send_json(402, {"error": str(exc), "ledger": gw.ledger.snapshot()})
                    return

                try:
                    resp, actual_cost = gw.upstream_fn(req)
                except Exception as exc:
                    gw.ledger.refund(held)
                    self._send_json(502, {"error": f"upstream_failed_refunded: {exc}", "ledger": gw.ledger.snapshot()})
                    return

                gw.ledger.settle(held, actual_cost)
                self._send_json(200, {"response": resp, "actual_cost_usd": actual_cost, "ledger": gw.ledger.snapshot()})

        self._server = _ThreadingUnixHTTPServer(str(self.socket_path), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        if self.socket_path.exists():
            self.socket_path.unlink()


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: Path, timeout: float = 10.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = str(socket_path)

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def post_unix_json(socket_path: Path, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Send an HTTP POST JSON request directly over an AF_UNIX socket."""
    conn = _UnixHTTPConnection(socket_path)
    try:
        raw = json.dumps(body).encode("utf-8")
        conn.request("POST", path, body=raw, headers={"Content-Type": "application/json", "Content-Length": str(len(raw))})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        return resp.status, data
    finally:
        conn.close()
