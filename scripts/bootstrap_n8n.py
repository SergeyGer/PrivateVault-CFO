#!/usr/bin/env python3
"""Idempotent bootstrap for the local n8n instance used by PrivateVault CFO.

What it does (safe to re-run):

1. Checks that n8n is reachable and that the configured API key works.
2. If the API key is missing/invalid: logs in as the owner (using
   ``N8N_OWNER_EMAIL`` / ``N8N_OWNER_PASSWORD`` from ``.env``), creates the
   owner through n8n's setup endpoint only when n8n reports first-run setup is
   pending, then creates a scoped API key and stores it in ``.env`` and the
   local key file (``N8N_API_KEY_FILE`` / ``~/.config/pvcfo/n8n_api_key``).
3. Imports/updates ``workflows/n8n/pvcfo_workflow_a_ingestion.json`` and
   ``pvcfo_workflow_c_advice.json`` through the public REST API, publishes
   (activates) them, and verifies that the webhook triggers are live.
4. Optionally recreates the n8n container via ``docker compose up -d
   --force-recreate n8n`` so compose-provided environment (PVC_FO_API_URL,
   PVC_FO_SERVICE_TOKEN, execution-data pruning) is applied. Named volumes are
   never removed, so the owner, API keys and workflows survive.

The existing owner/API key are never deleted or rotated by this script.  The
n8n webhooks themselves become callable only after the API stack is up; use
``scripts/n8n_smoke.py`` for end-to-end checks.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import n8n_workflows  # noqa: E402

ENV_PATH = REPO_ROOT / ".env"
DEFAULT_BASE_URL = "http://127.0.0.1:5678"
DEFAULT_KEY_FILE = Path.home() / ".config" / "pvcfo" / "n8n_api_key"
API_KEY_LABEL = "pvcfo-automation-full"
API_KEY_SCOPES = [
    "workflow:read",
    "workflow:create",
    "workflow:update",
    "workflow:delete",
    "workflow:list",
    "workflow:activate",
    "workflow:deactivate",
    "execution:read",
    "execution:list",
    "execution:delete",
    "tag:read",
    "tag:list",
    "project:list",
]


class BootstrapError(RuntimeError):
    """Fatal bootstrap failure with a user-actionable message."""


@dataclass
class HttpResponse:
    status: int
    headers: object
    body: bytes

    def json(self) -> object:
        if not self.body:
            return None
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None


def load_env_file(path: Path = ENV_PATH) -> dict[str, str]:
    """Minimal .env reader (KEY=VALUE, optional quotes, comments)."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def _write_private_text(path: Path, text: str) -> None:
    """Create/truncate a secret-bearing file with owner-only permissions.

    The file is created with mode 0600 before any content is written, so a
    permissive umask or a crash cannot leave a world-readable temp file behind
    (the bootstrap script persists local credentials by design).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def update_env_file(path: Path, key: str, value: str) -> None:
    """Replace or append KEY=value in .env, preserving file mode."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    pattern = re.compile(rf"^\s*{re.escape(key)}=")
    replaced = False
    out: list[str] = []
    for line in lines:
        if pattern.match(line):
            out.append(f"{key}={value}")
            replaced = True
        else:
            out.append(line)
    if not replaced:
        if out and out[-1].strip():
            out.append("")
        out.append(f"{key}={value}")
    tmp = path.with_name(path.name + ".tmp")
    _write_private_text(tmp, "\n".join(out) + "\n")
    try:
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        mode = 0o600
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def http_request(
    method: str,
    url: str,
    *,
    json_body: object | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> HttpResponse:
    request_headers = {"Accept": "application/json", "User-Agent": "pvcfo-bootstrap/1.0"}
    if headers:
        request_headers.update(headers)
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return HttpResponse(response.status, response.headers, response.read())
    except urllib.error.HTTPError as exc:
        return HttpResponse(exc.code, exc.headers, exc.read())
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise BootstrapError(
            f"n8n is not reachable at {url} ({reason}). Start it with "
            "`docker compose up -d n8n` (or check N8N_BASE_URL) and retry."
        ) from exc


def _cookie_from_headers(headers: object) -> str | None:
    get_all = getattr(headers, "get_all", None)
    if not callable(get_all):
        return None
    for header in get_all("Set-Cookie") or []:
        first = header.split(";", 1)[0].strip()
        if first.startswith("n8n-auth="):
            return first
    return None


def _api_headers(api_key: str) -> dict[str, str]:
    return {"X-N8N-API-KEY": api_key}


def public_api(
    base_url: str, api_key: str, method: str, path: str, body: object | None = None, timeout: float = 30.0
) -> HttpResponse:
    return http_request(method, base_url + path, json_body=body, headers=_api_headers(api_key), timeout=timeout)


def _public_key_works(base_url: str, api_key: str) -> bool:
    if not api_key:
        return False
    try:
        response = public_api(base_url, api_key, "GET", "/api/v1/workflows?limit=1")
    except BootstrapError:
        raise
    return response.status == 200


def _login_owner(base_url: str, email: str, password: str) -> str | None:
    response = http_request(
        "POST",
        base_url + "/rest/login",
        json_body={"emailOrLdapLoginId": email, "password": password},
        timeout=15.0,
    )
    if response.status == 200:
        return _cookie_from_headers(response.headers)
    return None


def _setup_pending(base_url: str) -> bool:
    try:
        response = http_request("GET", base_url + "/rest/settings", timeout=10.0)
    except BootstrapError:
        return False
    payload = response.json()
    if not isinstance(payload, dict):
        return False
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    management = data.get("userManagement") if isinstance(data, dict) else None
    return bool(management and management.get("showSetupOnFirstLoad"))


def _setup_owner(base_url: str, email: str, password: str) -> str | None:
    response = http_request(
        "POST",
        base_url + "/rest/owner/setup",
        json_body={
            "email": email,
            "firstName": "PrivateVault",
            "lastName": "Owner",
            "password": password,
        },
        timeout=20.0,
    )
    if response.status in {200, 201}:
        return _cookie_from_headers(response.headers)
    payload = response.json()
    message = payload.get("message") if isinstance(payload, dict) else None
    raise BootstrapError(
        f"n8n owner setup failed (HTTP {response.status})"
        + (f": {message}" if message else "")
        + ". Check N8N_OWNER_EMAIL / N8N_OWNER_PASSWORD in .env."
    )


def _create_api_key(base_url: str, cookie: str, key_file: Path, env_path: Path) -> str:
    response = http_request(
        "POST",
        base_url + "/rest/api-keys",
        json_body={"label": API_KEY_LABEL, "scopes": API_KEY_SCOPES, "expiresAt": None},
        headers={"Cookie": cookie},
        timeout=20.0,
    )
    payload = response.json()
    data = payload.get("data") if isinstance(payload, dict) else None
    raw_key = data.get("rawApiKey") if isinstance(data, dict) else None
    if response.status not in {200, 201} or not raw_key:
        message = payload.get("message") if isinstance(payload, dict) else None
        raise BootstrapError(
            f"could not create an n8n API key (HTTP {response.status})"
            + (f": {message}" if message else "")
        )
    _write_private_text(key_file, str(raw_key))
    update_env_file(env_path, "N8N_API_KEY", str(raw_key))
    print("n8n API key stored in the local key file and .env (owner-only permissions)")
    return str(raw_key)


def ensure_api_key(
    base_url: str,
    *,
    email: str,
    password: str,
    key_file: Path,
    env_path: Path,
    configured_key: str,
    auth_timeout: float = 45.0,
) -> str:
    """Validate the configured key, or recover/create one via the owner session.

    n8n's ``/healthz`` endpoint can be live while the REST/login subsystem is
    still warming up (observed after a container recreation).  Retry for a
    bounded window before concluding that the key/owner credentials are wrong.
    """
    if configured_key and _public_key_works(base_url, configured_key):
        return configured_key

    deadline = time.monotonic() + max(0.0, auth_timeout)
    wait_started = time.monotonic()
    printed_wait = False
    cookie: str | None = None
    while True:
        if configured_key and _public_key_works(base_url, configured_key):
            return configured_key
        if _setup_pending(base_url):
            if not email or not password:
                raise BootstrapError(
                    "n8n has no owner yet; set N8N_OWNER_EMAIL and N8N_OWNER_PASSWORD in .env to create it"
                )
            cookie = _setup_owner(base_url, email, password)
        elif email and password:
            cookie = _login_owner(base_url, email, password)
        if cookie:
            break
        if time.monotonic() >= deadline:
            break
        if not printed_wait:
            print(
                f"waiting for n8n authentication to become ready (configured API key rejected; "
                f"retrying for up to {auth_timeout:.0f}s)"
            )
            printed_wait = True
        time.sleep(3.0)

    if cookie is None:
        if time.monotonic() - wait_started < 1.0:
            print("configured n8n API key is missing or rejected; using the owner account to recover")
        raise BootstrapError(
            "could not authenticate to n8n with the configured API key or the owner account "
            "(N8N_OWNER_EMAIL / N8N_OWNER_PASSWORD). The owner is never reset automatically; "
            "fix the credentials or provide a valid N8N_API_KEY."
        )
    api_key = _create_api_key(base_url, cookie, key_file, env_path)
    if not _public_key_works(base_url, api_key):
        raise BootstrapError("the newly created n8n API key was rejected by the public API")
    return api_key


def list_workflows(base_url: str, api_key: str) -> list[dict]:
    workflows: list[dict] = []
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        path = "/api/v1/workflows?limit=100"
        if cursor:
            path += "&cursor=" + urllib.parse.quote(cursor)
        response = public_api(base_url, api_key, "GET", path)
        payload = response.json()
        if response.status != 200 or not isinstance(payload, dict):
            raise BootstrapError(
                f"listing n8n workflows failed (HTTP {response.status}); check the API key scopes "
                "(workflow:list/workflow:read)."
            )
        workflows.extend(item for item in payload.get("data", []) if isinstance(item, dict))
        cursor = payload.get("nextCursor")
        if not cursor or cursor in seen:
            break
        seen.add(cursor)
    return workflows


def workflow_matches(live: dict, desired: dict) -> bool:
    if live.get("name") != desired.get("name"):
        return False
    if (live.get("description") or "") != (desired.get("description") or ""):
        return False
    if live.get("connections") != desired.get("connections"):
        return False
    live_nodes = {node.get("name"): node for node in live.get("nodes", []) if isinstance(node, dict)}
    if len(live_nodes) != len(desired.get("nodes", [])):
        return False
    for desired_node in desired.get("nodes", []):
        live_node = live_nodes.get(desired_node.get("name"))
        if not live_node:
            return False
        for key, value in desired_node.items():
            if live_node.get(key) != value:
                return False
    for key, value in desired.get("settings", {}).items():
        if key == "redactionPolicy":
            # n8n accepts but does not echo this setting; it is kept in the export file.
            continue
        if live.get("settings", {}).get(key) != value:
            return False
    return True


def publish_workflow(base_url: str, api_key: str, workflow_id: str, timeout: float = 30.0) -> None:
    response = public_api(base_url, api_key, "POST", f"/api/v1/workflows/{workflow_id}/publish", {})
    if response.status not in {200, 201}:
        payload = response.json()
        message = payload.get("message") if isinstance(payload, dict) else response.body[:200]
        raise BootstrapError(
            f"publishing workflow {workflow_id} failed (HTTP {response.status}): {message}. "
            "The API key needs workflow:activate; a webhook path conflict must be resolved first."
        )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status_response = public_api(
            base_url, api_key, "GET", f"/api/v1/workflows/{workflow_id}/publication-status"
        )
        if status_response.status == 404:
            return  # instance publishes synchronously
        payload = status_response.json()
        if status_response.status == 200 and isinstance(payload, dict):
            state = str(payload.get("status", "")).lower()
            if payload.get("liveVersionId") or state in {"published", "active", "activated", "success"}:
                return
            if state in {"failed", "error"} or payload.get("errorMessage"):
                raise BootstrapError(
                    f"n8n publication failed for workflow {workflow_id}: "
                    f"{payload.get('errorMessage') or payload.get('status')}"
                )
        time.sleep(0.5)
    raise BootstrapError(f"timed out waiting for n8n to publish workflow {workflow_id}")


def import_and_publish(base_url: str, api_key: str, *, no_workflows: bool = False) -> list[dict]:
    if no_workflows:
        return []
    existing = {wf.get("name"): wf for wf in list_workflows(base_url, api_key)}
    results: list[dict] = []
    for key in ("a", "c"):
        filename, builder = n8n_workflows.WORKFLOWS[key]
        desired = builder()
        problems = n8n_workflows.validate_workflow(desired)
        if problems:
            raise BootstrapError(f"{filename}: {'; '.join(problems)}")
        live = existing.get(desired["name"])
        if live is not None:
            # The list endpoint omits fields such as description; compare against the full record.
            detailed = public_api(base_url, api_key, "GET", f"/api/v1/workflows/{live['id']}").json()
            if isinstance(detailed, dict):
                live = detailed
        if live is None:
            response = public_api(base_url, api_key, "POST", "/api/v1/workflows", desired)
            action = "created"
        elif workflow_matches(live, desired):
            response = HttpResponse(200, None, json.dumps(live).encode("utf-8"))
            action = "unchanged"
        else:
            response = public_api(
                base_url, api_key, "PUT", f"/api/v1/workflows/{live['id']}", desired
            )
            action = "updated"
        payload = response.json()
        if response.status not in {200, 201} or not isinstance(payload, dict) or not payload.get("id"):
            message = payload.get("message") if isinstance(payload, dict) else response.body[:200]
            raise BootstrapError(
                f"importing workflow '{desired['name']}' failed (HTTP {response.status}): {message}"
            )
        workflow_id = payload["id"]
        current = public_api(base_url, api_key, "GET", f"/api/v1/workflows/{workflow_id}").json()
        if not isinstance(current, dict):
            raise BootstrapError(f"could not read back workflow {workflow_id}")
        if not current.get("active"):
            publish_workflow(base_url, api_key, workflow_id)
            current = public_api(base_url, api_key, "GET", f"/api/v1/workflows/{workflow_id}").json()
        if not isinstance(current, dict) or not current.get("active") or not current.get("activeVersionId"):
            raise BootstrapError(
                f"workflow '{desired['name']}' ({workflow_id}) was imported but is not active/published"
            )
        if not workflow_matches(current, desired):
            raise BootstrapError(
                f"workflow '{desired['name']}' ({workflow_id}) does not match "
                f"workflows/n8n/{filename} after import"
            )
        results.append(
            {
                "name": desired["name"],
                "id": workflow_id,
                "file": filename,
                "action": action,
                "active": bool(current.get("active")),
                "activeVersionId": current.get("activeVersionId"),
            }
        )
    return results


def recreate_n8n(compose_files: list[str]) -> None:
    command = ["docker", "compose"]
    for compose_file in compose_files:
        command += ["-f", compose_file]
    command += ["up", "-d", "--force-recreate", "n8n"]
    print("running: " + " ".join(command))
    try:
        completed = subprocess.run(command, cwd=REPO_ROOT, check=False)
    except FileNotFoundError as exc:
        raise BootstrapError("docker CLI not found; cannot recreate n8n") from exc
    if completed.returncode != 0:
        raise BootstrapError(
            "docker compose could not recreate n8n. If Docker reports that the network needs to be "
            "recreated, run `docker compose down` (without -v) and `docker compose up -d`."
        )


def wait_for_n8n(base_url: str, timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            response = http_request("GET", base_url + "/healthz", timeout=3.0)
        except BootstrapError:
            time.sleep(1.0)
            continue
        if response.status == 200:
            return
        time.sleep(1.0)
    raise BootstrapError(f"n8n did not become healthy at {base_url} within {timeout:.0f}s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n8n-url", default=os.environ.get("N8N_BASE_URL"))
    parser.add_argument("--no-workflows", action="store_true", help="check owner/API key only")
    parser.add_argument(
        "--auth-timeout",
        type=float,
        default=45.0,
        help="seconds to wait for n8n login/API-key checks after /healthz is reachable (default 45)",
    )
    parser.add_argument(
        "--recreate-n8n",
        action="store_true",
        help="run `docker compose up -d --force-recreate n8n` before bootstrapping (volumes preserved)",
    )
    parser.add_argument(
        "--compose-file",
        action="append",
        default=None,
        help="compose file for --recreate-n8n (repeatable; default docker-compose.yml)",
    )
    args = parser.parse_args(argv)

    env_file = load_env_file(ENV_PATH)
    config = {**env_file, **{k: v for k, v in os.environ.items() if k.startswith(("N8N_", "PVC_FO_"))}}
    base_url = (args.n8n_url or config.get("N8N_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    api_key = config.get("N8N_API_KEY", "")
    email = config.get("N8N_OWNER_EMAIL", "")
    password = config.get("N8N_OWNER_PASSWORD", "")
    key_file = Path(os.environ.get("N8N_API_KEY_FILE") or config.get("N8N_API_KEY_FILE") or DEFAULT_KEY_FILE)

    if args.recreate_n8n:
        recreate_n8n(args.compose_file or ["docker-compose.yml"])
        wait_for_n8n(base_url)

    wait_for_n8n(base_url)
    print(f"n8n reachable at {base_url}")
    api_key = ensure_api_key(
        base_url,
        email=email,
        password=password,
        key_file=key_file,
        env_path=ENV_PATH,
        configured_key=api_key,
        auth_timeout=args.auth_timeout,
    )
    print("n8n owner/API key OK")
    results = import_and_publish(base_url, api_key, no_workflows=args.no_workflows)
    for result in results:
        print(
            f"workflow {result['name']}: id={result['id']} action={result['action']} "
            f"active={result['active']} activeVersionId={result['activeVersionId']} ({result['file']})"
        )
    if results:
        print("publish/activation verified via n8n public API")
    print("bootstrap complete")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BootstrapError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
