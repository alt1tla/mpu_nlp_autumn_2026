"""Proxy user questions to an OpenAI-compatible Chat Completions API."""

import os
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    base_url: str
    model: str

    @classmethod
    def from_env(cls):
        names = ("API_KEY", "BASE_URL", "MODEL")
        values = {name: os.environ.get(name, "").strip() for name in names}
        missing = [name for name, value in values.items() if not value or value == "..."]
        if missing:
            raise RuntimeError("Set required environment variables: " + ", ".join(missing))
        url = urlsplit(values["BASE_URL"])
        if (url.scheme not in {"http", "https"} or not url.netloc
                or url.username or url.password or url.query or url.fragment):
            raise RuntimeError("BASE_URL must be an HTTP(S) API URL without credentials or query")
        if any(c in values["API_KEY"] for c in ("\r", "\n")):
            raise RuntimeError("API_KEY must be a single line")
        return cls(values["API_KEY"], values["BASE_URL"].rstrip("/"), values["MODEL"])


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(strict=True, min_length=1, max_length=20_000)

    @field_validator("query")
    @classmethod
    def reject_blank(cls, value):
        if not value.strip():
            raise ValueError("query must contain non-whitespace characters")
        return value


class AskResponse(BaseModel):
    answer: str


def create_app(settings: Settings | None = None, transport=None):
    @asynccontextmanager
    async def lifespan(app):
        config = settings if settings is not None else Settings.from_env()
        async with httpx.AsyncClient(
            base_url=config.base_url + "/",
            headers={"Authorization": "Bearer " + config.api_key},
            timeout=httpx.Timeout(60.0, connect=10.0),
            follow_redirects=False,
            transport=transport,
        ) as client:
            app.state.config = config
            app.state.client = client
            yield

    app = FastAPI(title="LLM Ask Proxy", version="1.0.0", lifespan=lifespan)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.post("/ask", response_model=AskResponse)
    async def ask(body: AskRequest, request: Request):
        try:
            response = await request.app.state.client.post(
                "chat/completions",
                json={
                    "model": request.app.state.config.model,
                    "messages": [{"role": "user", "content": body.query}],
                    "stream": False,
                },
            )
        except httpx.TimeoutException:
            raise HTTPException(504, "LLM request timed out") from None
        except httpx.RequestError:
            raise HTTPException(502, "LLM provider is unreachable") from None

        if response.status_code == 429:
            headers = {}
            retry_after = response.headers.get("retry-after", "")
            if retry_after.isdigit() and len(retry_after) <= 8:
                headers["Retry-After"] = retry_after
            raise HTTPException(429, "LLM provider rate limit exceeded", headers=headers)
        if response.status_code != 200:
            # Do not expose provider errors: they can contain credentials or internal details.
            raise HTTPException(502, "LLM provider rejected the request")
        try:
            answer = response.json()["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Missing text answer")
        except (ValueError, KeyError, IndexError, TypeError):
            raise HTTPException(502, "LLM provider returned an invalid answer") from None
        return AskResponse(answer=answer)

    return app


app = create_app()
