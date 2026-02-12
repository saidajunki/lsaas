"""サンプルアプリケーション生成: 分化デモ用の FastAPI アプリを生成する。

Requirements: 8.1, 8.2, 8.3, 8.4
"""

from __future__ import annotations

import logging
import os
import subprocess
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class SampleAppGenerator:
    """分化デモ用のサンプルアプリケーションを生成する。

    FastAPI ベースのアプリケーションコード、Dockerfile を生成し、
    Docker イメージをビルドする。
    """

    def generate_app_code(
        self,
        purpose: str,
        endpoints: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """FastAPI アプリケーションコードを生成する。

        /health エンドポイントは必ず含まれる。
        追加のエンドポイントは endpoints パラメータで指定する。

        Args:
            purpose: サービスの目的（コメントに使用）。
            endpoints: 追加エンドポイントのリスト。

        Returns:
            Python ソースコード文字列。
        """
        if endpoints is None:
            endpoints = []

        lines = [
            '"""Living Service: {}"""'.format(purpose),
            "",
            "import os",
            "from fastapi import FastAPI",
            "from fastapi.responses import JSONResponse",
            "",
            'app = FastAPI(title="{}")'.format(purpose),
            "",
            "",
            '@app.get("/health")',
            "def health():",
            '    return {"status": "healthy", "service": "%s"}' % purpose,
            "",
        ]

        # Generate CRUD endpoints
        for ep in endpoints:
            path = ep.get("path", "/")
            method = ep.get("method", "GET").lower()

            # Skip /health since we already have it
            if path == "/health":
                continue

            func_name = self._path_to_func_name(path, method)
            decorator = "@app.{}('{}')".format(method, path)
            lines.append("")
            lines.append(decorator)
            lines.append("def {}():".format(func_name))
            lines.append(
                '    return {{"endpoint": "{}", "method": "{}"}}'.format(
                    path, method.upper()
                )
            )
            lines.append("")

        # Add main block
        lines.append("")
        lines.append('if __name__ == "__main__":')
        lines.append("    import uvicorn")
        lines.append(
            '    port = int(os.environ.get("PORT", "8080"))'
        )
        lines.append(
            '    uvicorn.run(app, host="0.0.0.0", port=port)'
        )
        lines.append("")

        return "\n".join(lines)

    def generate_dockerfile(self) -> str:
        """Dockerfile を生成する。"""
        return "\n".join([
            "FROM python:3.11-slim",
            "",
            "WORKDIR /app",
            "",
            "RUN pip install --no-cache-dir fastapi uvicorn",
            "",
            "COPY main.py .",
            "",
            "EXPOSE 8080",
            "",
            'ENV PORT=8080',
            "",
            'CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]',
            "",
        ])

    def build_image(
        self,
        app_dir: str,
        image_name: str,
    ) -> Dict[str, Any]:
        """Docker イメージをビルドする。

        Args:
            app_dir: アプリケーションコードのディレクトリ。
            image_name: ビルドするイメージ名。

        Returns:
            Dict with success and optional error.
        """
        try:
            result = subprocess.run(
                ["docker", "build", "-t", image_name, "."],
                capture_output=True, text=True, timeout=300,
                cwd=app_dir,
            )
            if result.returncode != 0:
                return {
                    "success": False,
                    "error": result.stderr.strip(),
                }
            return {
                "success": True,
                "image": image_name,
            }
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            return {
                "success": False,
                "error": "Docker build failed: {}".format(exc),
            }

    @staticmethod
    def _path_to_func_name(path: str, method: str) -> str:
        """Convert a URL path + method to a valid Python function name."""
        clean = path.strip("/").replace("/", "_").replace("{", "").replace("}", "")
        clean = clean.replace("-", "_")
        if not clean:
            clean = "root"
        return "{}_{}".format(method, clean)
