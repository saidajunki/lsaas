#!/bin/bash
# LSaaS kind クラスタセットアップスクリプト
# kind クラスタの作成、CRD 登録、OPA/Prometheus デプロイを行う。
#
# Usage: ./scripts/setup_kind.sh [cluster_name]

set -euo pipefail

CLUSTER_NAME="${1:-lsaas}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "=== LSaaS kind クラスタセットアップ ==="
echo "Cluster: $CLUSTER_NAME"

# 1. kind クラスタ作成
if kind get clusters 2>/dev/null | grep -q "^${CLUSTER_NAME}$"; then
    echo "[INFO] Cluster '$CLUSTER_NAME' already exists. Skipping creation."
else
    echo "[INFO] Creating kind cluster '$CLUSTER_NAME'..."
    kind create cluster --name "$CLUSTER_NAME"
    echo "[OK] Cluster created."
fi

# kubectl コンテキスト設定
kubectl cluster-info --context "kind-${CLUSTER_NAME}"

# 2. CRD 登録
if [ -d "$PROJECT_DIR/manifests/crds" ]; then
    echo "[INFO] Applying CRDs..."
    kubectl apply -f "$PROJECT_DIR/manifests/crds/" --context "kind-${CLUSTER_NAME}"
    echo "[OK] CRDs applied."
else
    echo "[WARN] No CRD manifests found at manifests/crds/. Skipping."
fi

# 3. lsaas-system namespace 作成
kubectl create namespace lsaas-system --context "kind-${CLUSTER_NAME}" 2>/dev/null || true

# 4. OPA デプロイ（簡易版）
echo "[INFO] Deploying OPA..."
kubectl apply --context "kind-${CLUSTER_NAME}" -f - <<EOF
apiVersion: apps/v1
kind: Deployment
metadata:
  name: opa
  namespace: lsaas-system
spec:
  replicas: 1
  selector:
    matchLabels:
      app: opa
  template:
    metadata:
      labels:
        app: opa
    spec:
      containers:
      - name: opa
        image: openpolicyagent/opa:latest
        args: ["run", "--server", "--addr", "0.0.0.0:8181"]
        ports:
        - containerPort: 8181
---
apiVersion: v1
kind: Service
metadata:
  name: opa
  namespace: lsaas-system
spec:
  selector:
    app: opa
  ports:
  - port: 8181
    targetPort: 8181
EOF
echo "[OK] OPA deployed."

# 5. Prometheus デプロイ（簡易版）
echo "[INFO] Deploying Prometheus..."
kubectl apply --context "kind-${CLUSTER_NAME}" -f - <<EOF
apiVersion: v1
kind: ConfigMap
metadata:
  name: prometheus-config
  namespace: lsaas-system
data:
  prometheus.yml: |
    global:
      scrape_interval: 15s
    scrape_configs:
      - job_name: 'living-services'
        kubernetes_sd_configs:
          - role: pod
        relabel_configs:
          - source_labels: [__meta_kubernetes_pod_annotation_prometheus_io_scrape]
            action: keep
            regex: true
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: prometheus
  namespace: lsaas-system
spec:
  replicas: 1
  selector:
    matchLabels:
      app: prometheus
  template:
    metadata:
      labels:
        app: prometheus
    spec:
      containers:
      - name: prometheus
        image: prom/prometheus:latest
        args: ["--config.file=/etc/prometheus/prometheus.yml"]
        ports:
        - containerPort: 9090
        volumeMounts:
        - name: config
          mountPath: /etc/prometheus
      volumes:
      - name: config
        configMap:
          name: prometheus-config
---
apiVersion: v1
kind: Service
metadata:
  name: prometheus
  namespace: lsaas-system
spec:
  selector:
    app: prometheus
  ports:
  - port: 9090
    targetPort: 9090
EOF
echo "[OK] Prometheus deployed."

echo ""
echo "=== セットアップ完了 ==="
echo "kubectl context: kind-${CLUSTER_NAME}"
echo "OPA: kubectl port-forward -n lsaas-system svc/opa 8181:8181"
echo "Prometheus: kubectl port-forward -n lsaas-system svc/prometheus 9090:9090"
