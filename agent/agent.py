"""Create the task assistant with LangChain's current agent API."""

from __future__ import annotations

from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from agent.prompts import build_system_prompt
from config import Settings, load_settings, require_openai_api_key
from tools.langchain_tools import LANGCHAIN_TOOLS


def create_chat_model(settings: Settings | None = None) -> BaseChatModel:
    """Create the configured OpenAI or Ollama chat model."""

    current_settings = settings or load_settings()
    if current_settings.llm_provider == "openai":
        return ChatOpenAI(
            model=current_settings.openai_model,
            api_key=require_openai_api_key(current_settings),
            temperature=0,
        )

    return ChatOllama(
        model=current_settings.ollama_model,
        base_url=current_settings.ollama_base_url,
        temperature=0,
    )


def build_agent(
    settings: Settings | None = None,
    system_prompt: str | None = None,
) -> Runnable:
    """Build a tool-calling agent with today's date in its system prompt."""

    current_settings = settings or load_settings()
    return create_agent(
        model=create_chat_model(current_settings),
        tools=LANGCHAIN_TOOLS,
        system_prompt=system_prompt or build_system_prompt(),
    )
