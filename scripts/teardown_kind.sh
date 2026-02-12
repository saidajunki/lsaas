#!/bin/bash
# LSaaS kind クラスタ削除スクリプト
#
# Usage: ./scripts/teardown_kind.sh [cluster_name]

set -euo pipefail

CLUSTER_NAME="${1:-lsaas}"

echo "=== LSaaS kind クラスタ削除 ==="
echo "Cluster: $CLUSTER_NAME"

if kind get clusters 2>/dev/null | grep -q "^${CLUSTER_NAME}$"; then
    echo "[INFO] Deleting kind cluster '$CLUSTER_NAME'..."
    kind delete cluster --name "$CLUSTER_NAME"
    echo "[OK] Cluster deleted."
else
    echo "[INFO] Cluster '$CLUSTER_NAME' does not exist. Nothing to do."
fi

echo "=== 削除完了 ==="
