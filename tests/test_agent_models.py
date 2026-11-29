"""Offline model selection at the agent and LLM transport boundaries."""

from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel

from backend.agents.architect import ArchitectAgent
from backend.agents.art_director import ArtDirectorAgent
from backend.agents.coder import CoderAgent
from backend.agents.designer import GameDesignerAgent
from backend.agents.dialogue_writer import DialogueWriterAgent
from backend.agents.level_generator import LevelGeneratorAgent
from backend.agents.localization import LocalizationManagerAgent
from backend.agents.playtester import AIPlaytesterAgent
from backend.agents.prompt_refiner import PromptRefinerAgent
from backend.agents.qa import QAAgent
from backend.agents.quest_designer import QuestDesignerAgent
from backend.core.config import Settings, get_settings
from backend.services.llm_client import LLMClient


AGENT_FAMILIES = [
    (ArchitectAgent, "code"),
    (CoderAgent, "code"),
    (LevelGeneratorAgent, "code"),
    (QAAgent, "code"),
    (GameDesignerAgent, "design"),
    (QuestDesignerAgent, "design"),
    (DialogueWriterAgent, "design"),
    (ArtDirectorAgent, "design"),
    (PromptRefinerAgent, "design"),
    (LocalizationManagerAgent, "design"),
    (AIPlaytesterAgent, "design"),
]


class Reply(BaseModel):
    answer: str


@pytest.fixture
def transport(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # Isolate the test from the user's .env.
    get_settings.cache_clear()
    complete = AsyncMock(return_value='{"answer":"ok"}')
    monkeypatch.setattr(LLMClient, "_complete", complete)
    yield complete
    get_settings.cache_clear()


@pytest.mark.parametrize("agent_class,family", AGENT_FAMILIES)
@pytest.mark.parametrize("override", [False, True], ids=["family", "role"])
async def test_model_sent_to_transport(agent_class, family, override, transport, monkeypatch):
    monkeypatch.setenv("LLM_CODE_MODEL", "shared-code")
    monkeypatch.setenv("LLM_DESIGN_MODEL", "shared-design")
    for cls, _ in AGENT_FAMILIES:
        monkeypatch.setenv(f"LLM_{cls.role.upper()}_MODEL", f"only-{cls.role}" if override else "")

    expected = f"only-{agent_class.role}" if override else f"shared-{family}"
    agent = agent_class()
    assert agent.get_agent_info()["model"] == expected
    reply = await agent._call_llm("test", Reply)
    assert reply.answer == "ok"
    assert transport.await_args.kwargs["model"] == expected


async def test_explicit_model_precedes_role_override(transport, monkeypatch):
    monkeypatch.setenv("LLM_ARCHITECT_MODEL", "configured")
    agent = ArchitectAgent(model_name="explicit")
    await agent._call_llm("test", Reply)
    assert transport.await_args.kwargs["model"] == "explicit"


def test_legacy_ollama_model_names(monkeypatch):
    monkeypatch.delenv("LLM_CODE_MODEL", raising=False)
    monkeypatch.delenv("LLM_DESIGN_MODEL", raising=False)
    monkeypatch.setenv("OLLAMA_CODE_MODEL", "legacy-code")
    monkeypatch.setenv("OLLAMA_DESIGN_MODEL", "legacy-design")
    settings = Settings(_env_file=None)
    assert settings.llm_code_model == settings.ollama_code_model == "legacy-code"
    assert settings.llm_design_model == settings.ollama_design_model == "legacy-design"


def test_legacy_settings_arguments_override_family_environment(monkeypatch):
    monkeypatch.setenv("LLM_CODE_MODEL", "from-env")
    settings = Settings(_env_file=None, ollama_code_model="from-argument")
    assert settings.llm_code_model == "from-argument"
    settings.ollama_code_model = "updated"
    assert settings.llm_code_model == "updated"
