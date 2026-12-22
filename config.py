"""Load and validate local configuration for Agentic AI Task Assistant."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

from dotenv import load_dotenv

ProjectLLMProvider = Literal["openai", "ollama"]


@dataclass(frozen=True)
class Settings:
    """Application settings; the API key is hidden from repr/log output."""

    llm_provider: ProjectLLMProvider
    openai_api_key: str | None = field(default=None, repr=False)
    openai_model: str = "gpt-4o-mini"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"


def load_settings() -> Settings:
    """Read settings from the process environment and this project's .env."""

    env_path = Path(__file__).resolve().parent / ".env"
    load_dotenv(dotenv_path=env_path, override=False)

    provider_value = os.getenv("LLM_PROVIDER", "openai").strip().lower()
    if provider_value not in {"openai", "ollama"}:
        raise ValueError(
            "LLM_PROVIDER must be either 'openai' or 'ollama'; "
            f"received {provider_value!r}."
        )

    return Settings(
        llm_provider=cast(ProjectLLMProvider, provider_value),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip() or None,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
        ollama_base_url=os.getenv(
            "OLLAMA_BASE_URL", "http://localhost:11434"
        ).strip(),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2").strip(),
    )


def require_openai_api_key(settings: Settings | None = None) -> str:
    """Return the OpenAI key or raise a helpful error when it is missing."""

    current_settings = settings or load_settings()
    if not current_settings.openai_api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Add your OpenAI API key to the local "
            ".env file or set it in your process environment."
        )
    return current_settings.openai_api_key
