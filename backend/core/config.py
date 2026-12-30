from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    Pydantic v2 style: uses ``model_config = SettingsConfigDict(...)`` instead of
    the deprecated nested ``class Config``. Passwords and model names are kept in
    sync with ``.env`` / ``docker-compose.yml`` for local runs.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Kotodama"
    app_version: str = "0.1.0"
    debug: bool = True
    log_level: str = "INFO"

    # Database
    database_url: str = (
        "postgresql+asyncpg://kotodama:<CHANGE_ME>@postgres:5432/kotodama"
    )
    postgres_user: str = "kotodama"
    postgres_password: str = "<CHANGE_ME>"
    postgres_db: str = "kotodama"
    postgres_host: str = "postgres"
    postgres_port: int = 5432

    # PGVector for Lore RAG
    pgvector_dimension: int = 768

    # LangGraph checkpointing (Phase 6): Postgres-backed graph state so a
    # generation survives backend restarts.  The psycopg connection string is
    # derived from ``database_url`` by default (driver prefix swapped); set
    # this env var to point the checkpointer at a different DSN.
    checkpointer_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("checkpointer_enabled", "CHECKPOINTER_ENABLED"),
    )
    langgraph_checkpoint_dsn: str | None = Field(
        default=None,
        validation_alias=AliasChoices("langgraph_checkpoint_dsn", "LANGGRAPH_CHECKPOINT_DSN"),
    )

    # Redis
    redis_url: str = "redis://redis:6379/0"

    # MinIO
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "<CHANGE_ME>"
    minio_secret_key: str = "<CHANGE_ME>"
    minio_bucket_assets: str = "kotodama-assets"
    minio_bucket_builds: str = "kotodama-builds"
    minio_secure: bool = False

    # Ollama / LLM (local inference)
    # Ollama работает нативно в WSL2; из контейнеров доступ через host.docker.internal
    ollama_base_url: str = "http://host.docker.internal:11434"
    llm_code_model: str = Field(
        default="qwen2.5-coder:32b",
        validation_alias=AliasChoices("ollama_code_model", "llm_code_model", "LLM_CODE_MODEL"),
    )
    llm_design_model: str = Field(
        default="qwen2.5:32b",
        validation_alias=AliasChoices("ollama_design_model", "llm_design_model", "LLM_DESIGN_MODEL"),
    )
    ollama_embedding_model: str = Field(
        default="nomic-embed-text",
        validation_alias=AliasChoices("ollama_embedding_model", "LLM_EMBEDDING_MODEL"),
    )

    # Optional LLM_<ROLE>_MODEL overrides, keyed by the agents' role attributes.
    llm_architect_model: str | None = None
    llm_coder_model: str | None = None
    llm_level_generator_model: str | None = None
    llm_qa_model: str | None = None
    llm_designer_model: str | None = None
    llm_quest_designer_model: str | None = None
    llm_dialogue_writer_model: str | None = None
    llm_art_director_model: str | None = None
    llm_prompt_refiner_model: str | None = None
    llm_localization_model: str | None = None
    llm_playtester_model: str | None = None

    def model_for_role(self, role: str) -> str:
        """Use the role override when set, otherwise the role's code or design model."""
        override = getattr(self, f"llm_{role}_model", None)
        if override:
            return override
        if role in {"architect", "coder", "level_generator", "qa"}:
            return self.llm_code_model
        return self.llm_design_model

    @property
    def ollama_code_model(self) -> str:
        """Legacy name for the shared code model."""
        return self.llm_code_model

    @ollama_code_model.setter
    def ollama_code_model(self, model: str) -> None:
        self.llm_code_model = model

    @property
    def ollama_design_model(self) -> str:
        """Legacy name for the shared design model."""
        return self.llm_design_model

    @ollama_design_model.setter
    def ollama_design_model(self, model: str) -> None:
        self.llm_design_model = model

    # LLM backend selection for services/llm_client.py:
    #   "auto"    -> openai-compatible if OPENAI_API_KEY/LLM_API_KEY is set, else ollama
    #   "ollama"  -> native Ollama server (OLLAMA_BASE_URL)
    #   "openai"  -> any OpenAI-compatible endpoint (OPENAI_BASE_URL + OPENAI_API_KEY)
    llm_backend: str = Field(
        default="auto",
        validation_alias=AliasChoices("llm_backend", "LLM_BACKEND"),
    )
    openai_base_url: str = Field(
        default="http://localhost:8000/v1",
        validation_alias=AliasChoices("openai_base_url", "OPENAI_BASE_URL", "LLM_BASE_URL"),
    )
    openai_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("openai_api_key", "OPENAI_API_KEY", "LLM_API_KEY"),
    )
    openai_model: str = Field(
        default="",
        validation_alias=AliasChoices("openai_model", "OPENAI_MODEL", "LLM_MODEL"),
    )

    # Playtest screenshots are sent only when both the VLM URL and model are set.
    llm_vlm_base_url: str = ""
    llm_vlm_model: str = ""
    llm_vlm_api_key: str = Field(default="", repr=False)
    llm_vlm_timeout_seconds: float = Field(default=30.0, gt=0, allow_inf_nan=False)

    # LLM tuning
    llm_temperature_code: float = 0.15
    llm_temperature_design: float = 0.6
    llm_max_tokens: int = Field(
        default=4096,
        validation_alias=AliasChoices("llm_max_tokens", "LLM_MAX_TOKENS"),
    )
    # Max output tokens for code-generating roles (coder/architect/qa).
    llm_code_max_tokens: int = Field(
        default=16384,
        validation_alias=AliasChoices("llm_code_max_tokens", "LLM_CODE_MAX_TOKENS"),
    )
    llm_context_window: int = 32768
    llm_timeout_seconds: float = Field(
        default=300.0,
        validation_alias=AliasChoices("llm_timeout_seconds", "AGENT_TIMEOUT_SECONDS"),
    )
    llm_max_repair_retries: int = Field(
        default=3,
        validation_alias=AliasChoices("llm_max_repair_retries", "AGENT_RETRY_COUNT"),
    )

    # GPU configuration (AMD Ryzen AI Max+ 395 / Radeon 8060S, unified memory in WSL2)
    gpu_vendor: str = "AMD"
    gpu_model: str = "Radeon 8060S (RDNA 3.5)"
    gpu_vram_gb: int = 128  # unified memory shared with the CPU
    gpu_backend: str = "rocm"  # Options: "rocm", "vulkan", "cuda", "cpu"

    comfyui_url: HttpUrl = HttpUrl("http://localhost:8188")
    stable_diffusion_checkpoint: str = "sd_xl_base_1.0.safetensors"

    # Stable Diffusion (sd_webui_url kept as the internal name; env var is STABLE_DIFFUSION_URL)
    sd_webui_url: str = Field(
        default="http://localhost:7860",
        validation_alias=AliasChoices("sd_webui_url", "STABLE_DIFFUSION_URL", "SD_WEBUI_URL"),
    )
    sd_default_steps: int = Field(
        default=20,
        validation_alias=AliasChoices("sd_default_steps", "STABLE_DIFFUSION_STEPS"),
    )
    sd_default_width: int = Field(
        default=512,
        validation_alias=AliasChoices("sd_default_width", "STABLE_DIFFUSION_WIDTH"),
    )
    sd_default_height: int = Field(
        default=512,
        validation_alias=AliasChoices("sd_default_height", "STABLE_DIFFUSION_HEIGHT"),
    )

    # Local audio inference services
    ace_step_base_url: HttpUrl = HttpUrl("http://localhost:8001")
    ir3_sfx_provider: Literal["cpu", "stable"] = "cpu"
    stable_audio_sfx_url: HttpUrl = HttpUrl("http://localhost:8002/v1/audio/generations")

    # Fal.ai
    fal_ai_key: str | None = None
    fal_api_key: str | None = None  # Alias for consistency

    # Replicate
    replicate_api_key: str | None = None

    # Image Generation Provider
    image_gen_provider: str = "local"  # Options: "local", "fal", "replicate"

    # JWT
    jwt_secret_key: str = Field(
        default="<CHANGE_ME>",
        validation_alias=AliasChoices("jwt_secret_key", "SECRET_KEY"),
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # Production runs always dispatch over this socket. The CLI path is for standalone tools.
    blender_worker_socket: str = "/run/kotodama-blender/blender.sock"
    godot_worker_socket: str = "/run/kotodama/godot.sock"
    godot_headless_path: str = Field(
        default="/usr/local/bin/godot",
        validation_alias=AliasChoices("godot_headless_path", "GODOT_HEADLESS_PATH"),
    )
    godot_export_preset: str = "Web"

    # Workspace (see backend/core/paths.py for the canonical layout:
    # {workspace_root}/{project_id}/godot_project/ (+ assets/, data/))
    workspace_root: str = Field(
        # Compose mounts the workspace only in the backend. Override for native development.
        default="/app/workspace",
        validation_alias=AliasChoices("workspace_root", "WORKSPACE_ROOT"),
    )
    delivery_state_root: Path | None = None  # Independent, persistent withdrawal and grant volume.
    max_workspace_size_mb: int = 500
    preview_origin: HttpUrl = HttpUrl("http://localhost:8084")
    preview_checkout_url: HttpUrl | None = None

    # Immutable Godot template directory (repo-level godot_core/).
    godot_core_path: str = Field(
        default=str(Path(__file__).resolve().parents[2] / "godot_core"),
        validation_alias=AliasChoices("godot_core_path", "GODOT_CORE_PATH"),
    )

    # Git identity used by the workspace manager for baseline/result commits.
    git_author_name: str = Field(
        default="Kotodama Bot",
        validation_alias=AliasChoices("git_author_name", "GIT_AUTHOR_NAME"),
    )
    git_author_email: str = Field(
        default="kotodama@localhost",
        validation_alias=AliasChoices("git_author_email", "GIT_AUTHOR_EMAIL"),
    )

    # Existing generation endpoint billing switch. Ledger operations always apply.
    billing_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("billing_enabled", "BILLING_ENABLED"),
    )

    billing_plans_path: Path = Path(__file__).with_name("billing_plans.json")

    # Rate Limiting
    rate_limit_requests_per_minute: int = 60
    rate_limit_generations_per_hour: int = 5


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
