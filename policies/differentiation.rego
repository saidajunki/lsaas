# policies/differentiation.rego
# LSaaS Immune System - Differentiation Policy
#
# Evaluates DifferentiationPlan against:
# - Resource limits validity (CPU/memory upper and lower bounds)
# - Namespace constraints
# - Container image allowlist
# - Port range constraints
# - Cost envelope check
#
# Requirements: 5.1, 5.2, 5.3

package lsaas.differentiation

import rego.v1

# -----------------------------------------------------------------------
# Configuration defaults
# -----------------------------------------------------------------------

# Allowed namespaces for differentiation
default_allowed_namespaces := {"default", "lsaas-apps", "lsaas-system"}

# Allowed container image prefixes
default_allowed_image_prefixes := {
    "docker.io/",
    "ghcr.io/",
    "localhost:",
    "lsaas-",
    "python:",
    "node:",
    "nginx:",
}

# Port range constraints
min_port := 1024
max_port := 65535

# Resource limit bounds
max_cpu_millicores := 4000
max_memory_mi := 4096
min_cpu_millicores := 50
min_memory_mi := 32

# -----------------------------------------------------------------------
# Cost envelope check
# -----------------------------------------------------------------------

within_cost_envelope if {
    input.estimated_energy_cost + input.current_consumed <= input.total_budget
}

# -----------------------------------------------------------------------
# Decision: allow (all checks pass)
# -----------------------------------------------------------------------

default allow := false

allow if {
    count(violations) == 0
}

# -----------------------------------------------------------------------
# Decision: deny (any violation present)
# -----------------------------------------------------------------------

default deny := false

deny if {
    count(violations) > 0
}

# -----------------------------------------------------------------------
# Violation details
# -----------------------------------------------------------------------

# CPU request validation (parse millicores)
violations contains msg if {
    cpu_req := input.resource_limits.cpu_request
    endswith(cpu_req, "m")
    val := to_number(trim_suffix(cpu_req, "m"))
    val < min_cpu_millicores
    msg := sprintf("CPU request %s is below minimum %dm", [cpu_req, min_cpu_millicores])
}

violations contains msg if {
    cpu_lim := input.resource_limits.cpu_limit
    endswith(cpu_lim, "m")
    val := to_number(trim_suffix(cpu_lim, "m"))
    val > max_cpu_millicores
    msg := sprintf("CPU limit %s exceeds maximum %dm", [cpu_lim, max_cpu_millicores])
}

# Memory request validation (parse Mi)
violations contains msg if {
    mem_req := input.resource_limits.memory_request
    endswith(mem_req, "Mi")
    val := to_number(trim_suffix(mem_req, "Mi"))
    val < min_memory_mi
    msg := sprintf("Memory request %s is below minimum %dMi", [mem_req, min_memory_mi])
}

violations contains msg if {
    mem_lim := input.resource_limits.memory_limit
    endswith(mem_lim, "Mi")
    val := to_number(trim_suffix(mem_lim, "Mi"))
    val > max_memory_mi
    msg := sprintf("Memory limit %s exceeds maximum %dMi", [mem_lim, max_memory_mi])
}

# Namespace constraint
violations contains msg if {
    allowed := object.get(input, "allowed_namespaces", default_allowed_namespaces)
    not input.namespace in allowed
    msg := sprintf("Namespace '%s' is not in the allowed list", [input.namespace])
}

# Container image allowlist
violations contains msg if {
    image := input.container_image
    not image_allowed(image)
    msg := sprintf("Container image '%s' is not in the allowed image list", [image])
}

# Port range constraint
violations contains msg if {
    port := input.container_port
    port < min_port
    msg := sprintf("Container port %d is below minimum %d", [port, min_port])
}

violations contains msg if {
    port := input.container_port
    port > max_port
    msg := sprintf("Container port %d exceeds maximum %d", [port, max_port])
}

# Cost envelope violation
violations contains msg if {
    input.estimated_energy_cost >= 0
    input.current_consumed >= 0
    input.total_budget >= 0
    not within_cost_envelope
    msg := sprintf(
        "Cost envelope exceeded: estimated %.2f + consumed %.2f > budget %.2f",
        [input.estimated_energy_cost, input.current_consumed, input.total_budget],
    )
}

# -----------------------------------------------------------------------
# Helper: check if image matches any allowed prefix
# -----------------------------------------------------------------------

image_allowed(image) if {
    some prefix in default_allowed_image_prefixes
    startswith(image, prefix)
}
