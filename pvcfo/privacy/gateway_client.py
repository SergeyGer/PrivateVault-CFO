"""HTTP client for the isolated Financial Privacy Gateway.

The API process never performs provider egress itself.  All hybrid traffic goes
through the gateway service using a dedicated service token; the client is
fail-closed (connection failures raise ``GatewayUnavailableError``).
"""

from __future__ import annotations

from typing import Any

import httpx

from pvcfo.config import Settings, get_settings
from pvcfo.core.errors import GatewayUnavailableError


class GatewayClient:
    def __init__(self, settings: Settings | None = None, *, timeout: float = 15.0) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.gateway_url.rstrip("/")
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "X-Service-Token": self.settings.gateway_service_token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request(self, method: str, path: str, *, json: dict[str, Any] | None = None, timeout: float | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=timeout or self.timeout, follow_redirects=False) as client:
                response = client.request(method, url, headers=self._headers(), json=json)
        except Exception as exc:  # noqa: BLE001 - normalize transport failures
            raise GatewayUnavailableError("Privacy gateway is unavailable") from exc
        if response.status_code >= 500:
            raise GatewayUnavailableError("Privacy gateway returned a server error")
        try:
            data = response.json()
        except Exception as exc:  # noqa: BLE001
            raise GatewayUnavailableError("Privacy gateway returned an invalid response") from exc
        if response.status_code >= 400:
            message = "Privacy gateway rejected the request"
            code = "GATEWAY_REJECTED"
            if isinstance(data, dict):
                err = data.get("error") if isinstance(data.get("error"), dict) else data
                code = str(err.get("code", code))
                message = str(err.get("message", message))
            raise GatewayUnavailableError(message, code=code, status_code=response.status_code, details={"gateway_status": response.status_code})
        if not isinstance(data, dict):
            raise GatewayUnavailableError("Privacy gateway returned an unexpected payload")
        return data

    # --- consents -------------------------------------------------------
    def register_consent(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/v1/consents", json=payload)

    def revoke_consent(self, consent_id: str) -> dict[str, Any]:
        return self._request("POST", f"/v1/consents/{consent_id}/revoke", json={})

    def get_consent(self, consent_id: str) -> dict[str, Any] | None:
        try:
            return self._request("GET", f"/v1/consents/{consent_id}")
        except GatewayUnavailableError as exc:
            if exc.status_code == 404:
                return None
            raise

    # --- execution ------------------------------------------------------
    def execute(self, payload: dict[str, Any], *, timeout: float | None = None) -> dict[str, Any]:
        # Provider timeouts (30s) + retry + backoff are handled inside the gateway.
        return self._request("POST", "/v1/gateway/execute", json=payload, timeout=timeout or 45.0)

    # --- inspection -----------------------------------------------------
    def list_decisions(self, *, limit: int = 50) -> dict[str, Any]:
        return self._request("GET", f"/v1/gateway/decisions?limit={int(limit)}")

    def get_decision(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/gateway/decisions/{run_id}")

    def verify_audit(self) -> dict[str, Any]:
        return self._request("GET", "/v1/audit/verify")

    def health(self) -> bool:
        try:
            with httpx.Client(timeout=1.5, follow_redirects=False) as client:
                response = client.get(f"{self.base_url}/health/live")
            return response.status_code == 200
        except Exception:  # noqa: BLE001
            return False


def get_gateway_client(settings: Settings | None = None) -> GatewayClient:
    return GatewayClient(settings)
