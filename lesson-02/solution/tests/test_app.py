import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import Settings, create_app


SETTINGS = Settings("test-secret-do-not-log", "https://provider.test/openai/v1", "test-model")


def client_for(handler):
    return TestClient(create_app(SETTINGS, httpx.MockTransport(handler)))


def test_ask_forwards_openai_request_and_returns_only_answer():
    query = "Почему трава зелёная?\nОтветь кратко."
    def provider(request):
        assert str(request.url) == "https://provider.test/openai/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-secret-do-not-log"
        assert json.loads(request.content) == {
            "model": "test-model", "messages": [{"role": "user", "content": query}],
            "stream": False,
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": "Из-за хлорофилла."}}]})
    with client_for(provider) as client:
        response = client.post("/ask", json={"query": query})
        assert response.status_code == 200
        assert response.json() == {"answer": "Из-за хлорофилла."}


@pytest.mark.parametrize("body", [{}, {"query": ""}, {"query": "  \n"},
    {"query": None}, {"query": 42}, {"query": ["hi"]},
    {"query": "x" * 20_001}, {"query": "hi", "model": "other"}])
def test_invalid_query_does_not_call_provider(body):
    def provider(request):
        pytest.fail("Invalid input must not reach the provider")
    with client_for(provider) as client:
        assert client.post("/ask", json=body).status_code == 422


def test_routes_and_bad_json():
    with client_for(lambda request: pytest.fail("Unexpected provider call")) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/ask").status_code == 405
        assert client.post("/ask", content="{", headers={"content-type": "application/json"}).status_code == 422


@pytest.mark.parametrize("status", [301, 400, 401, 403, 404, 500, 503])
def test_upstream_errors_are_sanitized(status):
    with client_for(lambda request: httpx.Response(status, text=SETTINGS.api_key)) as client:
        response = client.post("/ask", json={"query": "hello"})
        assert response.status_code == 502
        assert SETTINGS.api_key not in response.text


def test_rate_limit_has_retry_after():
    with client_for(lambda request: httpx.Response(429, headers={"Retry-After": "12"})) as client:
        response = client.post("/ask", json={"query": "hello"})
        assert response.status_code == 429
        assert response.headers["retry-after"] == "12"


@pytest.mark.parametrize("exception,status", [(httpx.ReadTimeout("timeout"), 504),
    (httpx.ConnectError("connection failed"), 502)])
def test_network_failures(exception, status):
    def provider(request):
        raise exception
    with client_for(provider) as client:
        assert client.post("/ask", json={"query": "hello"}).status_code == status


@pytest.mark.parametrize("payload", [{}, {"choices": []},
    {"choices": [{"message": {"content": None}}]},
    {"choices": [{"message": {"content": " "}}]},
    {"choices": [{"message": {"content": ["not plain text"]}}]}])
def test_invalid_provider_payload(payload):
    with client_for(lambda request: httpx.Response(200, json=payload)) as client:
        assert client.post("/ask", json={"query": "hello"}).status_code == 502


def test_provider_returns_non_json():
    with client_for(lambda request: httpx.Response(200, text="not json")) as client:
        assert client.post("/ask", json={"query": "hello"}).status_code == 502


def test_settings_from_environment(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    monkeypatch.setenv("BASE_URL", "https://api.groq.com/openai/v1/")
    monkeypatch.setenv("MODEL", "openai/gpt-oss-20b")
    settings = Settings.from_env()
    assert settings.base_url == "https://api.groq.com/openai/v1"
    assert settings.model == "openai/gpt-oss-20b"
    assert "secret" not in repr(settings)


@pytest.mark.parametrize("name,value", [("API_KEY", ""), ("API_KEY", "..."),
    ("API_KEY", "abc\ndef"), ("MODEL", " "), ("BASE_URL", "ftp://provider.test"),
    ("BASE_URL", "https://user:password@provider.test"),
    ("BASE_URL", "https://provider.test?key=secret")])
def test_invalid_settings_fail_at_startup(monkeypatch, name, value):
    monkeypatch.setenv("API_KEY", "secret")
    monkeypatch.setenv("BASE_URL", "https://provider.test/v1")
    monkeypatch.setenv("MODEL", "test-model")
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError):
        with TestClient(create_app()):
            pass
