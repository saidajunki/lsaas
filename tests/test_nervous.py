"""Property-based and unit tests for the Nervous System (observation layer).

**Validates: Requirements 4.4**

Property 6: 閾値超過アラート
  For any metric value and threshold combination, if the metric exceeds
  the threshold an alert is generated; if at or below, no alert is generated.
"""

from __future__ import annotations

import asyncio

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.nervous.collector import (
    AlertEvent,
    NervousSystem,
    DEFAULT_THRESHOLDS,
    CRITICAL_MULTIPLIER,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(coro):
    """Run an async coroutine synchronously."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _nervous(thresholds=None):
    """Create a NervousSystem in local fallback mode."""
    return NervousSystem(thresholds=thresholds, use_local_fallback=True)


# Hypothesis strategies
metric_name_strategy = st.sampled_from(sorted(DEFAULT_THRESHOLDS.keys()))

positive_float = st.floats(
    min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False
)

non_negative_float = st.floats(
    min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False
)

threshold_float = st.floats(
    min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False
)


# ---------------------------------------------------------------------------
# Property 6: 閾値超過アラート
# For any metric value and threshold combination:
#   - metric > threshold → alert generated
#   - metric <= threshold → no alert generated
# **Validates: Requirements 4.4**
# ---------------------------------------------------------------------------

class TestProperty6ThresholdAlerts:
    """Property 6: 閾値超過アラート"""

    @given(
        metric_name=metric_name_strategy,
        threshold=threshold_float,
        excess=positive_float,
    )
    @settings(max_examples=200)
    def test_metric_above_threshold_generates_alert(
        self, metric_name, threshold, excess
    ):
        """**Validates: Requirements 4.4**

        When a metric value exceeds its threshold, an AlertEvent is generated
        with the correct metric_name, current_value, threshold, and a valid
        severity ("warning" or "critical").
        """
        value = threshold + excess  # strictly above threshold
        ns = _nervous(thresholds={metric_name: threshold})

        metrics = {metric_name: value}
        alerts = _run(ns.check_thresholds(metrics))

        # Exactly one alert for the one metric that exceeded
        assert len(alerts) == 1
        alert = alerts[0]
        assert alert.metric_name == metric_name
        assert alert.current_value == value
        assert alert.threshold == threshold
        assert alert.severity in ("warning", "critical")
        assert alert.timestamp  # non-empty

    @given(
        metric_name=metric_name_strategy,
        threshold=threshold_float,
    )
    @settings(max_examples=200)
    def test_metric_at_threshold_no_alert(self, metric_name, threshold):
        """**Validates: Requirements 4.4**

        When a metric value equals its threshold exactly, no alert is generated.
        The condition is strictly greater-than, not greater-than-or-equal.
        """
        ns = _nervous(thresholds={metric_name: threshold})

        metrics = {metric_name: threshold}  # exactly at threshold
        alerts = _run(ns.check_thresholds(metrics))

        assert len(alerts) == 0

    @given(
        metric_name=metric_name_strategy,
        threshold=threshold_float,
        deficit=non_negative_float,
    )
    @settings(max_examples=200)
    def test_metric_below_threshold_no_alert(
        self, metric_name, threshold, deficit
    ):
        """**Validates: Requirements 4.4**

        When a metric value is below its threshold, no alert is generated.
        """
        value = max(0.0, threshold - deficit)  # at or below threshold
        assume(value <= threshold)

        ns = _nervous(thresholds={metric_name: threshold})

        metrics = {metric_name: value}
        alerts = _run(ns.check_thresholds(metrics))

        assert len(alerts) == 0

    @given(
        metric_name=metric_name_strategy,
        threshold=threshold_float,
        excess=positive_float,
    )
    @settings(max_examples=100)
    def test_severity_warning_when_below_critical_multiplier(
        self, metric_name, threshold, excess
    ):
        """**Validates: Requirements 4.4**

        When metric > threshold but <= threshold * CRITICAL_MULTIPLIER,
        severity is "warning".
        """
        # Value between threshold and threshold * CRITICAL_MULTIPLIER
        max_warning = threshold * CRITICAL_MULTIPLIER
        value = threshold + min(excess, max_warning - threshold)
        assume(value > threshold)
        assume(value <= max_warning)

        ns = _nervous(thresholds={metric_name: threshold})
        metrics = {metric_name: value}
        alerts = _run(ns.check_thresholds(metrics))

        assert len(alerts) == 1
        assert alerts[0].severity == "warning"

    @given(
        metric_name=metric_name_strategy,
        threshold=threshold_float,
        extra=positive_float,
    )
    @settings(max_examples=100)
    def test_severity_critical_when_above_critical_multiplier(
        self, metric_name, threshold, extra
    ):
        """**Validates: Requirements 4.4**

        When metric > threshold * CRITICAL_MULTIPLIER, severity is "critical".
        """
        value = threshold * CRITICAL_MULTIPLIER + extra
        assume(value > threshold * CRITICAL_MULTIPLIER)

        ns = _nervous(thresholds={metric_name: threshold})
        metrics = {metric_name: value}
        alerts = _run(ns.check_thresholds(metrics))

        assert len(alerts) == 1
        assert alerts[0].severity == "critical"

    @given(
        data=st.fixed_dictionaries({
            name: st.floats(
                min_value=0.0, max_value=1e6,
                allow_nan=False, allow_infinity=False,
            )
            for name in sorted(DEFAULT_THRESHOLDS.keys())
        })
    )
    @settings(max_examples=100)
    def test_multiple_metrics_only_exceeding_ones_alert(self, data):
        """**Validates: Requirements 4.4**

        When multiple metrics are provided, only those exceeding their
        respective thresholds generate alerts.
        """
        ns = _nervous()  # uses DEFAULT_THRESHOLDS
        alerts = _run(ns.check_thresholds(data))

        alerted_names = {a.metric_name for a in alerts}

        for metric_name, value in data.items():
            threshold = DEFAULT_THRESHOLDS[metric_name]
            if value > threshold:
                assert metric_name in alerted_names, (
                    f"{metric_name}={value} > {threshold} but no alert"
                )
            else:
                assert metric_name not in alerted_names, (
                    f"{metric_name}={value} <= {threshold} but got alert"
                )


# ---------------------------------------------------------------------------
# Unit tests for NervousSystem
# ---------------------------------------------------------------------------

class TestNervousSystemUnit:
    """Unit tests for NervousSystem edge cases."""

    def test_collect_metrics_local_fallback(self):
        """Local fallback returns injected metrics."""
        ns = _nervous()
        ns.set_local_metrics("svc", {
            "cpu_percent": 75.0,
            "memory_percent": 60.0,
        })
        metrics = _run(ns.collect_metrics("svc"))

        assert metrics["cpu_percent"] == 75.0
        assert metrics["memory_percent"] == 60.0
        # Unset metrics default to 0.0
        assert metrics["error_rate_percent"] == 0.0

    def test_collect_metrics_unknown_service_returns_zeros(self):
        """Collecting metrics for an unknown service returns all zeros."""
        ns = _nervous()
        metrics = _run(ns.collect_metrics("nonexistent"))

        for name in DEFAULT_THRESHOLDS:
            assert metrics[name] == 0.0

    def test_empty_metrics_no_alerts(self):
        """Empty metrics dict produces no alerts."""
        ns = _nervous()
        alerts = _run(ns.check_thresholds({}))
        assert alerts == []

    def test_report_component_status_stores(self):
        """report_component_status stores the status."""
        ns = _nervous()
        _run(ns.report_component_status("brain", "Healthy", "All good"))

        status = ns.get_component_status("brain")
        assert status is not None
        assert status["status"] == "Healthy"
        assert status["detail"] == "All good"
        assert "last_updated" in status

    def test_report_degraded_triggers_callback(self):
        """When a component is marked Degraded, the callback fires."""
        ns = _nervous()
        callback_calls = []
        ns.on_component_degraded(
            lambda comp, detail: callback_calls.append((comp, detail))
        )

        _run(ns.report_component_status("brain", "Degraded", "LLM timeout"))

        assert len(callback_calls) == 1
        assert callback_calls[0] == ("brain", "LLM timeout")

    def test_report_healthy_does_not_trigger_callback(self):
        """Healthy status does not trigger the degraded callback."""
        ns = _nervous()
        callback_calls = []
        ns.on_component_degraded(
            lambda comp, detail: callback_calls.append((comp, detail))
        )

        _run(ns.report_component_status("brain", "Healthy", "OK"))

        assert len(callback_calls) == 0

    def test_custom_thresholds_override_defaults(self):
        """Custom thresholds override the defaults."""
        ns = _nervous(thresholds={"cpu_percent": 50.0})
        assert ns.thresholds["cpu_percent"] == 50.0
        # Other defaults remain
        assert ns.thresholds["memory_percent"] == DEFAULT_THRESHOLDS["memory_percent"]

    def test_alert_event_to_dict(self):
        """AlertEvent.to_dict() returns all fields."""
        alert = AlertEvent(
            metric_name="cpu_percent",
            current_value=90.0,
            threshold=80.0,
            severity="warning",
            timestamp="2024-01-01T00:00:00Z",
        )
        d = alert.to_dict()
        assert d["metric_name"] == "cpu_percent"
        assert d["current_value"] == 90.0
        assert d["threshold"] == 80.0
        assert d["severity"] == "warning"

    def test_alert_event_equality(self):
        """Two AlertEvents with same fields are equal."""
        a = AlertEvent("cpu", 90.0, 80.0, "warning", "2024-01-01T00:00:00Z")
        b = AlertEvent("cpu", 90.0, 80.0, "warning", "2024-01-01T00:00:00Z")
        assert a == b

    def test_get_all_component_statuses(self):
        """get_all_component_statuses returns all reported statuses."""
        ns = _nervous()
        _run(ns.report_component_status("brain", "Healthy"))
        _run(ns.report_component_status("body", "Degraded", "K8s error"))

        statuses = ns.get_all_component_statuses()
        assert "brain" in statuses
        assert "body" in statuses
        assert statuses["body"]["status"] == "Degraded"

    def test_prometheus_connection_failure_marks_degraded(self):
        """When Prometheus is unreachable, component is marked Degraded."""
        ns = NervousSystem(
            prometheus_url="http://localhost:99999",
            use_local_fallback=False,
        )
        metrics = _run(ns.collect_metrics("svc"))

        # Should return zeros (safe default)
        assert all(v == 0.0 for v in metrics.values())

        # Component should be marked degraded
        status = ns.get_component_status("nervous_system")
        assert status is not None
        assert status["status"] == "Degraded"
