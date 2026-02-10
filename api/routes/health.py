"""Health dashboard API endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from api.services.fulcra import (
    FulcraClientError,
    fetch_fulcra_metrics,
    fetch_fulcra_workouts,
    fetch_metrics_catalog,
)
from config.settings import settings

router = APIRouter(prefix="/api/health", tags=["health"])


class DailyMetric(BaseModel):
    date: str
    value: float


class MetricSeries(BaseModel):
    name: str
    unit: str | None
    total: float
    average: float
    daily: list[DailyMetric]


class WorkoutEntry(BaseModel):
    start_time: str
    end_time: str
    workout_type: str | None
    duration_minutes: float | None
    energy_burned: float | None


class HealthSummaryResponse(BaseModel):
    start: str
    end: str
    steps: MetricSeries | None
    heart_rate: MetricSeries | None
    sleep: MetricSeries | None
    workouts: list[WorkoutEntry]


def _parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _metric_catalog_by_name(catalog: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    mapping = {}
    for item in catalog:
        name = item.get("name") or item.get("metric")
        if isinstance(name, str):
            mapping[name.lower()] = item
    return mapping


def _aggregate_daily(records: list[dict[str, Any]], value_key: str, mode: str) -> dict[str, float]:
    daily: dict[str, list[float]] = {}
    for record in records:
        ts = _parse_timestamp(record.get("timestamp") or record.get("time") or record.get("t"))
        if not ts:
            continue
        value = record.get(value_key)
        if value is None:
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        date_key = ts.date().isoformat()
        daily.setdefault(date_key, []).append(numeric)

    aggregated: dict[str, float] = {}
    for date_key, values in daily.items():
        if not values:
            continue
        if mode == "sum":
            aggregated[date_key] = sum(values)
        else:
            aggregated[date_key] = sum(values) / len(values)
    return aggregated


def _build_series(name: str, unit: str | None, daily_values: dict[str, float]) -> MetricSeries:
    daily_list = [
        DailyMetric(date=date_key, value=round(value, 2))
        for date_key, value in sorted(daily_values.items())
    ]
    total = sum(v for v in daily_values.values())
    average = total / len(daily_values) if daily_values else 0.0
    return MetricSeries(
        name=name,
        unit=unit,
        total=round(total, 2),
        average=round(average, 2),
        daily=daily_list,
    )


@router.get("/summary", response_model=HealthSummaryResponse)
async def get_health_summary(
    days_back: int = Query(default=30, ge=1, le=3650, description="Days of history"),
):
    start_time = datetime.now(timezone.utc) - timedelta(days=days_back)
    end_time = datetime.now(timezone.utc)

    steps_metric = settings.fulcra_steps_metric
    hr_metric = settings.fulcra_hr_metric
    sleep_metric = settings.fulcra_sleep_metric
    metrics = [m for m in [steps_metric, hr_metric, sleep_metric] if m]

    try:
        catalog = fetch_metrics_catalog()
        catalog_map = _metric_catalog_by_name(catalog)
        records = fetch_fulcra_metrics(start_time, end_time, metrics)
        workouts_raw = fetch_fulcra_workouts(start_time, end_time)
    except FulcraClientError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Fulcra API error: {e}")

    def resolve_value_key(metric_name: str) -> str | None:
        item = catalog_map.get(metric_name.lower()) if metric_name else None
        if item:
            return item.get("value_column") or item.get("value_key")
        return None

    steps_key = resolve_value_key(steps_metric)
    hr_key = resolve_value_key(hr_metric)
    sleep_key = resolve_value_key(sleep_metric)

    steps_series = None
    if steps_key:
        steps_daily = _aggregate_daily(records, steps_key, "sum")
        steps_series = _build_series(steps_metric, "count", steps_daily)

    hr_series = None
    if hr_key:
        hr_daily = _aggregate_daily(records, hr_key, "avg")
        hr_series = _build_series(hr_metric, "bpm", hr_daily)

    sleep_series = None
    if sleep_key:
        sleep_daily = _aggregate_daily(records, sleep_key, "sum")
        sleep_series = _build_series(sleep_metric, "hours", sleep_daily)

    workouts: list[WorkoutEntry] = []
    for w in workouts_raw:
        start = _parse_timestamp(w.get("start_time") or w.get("start"))
        end = _parse_timestamp(w.get("end_time") or w.get("end"))
        workout_type = w.get("workout_type") or w.get("type")
        duration = w.get("duration_minutes") or w.get("duration")
        energy = w.get("energy_burned") or w.get("calories")
        workouts.append(
            WorkoutEntry(
                start_time=start.isoformat() if start else "",
                end_time=end.isoformat() if end else "",
                workout_type=workout_type,
                duration_minutes=float(duration) if duration is not None else None,
                energy_burned=float(energy) if energy is not None else None,
            )
        )

    return HealthSummaryResponse(
        start=start_time.isoformat(),
        end=end_time.isoformat(),
        steps=steps_series,
        heart_rate=hr_series,
        sleep=sleep_series,
        workouts=workouts,
    )
