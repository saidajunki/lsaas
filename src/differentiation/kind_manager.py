"""Kind クラスタ管理: kind クラスタの作成・管理を行う。

Requirements: 6.1, 6.2, 6.3, 6.4, 6.5
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class KindClusterManager:
    """kind クラスタの作成・管理を行う。

    kind (Kubernetes in Docker) を使用してローカル K8s クラスタを
    管理する。クラスタの作成、削除、イメージロード、ヘルスチェック、
    マニフェスト適用をサポートする。
    """

    def __init__(self, cluster_name: str = "lsaas") -> None:
        self.cluster_name = cluster_name

    def cluster_exists(self) -> bool:
        """kind クラスタが存在するか確認する。"""
        try:
            result = subprocess.run(
                ["kind", "get", "clusters"],
                capture_output=True, text=True, timeout=30,
            )
            clusters = result.stdout.strip().split("\n")
            return self.cluster_name in clusters
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            logger.error("Failed to check cluster existence: %s", exc)
            return False

    def create_cluster(self) -> Dict[str, Any]:
        """kind クラスタを作成する。"""
        if self.cluster_exists():
            return {
                "success": True,
                "message": "Cluster '{}' already exists".format(self.cluster_name),
                "created": False,
            }

        try:
            result = subprocess.run(
                ["kind", "create", "cluster", "--name", self.cluster_name],
                capture_output=True, text=True, timeout=300,
            )
            if result.returncode != 0:
                return {
                    "success": False,
                    "error": result.stderr.strip(),
                }
            return {
                "success": True,
                "message": "Cluster '{}' created".format(self.cluster_name),
                "created": True,
            }
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            return {
                "success": False,
                "error": "Failed to create cluster: {}".format(exc),
            }

    def delete_cluster(self) -> Dict[str, Any]:
        """kind クラスタを削除する。"""
        if not self.cluster_exists():
            return {
                "success": True,
                "message": "Cluster '{}' does not exist".format(self.cluster_name),
            }

        try:
            result = subprocess.run(
                ["kind", "delete", "cluster", "--name", self.cluster_name],
                capture_output=True, text=True, timeout=120,
            )
            if result.returncode != 0:
                return {
                    "success": False,
                    "error": result.stderr.strip(),
                }
            return {
                "success": True,
                "message": "Cluster '{}' deleted".format(self.cluster_name),
            }
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            return {
                "success": False,
                "error": "Failed to delete cluster: {}".format(exc),
            }

    def load_image(self, image_name: str) -> Dict[str, Any]:
        """コンテナイメージを kind クラスタにロードする。"""
        if not self.cluster_exists():
            return {
                "success": False,
                "error": "Cluster '{}' does not exist".format(self.cluster_name),
            }

        try:
            result = subprocess.run(
                ["kind", "load", "docker-image", image_name,
                 "--name", self.cluster_name],
                capture_output=True, text=True, timeout=120,
            )
            if result.returncode != 0:
                return {
                    "success": False,
                    "error": result.stderr.strip(),
                }
            return {
                "success": True,
                "message": "Image '{}' loaded into cluster".format(image_name),
            }
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            return {
                "success": False,
                "error": "Failed to load image: {}".format(exc),
            }

    def health_check(self) -> Dict[str, Any]:
        """クラスタの健全性を確認する。"""
        if not self.cluster_exists():
            return {
                "healthy": False,
                "error": "Cluster '{}' does not exist".format(self.cluster_name),
            }

        try:
            result = subprocess.run(
                ["kubectl", "cluster-info",
                 "--context", "kind-{}".format(self.cluster_name)],
                capture_output=True, text=True, timeout=30,
            )
            return {
                "healthy": result.returncode == 0,
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.returncode != 0 else None,
            }
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            return {
                "healthy": False,
                "error": "Health check failed: {}".format(exc),
            }

    def apply_manifests(self, manifests: List[str]) -> Dict[str, Any]:
        """YAML マニフェスト文字列のリストをクラスタに適用する。"""
        if not self.cluster_exists():
            return {
                "success": False,
                "error": "Cluster '{}' does not exist".format(self.cluster_name),
            }

        results = []  # type: List[Dict[str, Any]]
        for i, manifest in enumerate(manifests):
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", suffix=".yaml", delete=True
                ) as f:
                    f.write(manifest)
                    f.flush()
                    result = subprocess.run(
                        ["kubectl", "apply", "-f", f.name,
                         "--context", "kind-{}".format(self.cluster_name)],
                        capture_output=True, text=True, timeout=30,
                    )
                    results.append({
                        "index": i,
                        "success": result.returncode == 0,
                        "output": result.stdout.strip(),
                        "error": result.stderr.strip() if result.returncode != 0 else None,
                    })
            except (subprocess.SubprocessError, FileNotFoundError) as exc:
                results.append({
                    "index": i,
                    "success": False,
                    "error": str(exc),
                })

        all_success = all(r["success"] for r in results)
        return {
            "success": all_success,
            "results": results,
        }
