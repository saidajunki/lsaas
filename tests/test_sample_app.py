"""Tests for SampleAppGenerator.

Requirements: 8.1, 8.2, 8.3, 8.4
"""

from __future__ import annotations

import pytest

from src.differentiation.sample_app import SampleAppGenerator


@pytest.fixture
def gen():
    return SampleAppGenerator()


def test_generate_app_code_has_health_endpoint(gen):
    code = gen.generate_app_code("テストサービス")
    assert "/health" in code
    assert "def health" in code


def test_generate_app_code_includes_purpose(gen):
    code = gen.generate_app_code("ユーザー認証API")
    assert "ユーザー認証API" in code


def test_generate_app_code_with_endpoints(gen):
    endpoints = [
        {"path": "/api/items", "method": "GET"},
        {"path": "/api/items", "method": "POST"},
    ]
    code = gen.generate_app_code("CRUD API", endpoints)
    assert "/api/items" in code
    assert "get_api_items" in code
    assert "post_api_items" in code


def test_generate_app_code_has_main_block(gen):
    code = gen.generate_app_code("テスト")
    assert 'if __name__ == "__main__"' in code
    assert "uvicorn" in code


def test_generate_dockerfile(gen):
    dockerfile = gen.generate_dockerfile()
    assert "FROM python:3.11-slim" in dockerfile
    assert "fastapi" in dockerfile
    assert "EXPOSE 8080" in dockerfile


def test_generate_app_code_no_duplicate_health(gen):
    """If endpoints include /health, it should not be duplicated."""
    endpoints = [{"path": "/health", "method": "GET"}]
    code = gen.generate_app_code("テスト", endpoints)
    assert code.count("def health") == 1


def test_path_to_func_name(gen):
    assert gen._path_to_func_name("/api/items/{id}", "get") == "get_api_items_id"
    assert gen._path_to_func_name("/", "get") == "get_root"
    assert gen._path_to_func_name("/api/auth/login", "post") == "post_api_auth_login"
