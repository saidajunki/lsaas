"""Nervous System - Distributed observation layer.

Collects metrics from Prometheus (or local fallback) and generates alerts
when thresholds are exceeded. Reports component health status.

For the PoC, supports a local fallback mode that accepts metrics directly
(no running Prometheus required).

Requirements: 4.1, 4.2, 4.3, 4.4, 4.5
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from src.models import ServicePhase

logger = logging.getLogger(__name__)


class AlertEvent:
    """An alert generated when a metric exceeds its threshold.

    Attributes:
        metric_name: Name of the metric (e.g. "cpu_percent").
        current_value: The observed metric value.
        threshold: The threshold that was exceeded.
        severity: "warning" or "critical".
        timestamp: ISO 8601 timestamp of the alert.
    """

    def __init__(
        self,
        metric_name: str,
        current_value: float,
        threshold: float,
        severity: str,
        timestamp: str,
    ) -> None:
        self.metric_name = metric_name
        self.current_value = current_value
        self.threshold = threshold
        self.severity = severity
        self.timestamp = timestamp

    def to_dict(self) -> dict:
        return {
            "metric_name": self.metric_name,
            "current_value": self.current_value,
            "threshold": self.threshold,
            "severity": self.severity,
            "timestamp": self.timestamp,
        }

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, AlertEvent):
            return NotImplemented
        return self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return (
            f"AlertEvent(metric_name={self.metric_name!r}, "
            f"current_value={self.current_value}, "
            f"threshold={self.threshold}, "
            f"severity={self.severity!r})"
        )


# ---------------------------------------------------------------------------
# Default thresholds (mirrors the CRD spec.nervous.alertThresholds)
# ---------------------------------------------------------------------------

DEFAULT_THRESHOLDS = {
    "cpu_percent": 80.0,
    "memory_percent": 85.0,
    "error_rate_percent": 5.0,
    "latency_p99_ms": 500.0,
    "evolution_count": 50.0,
}

# Severity escalation: if a metric exceeds this multiplier of its threshold,
# severity is "critical" instead of "warning".
CRITICAL_MULTIPLIER = 1.5

# Prometheus query templates for each metric
PROM_QUERIES = {
    "cpu_percent": 'avg(rate(container_cpu_usage_seconds_total{{pod=~"{service}.*"}}[5m])) * 100',
    "memory_percent": 'avg(container_memory_working_set_bytes{{pod=~"{service}.*"}}) / avg(machine_memory_bytes) * 100',
    "error_rate_percent": 'sum(rate(http_requests_total{{pod=~"{service}.*",code=~"5.."}}[5m])) / sum(rate(http_requests_total{{pod=~"{service}.*"}}[5m])) * 100',
    "latency_p99_ms": 'histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket{{pod=~"{service}.*"}}[5m])) by (le)) * 1000',
    "evolution_count": 'lsaas_evolution_total{{service="{service}"}}',
}


class NervousSystem:
    """Distributed observation layer that collects metrics and generates alerts.

    Supports two modes:
    - Prometheus mode: queries a running Prometheus instance via HTTP API
    - Local fallback mode: accepts metrics directly (for testing / PoC)

    When a component doesn't respond, it is marked as Degraded and the
    Meta Controller is notified.
    """

    def __init__(
        self,
        prometheus_url: str = "http://localhost:9090",
        thresholds: Optional[Dict[str, float]] = None,
        *,
        use_local_fallback: bool = False,
    ) -> None:
        self.prometheus_url = prometheus_url.rstrip("/")
        self.thresholds = dict(DEFAULT_THRESHOLDS)
        if thresholds:
            self.thresholds.update(thresholds)
        self.use_local_fallback = use_local_fallback

        # In-memory component status registry (for PoC)
        self._component_statuses: Dict[str, Dict[str, Any]] = {}

        # Local metrics store (for fallback mode)
        self._local_metrics: Dict[str, Dict[str, float]] = {}

        # Callbacks for Meta Controller notifications
        self._on_component_degraded: Optional[Any] = None

    # ------------------------------------------------------------------
    # Local fallback: inject metrics directly
    # ------------------------------------------------------------------

    def set_local_metrics(
        self, living_service_name: str, metrics: Dict[str, float]
    ) -> None:
        """Inject metrics directly for local fallback mode.

        Args:
            living_service_name: Name of the Living Service.
            metrics: Dict of metric_name -> value.
        """
        self._local_metrics[living_service_name] = dict(metrics)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def collect_metrics(self, living_service_name: str) -> Dict[str, float]:
        """Collect metrics for a Living Service.

        In local fallback mode, returns previously injected metrics.
        In Prometheus mode, queries the Prometheus HTTP API.

        Args:
            living_service_name: Name of the Living Service.

        Returns:
            Dict mapping metric names to their current values.
            Missing metrics default to 0.0.
        """
        if self.use_local_fallback:
            return self._collect_local(living_service_name)
        return await self._collect_from_prometheus(living_service_name)

    async def check_thresholds(self, metrics: Dict[str, float]) -> List[AlertEvent]:
        """Compare metrics against thresholds and generate alerts.

        For each metric that exceeds its threshold, an AlertEvent is created.
        Metrics at or below their threshold produce no alert.

        Severity is determined by how far the metric exceeds the threshold:
        - > threshold * CRITICAL_MULTIPLIER → "critical"
        - > threshold (but <= threshold * CRITICAL_MULTIPLIER) → "warning"

        Args:
            metrics: Dict of metric_name -> current value.

        Returns:
            List of AlertEvent objects for metrics exceeding thresholds.
        """
        now = datetime.now(timezone.utc).isoformat()
        alerts: List[AlertEvent] = []

        for metric_name, threshold in self.thresholds.items():
            value = metrics.get(metric_name)
            if value is None:
                continue

            if value > threshold:
                severity = (
                    "critical"
                    if value > threshold * CRITICAL_MULTIPLIER
                    else "warning"
                )
                alerts.append(AlertEvent(
                    metric_name=metric_name,
                    current_value=value,
                    threshold=threshold,
                    severity=severity,
                    timestamp=now,
                ))

        return alerts

    async def report_component_status(
        self, component: str, status: str, detail: str = ""
    ) -> None:
        """Report a component's health status.

        When a component is marked as Degraded, the Meta Controller is
        notified (via callback if registered).

        Args:
            component: Component name (e.g. "brain", "body", "immune").
            status: Status string (e.g. "Healthy", "Degraded").
            detail: Optional detail message.
        """
        now = datetime.now(timezone.utc).isoformat()
        self._component_statuses[component] = {
            "status": status,
            "detail": detail,
            "last_updated": now,
        }
        logger.info(
            "Component %s status: %s (%s)", component, status, detail
        )

        if status == ServicePhase.DEGRADED.value and self._on_component_degraded:
            self._on_component_degraded(component, detail)

    def get_component_status(self, component: str) -> Optional[Dict[str, Any]]:
        """Get the last reported status for a component.

        Args:
            component: Component name.

        Returns:
            Status dict or None if no status has been reported.
        """
        return self._component_statuses.get(component)

    def get_all_component_statuses(self) -> Dict[str, Dict[str, Any]]:
        """Get all component statuses.

        Returns:
            Dict mapping component names to their status dicts.
        """
        return dict(self._component_statuses)

    def on_component_degraded(self, callback: Any) -> None:
        """Register a callback for when a component becomes Degraded.

        The callback receives (component_name: str, detail: str).
        """
        self._on_component_degraded = callback

    # ------------------------------------------------------------------
    # Internal: local fallback
    # ------------------------------------------------------------------

    def _collect_local(self, living_service_name: str) -> Dict[str, float]:
        """Return locally injected metrics, defaulting missing ones to 0.0."""
        stored = self._local_metrics.get(living_service_name, {})
        result: Dict[str, float] = {}
        for metric_name in self.thresholds:
            result[metric_name] = stored.get(metric_name, 0.0)
        return result

    # ------------------------------------------------------------------
    # Internal: Prometheus HTTP API
    # ------------------------------------------------------------------

    async def _collect_from_prometheus(
        self, living_service_name: str
    ) -> Dict[str, float]:
        """Query Prometheus for each metric.

        On connection failure, marks the Nervous System component as Degraded
        and returns empty metrics (safe default).
        """
        metrics: Dict[str, float] = {}
        url = f"{self.prometheus_url}/api/v1/query"

        failed_count = 0
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                for metric_name, query_template in PROM_QUERIES.items():
                    query = query_template.format(service=living_service_name)
                    try:
                        resp = await client.get(url, params={"query": query})
                        resp.raise_for_status()
                        data = resp.json()
                        value = self._extract_prometheus_value(data)
                        metrics[metric_name] = value
                    except Exception as exc:
                        logger.warning(
                            "Failed to query metric %s: %s", metric_name, exc
                        )
                        metrics[metric_name] = 0.0
                        failed_count += 1
        except (httpx.ConnectError, httpx.HTTPError, Exception) as exc:
            logger.error("Prometheus connection failed: %s", exc)
            failed_count = len(PROM_QUERIES)
            for metric_name in PROM_QUERIES:
                metrics.setdefault(metric_name, 0.0)

        # If all queries failed, mark component as Degraded
        if failed_count >= len(PROM_QUERIES):
            await self.report_component_status(
                "nervous_system",
                ServicePhase.DEGRADED.value,
                "Prometheus 接続失敗: 全メトリクスの取得に失敗",
            )

        return metrics

    @staticmethod
    def _extract_prometheus_value(response_data: dict) -> float:
        """Extract a scalar value from a Prometheus query response.

        Handles both 'vector' and 'scalar' result types.
        Returns 0.0 if no data is available.
        """
        try:
            result = response_data.get("data", {}).get("result", [])
            if not result:
                return 0.0
            # For vector results, take the first result's value
            if isinstance(result, list) and len(result) > 0:
                value_pair = result[0].get("value", [0, "0"])
                return float(value_pair[1])
            return 0.0
        except (IndexError, KeyError, ValueError, TypeError):
            return 0.0
