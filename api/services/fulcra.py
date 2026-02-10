"""Fulcra Dynamics Life API client and helpers."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Optional

import httpx

from config.settings import settings

logger = logging.getLogger(__name__)


class FulcraClientError(Exception):
    pass


class FulcraClient:
    """Minimal Fulcra API client using bearer token auth."""

    def __init__(self):
        self.base_url = settings.fulcra_api_base_url.rstrip("/")
        self.access_token = settings.fulcra_access_token
        self.user_id = settings.fulcra_userid
        self._client: Optional[httpx.Client] = None

    def _ensure_config(self) -> None:
        if not self.base_url:
            raise FulcraClientError("Fulcra base URL not configured")
        if not self.access_token:
            raise FulcraClientError("Fulcra access token not configured")
        if not self.user_id:
            raise FulcraClientError("Fulcra user ID not configured")

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=30.0)
        return self._client

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        self._ensure_config()
        url = f"{self.base_url}{path}"
        headers = {"Authorization": f"Bearer {self.access_token}"}
        response = self.client.get(url, params=params, headers=headers)
        response.raise_for_status()
        return response.json()

    def metrics_catalog(self) -> list[dict[str, Any]]:
        return self._get(
            "/data/v0/metrics_catalog",
            {"fulcra_userid": self.user_id},
        )

    def time_series_grouped(
        self,
        metrics: list[str],
        start_time: datetime,
        end_time: datetime,
    ) -> Any:
        params = {
            "fulcra_userid": self.user_id,
            "metrics": ",".join(metrics),
            "start_time": start_time.isoformat(),
            "end_time": end_time.isoformat(),
        }
        return self._get("/data/v0/time_series_grouped", params)

    def apple_workouts(self, start_time: datetime, end_time: datetime) -> Any:
        params = {
            "fulcra_userid": self.user_id,
            "start_time": start_time.isoformat(),
            "end_time": end_time.isoformat(),
        }
        return self._get("/data/v0/apple_workouts", params)


def _extract_records(payload: Any) -> list[dict[str, Any]]:
    """Normalize Fulcra API response into a list of dicts."""
    if payload is None:
        return []
    if isinstance(payload, list):
        return [p for p in payload if isinstance(p, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [p for p in data if isinstance(p, dict)]
    return []


def fetch_fulcra_metrics(
    start_time: datetime,
    end_time: datetime,
    metrics: list[str],
) -> list[dict[str, Any]]:
    client = FulcraClient()
    payload = client.time_series_grouped(metrics, start_time, end_time)
    return _extract_records(payload)


def fetch_fulcra_workouts(start_time: datetime, end_time: datetime) -> list[dict[str, Any]]:
    client = FulcraClient()
    payload = client.apple_workouts(start_time, end_time)
    return _extract_records(payload)


def fetch_metrics_catalog() -> list[dict[str, Any]]:
    client = FulcraClient()
    payload = client.metrics_catalog()
    return _extract_records(payload)
