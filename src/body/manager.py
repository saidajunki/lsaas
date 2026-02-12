"""Body Manager - Persistent structural layer.

Manages Kubernetes resource mutations and structural memory for Living Services.
Records before/after snapshots in Evolution History for every change.

For the PoC, supports a local fallback mode that uses in-memory dicts
instead of real K8s API calls.

Requirements: 3.1, 3.2, 3.3, 3.4, 3.5
"""

from __future__ import annotations

import copy
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.models import EvolutionEntry, StructuralState

logger = logging.getLogger(__name__)


class BodyManager:
    """Persistent structural layer. Manages K8s resource changes and structural memory.

    Supports two modes:
    - K8s mode: applies changes via the kubernetes client
    - Local fallback mode (use_local_fallback=True): in-memory state for testing

    On change failure, rolls back to the pre-change snapshot and reports
    the error to the Nervous System (via callback).
    """

    def __init__(
        self,
        k8s_client: Optional[Any] = None,
        namespace: str = "default",
        *,
        use_local_fallback: bool = False,
    ) -> None:
        self.k8s_client = k8s_client
        self.namespace = namespace
        self.use_local_fallback = use_local_fallback

        # In-memory stores for local fallback mode
        # service_name -> dict of resource state
        self._resources: Dict[str, Dict[str, Any]] = {}
        # service_name -> list of EvolutionEntry
        self._history: Dict[str, List[EvolutionEntry]] = {}
        # service_name -> metadata dict
        self._metadata: Dict[str, Dict[str, Any]] = {}

        # Callback for reporting failures to the Nervous System
        self._on_failure: Optional[Any] = None

    # ------------------------------------------------------------------
    # Callback registration
    # ------------------------------------------------------------------

    def on_failure(self, callback: Any) -> None:
        """Register a callback for change failures.

        The callback receives (living_service_name: str, detail: str).
        """
        self._on_failure = callback

    # ------------------------------------------------------------------
    # Local fallback: seed initial state
    # ------------------------------------------------------------------

    def set_initial_state(
        self,
        living_service_name: str,
        resources: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Seed the initial resource state for a Living Service (local fallback).

        Args:
            living_service_name: Name of the Living Service.
            resources: Initial K8s resource state dict.
            metadata: Optional metadata dict.
        """
        self._resources[living_service_name] = copy.deepcopy(resources)
        self._metadata[living_service_name] = copy.deepcopy(metadata or {})
        if living_service_name not in self._history:
            self._history[living_service_name] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def apply_change(self, proposal: Dict[str, Any]) -> Dict[str, Any]:
        """Apply a structural change based on an Evolution Proposal.

        Steps:
        1. Take a before-snapshot
        2. Apply the change
        3. Take an after-snapshot
        4. Record the change in history (EvolutionEntry with before/after + metadata)
        5. On failure, rollback to the before-snapshot state

        Args:
            proposal: Dict with at minimum:
                - living_service_name (str)
                - change_type (str)
                - evolution_level (int)
                - description (str)
                - estimated_energy_cost (float)
                - changes (list[dict]): each with resource_kind, field,
                  current_value, proposed_value
                - trigger (dict, optional): what triggered this change

        Returns:
            Dict with:
                - success (bool)
                - entry (dict): the EvolutionEntry recorded
                - error (str, optional): error message on failure
        """
        service_name = proposal.get("living_service_name", "unknown")

        # 1. Before snapshot
        before_state = await self.snapshot(service_name)

        try:
            # 2. Apply the change
            if self.use_local_fallback:
                self._apply_locally(service_name, proposal)
            else:
                await self._apply_via_k8s(service_name, proposal)

            # 3. After snapshot
            after_state = await self.snapshot(service_name)

            # 4. Record in history
            entry = self._record_history(
                service_name=service_name,
                proposal=proposal,
                before_snapshot=before_state,
                after_snapshot=after_state,
                result="success",
            )

            return {
                "success": True,
                "entry": entry.to_dict(),
            }

        except Exception as exc:
            error_msg = str(exc)
            logger.error(
                "Failed to apply change for '%s': %s — rolling back",
                service_name,
                error_msg,
            )

            # 5. Rollback to before-snapshot
            self._rollback(service_name, before_state)

            # Record the failed attempt in history
            after_state = await self.snapshot(service_name)
            entry = self._record_history(
                service_name=service_name,
                proposal=proposal,
                before_snapshot=before_state,
                after_snapshot=after_state,
                result="failed",
                error=error_msg,
            )

            # Report failure to Nervous System
            if self._on_failure:
                self._on_failure(service_name, error_msg)

            return {
                "success": False,
                "entry": entry.to_dict(),
                "error": error_msg,
            }


    async def get_structural_memory(
        self, living_service_name: str
    ) -> Dict[str, Any]:
        """Get the structural memory for a Living Service.

        Returns the current structural state plus metadata and recent history.

        Args:
            living_service_name: Name of the Living Service.

        Returns:
            Dict with:
                - resources: current resource state
                - metadata: change metadata
                - history_count: number of evolution entries
                - recent_changes: last 5 evolution entries
        """
        resources = self._resources.get(living_service_name, {})
        metadata = self._metadata.get(living_service_name, {})
        history = self._history.get(living_service_name, [])

        recent = [e.to_dict() for e in history[-5:]]

        return {
            "resources": copy.deepcopy(resources),
            "metadata": copy.deepcopy(metadata),
            "history_count": len(history),
            "recent_changes": recent,
        }

    async def snapshot(self, living_service_name: str) -> StructuralState:
        """Take a snapshot of the current structural state.

        Args:
            living_service_name: Name of the Living Service.

        Returns:
            A StructuralState object capturing the current resources,
            metadata, and timestamp.
        """
        resources = copy.deepcopy(
            self._resources.get(living_service_name, {})
        )
        metadata = copy.deepcopy(
            self._metadata.get(living_service_name, {})
        )
        now = datetime.now(timezone.utc).isoformat()

        return StructuralState(
            resources=resources,
            metadata=metadata,
            timestamp=now,
        )

    def get_history(
        self, living_service_name: str
    ) -> List[EvolutionEntry]:
        """Get the full evolution history for a Living Service.

        Args:
            living_service_name: Name of the Living Service.

        Returns:
            List of EvolutionEntry objects in chronological order.
        """
        return list(self._history.get(living_service_name, []))

    # ------------------------------------------------------------------
    # K8s resource creation for differentiation
    # ------------------------------------------------------------------

    async def create_resources(
        self,
        manifests: List[Dict[str, Any]],
        namespace: str = "default",
    ) -> Dict[str, Any]:
        """Create K8s resources from a list of manifests.

        Applies manifests in order. On failure, rolls back all
        previously created resources in reverse order.

        Args:
            manifests: List of K8s resource manifest dicts.
            namespace: Target namespace.

        Returns:
            Dict with success, created (list of resource refs), and
            optional error message.
        """
        created = []  # type: List[Dict[str, Any]]

        for manifest in manifests:
            kind = manifest.get("kind", "Unknown")
            name = manifest.get("metadata", {}).get("name", "unknown")
            ref = {"kind": kind, "name": name, "namespace": namespace}

            try:
                if self.use_local_fallback:
                    self._create_resource_locally(manifest, namespace)
                else:
                    await self._create_resource_via_k8s(manifest, namespace)
                created.append(ref)
            except Exception as exc:
                error_msg = "Failed to create {} '{}': {}".format(kind, name, exc)
                logger.error(
                    "%s — rolling back %d created resources", error_msg, len(created)
                )
                # Rollback in reverse order
                await self.cleanup_resources(created, namespace)
                return {
                    "success": False,
                    "created": [],
                    "error": error_msg,
                }

        return {
            "success": True,
            "created": created,
        }

    async def cleanup_resources(
        self,
        resources: List[Dict[str, Any]],
        namespace: str = "default",
    ) -> Dict[str, Any]:
        """Clean up previously created K8s resources (reverse order).

        Args:
            resources: List of resource refs (kind, name, namespace).
            namespace: Target namespace.

        Returns:
            Dict with success and list of cleaned resources.
        """
        cleaned = []  # type: List[Dict[str, Any]]
        errors = []  # type: List[str]

        for ref in reversed(resources):
            kind = ref.get("kind", "Unknown")
            name = ref.get("name", "unknown")
            ns = ref.get("namespace", namespace)

            try:
                if self.use_local_fallback:
                    self._delete_resource_locally(kind, name, ns)
                else:
                    await self._delete_resource_via_k8s(kind, name, ns)
                cleaned.append(ref)
            except Exception as exc:
                error_msg = "Failed to cleanup {} '{}': {}".format(kind, name, exc)
                logger.error(error_msg)
                errors.append(error_msg)

        return {
            "success": len(errors) == 0,
            "cleaned": cleaned,
            "errors": errors,
        }

    async def check_resource_status(
        self,
        name: str,
        namespace: str = "default",
    ) -> Dict[str, Any]:
        """Check the status of created resources for a Living Service.

        Args:
            name: Name of the Living Service.
            namespace: Target namespace.

        Returns:
            Dict with overall status, and per-resource details.
        """
        if self.use_local_fallback:
            return self._check_resource_status_locally(name, namespace)

        return await self._check_resource_status_via_k8s(name, namespace)

    # ------------------------------------------------------------------
    # Internal: local resource creation (in-memory)
    # ------------------------------------------------------------------

    def _create_resource_locally(
        self, manifest: Dict[str, Any], namespace: str
    ) -> None:
        """Create a resource in the local in-memory store."""
        kind = manifest.get("kind", "Unknown")
        name = manifest.get("metadata", {}).get("name", "unknown")
        key = "{}:{}:{}".format(namespace, kind, name)

        # Support simulated failures
        annotations = manifest.get("metadata", {}).get("annotations", {})
        if annotations.get("lsaas.io/simulate-failure") == "true":
            raise RuntimeError(
                "Simulated creation failure for {} '{}'".format(kind, name)
            )

        if "_created_resources" not in self.__dict__:
            self._created_resources = {}  # type: Dict[str, Dict[str, Any]]

        self._created_resources[key] = {
            "manifest": copy.deepcopy(manifest),
            "status": "Running",
            "namespace": namespace,
        }

    def _delete_resource_locally(
        self, kind: str, name: str, namespace: str
    ) -> None:
        """Delete a resource from the local in-memory store."""
        key = "{}:{}:{}".format(namespace, kind, name)
        if hasattr(self, "_created_resources"):
            self._created_resources.pop(key, None)

    def _check_resource_status_locally(
        self, name: str, namespace: str
    ) -> Dict[str, Any]:
        """Check resource status from local in-memory store."""
        if not hasattr(self, "_created_resources"):
            return {"status": "NotFound", "resources": []}

        resources = []
        all_running = True
        for key, data in self._created_resources.items():
            if key.startswith("{}:".format(namespace)):
                res_name = key.split(":", 2)[2]
                status = data.get("status", "Unknown")
                if status != "Running":
                    all_running = False
                resources.append({
                    "kind": key.split(":", 2)[1],
                    "name": res_name,
                    "status": status,
                })

        if not resources:
            return {"status": "NotFound", "resources": []}

        return {
            "status": "Running" if all_running else "Pending",
            "resources": resources,
        }

    async def _create_resource_via_k8s(
        self, manifest: Dict[str, Any], namespace: str
    ) -> None:
        """Create a resource via the Kubernetes API."""
        if self.k8s_client is None:
            self._create_resource_locally(manifest, namespace)
            return
        raise NotImplementedError("Real K8s resource creation not yet implemented")

    async def _delete_resource_via_k8s(
        self, kind: str, name: str, namespace: str
    ) -> None:
        """Delete a resource via the Kubernetes API."""
        if self.k8s_client is None:
            self._delete_resource_locally(kind, name, namespace)
            return
        raise NotImplementedError("Real K8s resource deletion not yet implemented")

    async def _check_resource_status_via_k8s(
        self, name: str, namespace: str
    ) -> Dict[str, Any]:
        """Check resource status via the Kubernetes API."""
        if self.k8s_client is None:
            return self._check_resource_status_locally(name, namespace)
        raise NotImplementedError("Real K8s status check not yet implemented")

    # ------------------------------------------------------------------
    # Internal: apply changes locally (in-memory)
    # ------------------------------------------------------------------

    def _apply_locally(
        self, service_name: str, proposal: Dict[str, Any]
    ) -> None:
        """Apply changes to the in-memory resource state.

        Raises:
            ValueError: If the service has no initial state set.
            RuntimeError: If a simulated failure is requested.
        """
        if service_name not in self._resources:
            self._resources[service_name] = {}

        changes = proposal.get("changes", [])
        for change in changes:
            field = change.get("field", "")
            proposed_value = change.get("proposed_value")

            # Support simulated failures for testing
            if proposed_value == "__SIMULATE_FAILURE__":
                raise RuntimeError(
                    "Simulated K8s API failure for field '{}'".format(field)
                )

            # Apply the change to the resource state using dot-notation
            self._set_nested_field(
                self._resources[service_name], field, proposed_value
            )

        # Update metadata
        self._metadata.setdefault(service_name, {})
        self._metadata[service_name]["last_change"] = (
            datetime.now(timezone.utc).isoformat()
        )
        self._metadata[service_name]["last_change_type"] = proposal.get(
            "change_type", "unknown"
        )

    # ------------------------------------------------------------------
    # Internal: apply changes via K8s API
    # ------------------------------------------------------------------

    async def _apply_via_k8s(
        self, service_name: str, proposal: Dict[str, Any]
    ) -> None:
        """Apply changes via the Kubernetes API client.

        For the PoC, this is a placeholder that delegates to local mode
        if no real k8s_client is available.
        """
        if self.k8s_client is None:
            self._apply_locally(service_name, proposal)
            return

        # Real K8s implementation would go here
        # For each change in proposal["changes"], patch the appropriate resource
        raise NotImplementedError(
            "Real K8s API integration is not yet implemented"
        )

    # ------------------------------------------------------------------
    # Internal: rollback
    # ------------------------------------------------------------------

    def _rollback(
        self, service_name: str, before_state: StructuralState
    ) -> None:
        """Rollback to a previous structural state.

        Args:
            service_name: Name of the Living Service.
            before_state: The StructuralState to restore.
        """
        self._resources[service_name] = copy.deepcopy(before_state.resources)
        self._metadata[service_name] = copy.deepcopy(before_state.metadata)
        logger.info("Rolled back '%s' to state at %s", service_name, before_state.timestamp)

    # ------------------------------------------------------------------
    # Internal: record history
    # ------------------------------------------------------------------

    def _record_history(
        self,
        service_name: str,
        proposal: Dict[str, Any],
        before_snapshot: StructuralState,
        after_snapshot: StructuralState,
        result: str,
        error: Optional[str] = None,
    ) -> EvolutionEntry:
        """Record a change in the evolution history.

        Creates an EvolutionEntry with before/after snapshots and metadata.

        Args:
            service_name: Name of the Living Service.
            proposal: The proposal that was applied.
            before_snapshot: State before the change.
            after_snapshot: State after the change (or after rollback).
            result: "success" or "failed".
            error: Optional error message.

        Returns:
            The created EvolutionEntry.
        """
        now = datetime.now(timezone.utc).isoformat()
        entry_id = "ev-{}".format(uuid.uuid4().hex[:8])

        trigger = proposal.get("trigger", {
            "type": "proposal",
            "detail": proposal.get("description", ""),
        })

        metadata_info = {
            "reason": proposal.get("description", ""),
            "trigger_metrics": trigger,
            "timestamp": now,
        }
        if error:
            metadata_info["error"] = error

        entry = EvolutionEntry(
            id=entry_id,
            timestamp=now,
            change_type=proposal.get("change_type", "unknown"),
            evolution_level=proposal.get("evolution_level", 1),
            proposal_ref=proposal.get("proposal_ref", entry_id),
            before_snapshot=before_snapshot.to_dict(),
            after_snapshot=after_snapshot.to_dict(),
            trigger=trigger,
            energy_cost=proposal.get("estimated_energy_cost", 0.0),
            result=result,
        )

        self._history.setdefault(service_name, [])
        self._history[service_name].append(entry)

        return entry

    # ------------------------------------------------------------------
    # Internal: helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _set_nested_field(
        data: Dict[str, Any], field_path: str, value: Any
    ) -> None:
        """Set a value in a nested dict using dot-notation path.

        Example: _set_nested_field(d, "spec.replicas", 5)
        sets d["spec"]["replicas"] = 5, creating intermediate dicts as needed.
        """
        parts = field_path.split(".")
        current = data
        for part in parts[:-1]:
            if part not in current or not isinstance(current[part], dict):
                current[part] = {}
            current = current[part]
        if parts:
            current[parts[-1]] = value
