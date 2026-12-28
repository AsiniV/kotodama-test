"""
SQLAlchemy models for Kotodama database.
"""

from uuid import uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, UniqueConstraint, Uuid, Column, Integer, LargeBinary, String, Text, DateTime, Boolean, Float, ForeignKey, JSON, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import false, func
from backend.db.session import Base


class User(Base):
    """User account model."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    username = Column(String(100), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    projects = relationship("Project", back_populates="user", cascade="all, delete-orphan")
    lore_collections = relationship("LoreCollection", back_populates="user", cascade="all, delete-orphan")
    subscriptions = relationship("Subscription", back_populates="user", cascade="all, delete-orphan")


class Project(Base):
    """Generated game project model."""

    __tablename__ = "projects"

    id = Column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    genre = Column(String(100))
    perspective = Column(String(50))
    art_style = Column(String(100))
    setting = Column(String(255))
    scale = Column(String(50))
    controls = Column(JSON)
    has_saving = Column("save_enabled", Boolean, default=False)
    monetization = Column("monetization_template", String(50))
    quest_complexity = Column(String(50), default="none")
    dialogue_depth = Column(String(50), default="none")
    lore_collection_id = Column(Integer, ForeignKey("lore_collections.id", ondelete="SET NULL"))
    status = Column(String(50), server_default="draft")  # draft, generating, ready, ready_for_export, failed
    workspace_path = Column(String(500))
    game_ir_data = Column(JSON)  # GameIR (backend.schemas.agent_schemas.GameIR) — для Godot-интегратора
    godot_project_path = Column(String(500))  # путь к собранному проекту Godot
    git_commit_hash = Column(String(64))
    stability_score = Column(Float)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="projects")
    lore_collection = relationship("LoreCollection")
    generations = relationship("GenerationHistory", back_populates="project", cascade="all, delete-orphan")
    modules = relationship("Module", back_populates="project", cascade="all, delete-orphan")


class LoreCollection(Base):
    """User's knowledge base for RAG (characters, world rules, etc.)."""

    __tablename__ = "lore_collections"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    universe_name = Column(String(255))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="lore_collections")
    entries = relationship("LoreEntry", back_populates="lore_collection", cascade="all, delete-orphan")


class LoreEntry(Base):
    """Individual lore entry (character, location, rule, etc.)."""

    __tablename__ = "lore_entries"

    id = Column(Integer, primary_key=True, index=True)
    lore_collection_id = Column(Integer, ForeignKey("lore_collections.id"), nullable=False)
    entry_type = Column(String(50), nullable=False)  # character, location, rule, item, faction, event
    name = Column("title", String(255), nullable=False)
    content = Column(Text, nullable=False)
    entry_metadata = Column("metadata", JSON)  # Renamed from metadata to avoid conflict
    embedding = Column(JSON().with_variant(Vector(768), "postgresql"))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    lore_collection = relationship("LoreCollection", back_populates="entries")

    __table_args__ = (
        Index("idx_lore_entry_type", "entry_type"),
        Index("idx_lore_entry_name", "title"),
    )


class Plan(Base):
    __tablename__ = "plans"

    code = Column(String(50), primary_key=True)
    kind = Column(String(32), nullable=False)
    price_cents = Column(Integer, nullable=False)
    billing_period = Column(String(16), nullable=False)
    monthly_grants = Column(JSON, nullable=False)
    rollover_cap = Column(Integer, nullable=False)  # Multiple of each token's monthly grant
    features = Column(JSON, nullable=False)
    addon_prices = Column(JSON, nullable=False)
    is_active = Column(Boolean, nullable=False)
    admin_managed = Column(Boolean, nullable=False, server_default=false())

    __table_args__ = (
        CheckConstraint("code IN ('premium', 'diamond') AND kind = 'subscription' AND billing_period = 'month'"),
        CheckConstraint("price_cents > 0 AND rollover_cap >= 0"),
    )


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    plan_code = Column(String(50), ForeignKey("plans.code"))
    status = Column(String(16), nullable=False, server_default="inactive")
    period_start = Column(DateTime(timezone=True))
    period_end = Column(DateTime(timezone=True))
    seats = Column(Integer, nullable=False, server_default="0")
    anchor_day = Column(Integer)  # Keep a Jan 31 renewal anchored through February
    rollover_period_start = Column(DateTime(timezone=True))
    stripe_subscription_id = Column(String(255), unique=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="subscriptions")


Index("uq_subscriptions_active_user", Subscription.user_id, unique=True,
      sqlite_where=Subscription.status == "active", postgresql_where=Subscription.status == "active")


class Purchase(Base):
    __tablename__ = "purchases"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    kind = Column(String(32), nullable=False)
    plan_code = Column(String(50), ForeignKey("plans.code"), nullable=False)
    period_start = Column(DateTime(timezone=True))  # Subscription payments only
    amount_cents = Column(Integer, nullable=False)
    tokens_granted = Column(JSON, nullable=False)
    status = Column(String(16), nullable=False)
    external_id = Column(String, unique=True)
    idempotency_key = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "period_start"),
        CheckConstraint("amount_cents >= 0"),
        CheckConstraint("kind IN ('subscription', 'generation_addon', 'edit_addon')"),
    )


class TokenLedger(Base):
    __tablename__ = "token_ledger"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    project_id = Column(ForeignKey("projects.id", ondelete="SET NULL"))
    token_type = Column(String(16), nullable=False)
    delta = Column(Integer, nullable=False)
    reason = Column(String(16), nullable=False)
    ref_id = Column(String, nullable=False)
    idempotency_key = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_token_ledger_balance", "user_id", "token_type"),
        CheckConstraint("token_type IN ('generation', 'edit')"),
        CheckConstraint("(reason IN ('grant', 'addon', 'refund') AND delta > 0) OR "
                        "(reason IN ('rollover', 'consume') AND delta < 0) OR "
                        "(reason = 'admin_adjust' AND delta <> 0)", name="ck_token_ledger_reason_delta"),
    )


# Admin credit adjustments and billing transactions share one balance.
CreditLedger = TokenLedger


class ProjectTokenReservation(Base):
    """One in-flight billable run per project. Balances stay in TokenLedger."""

    __tablename__ = "project_token_reservations"

    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(ForeignKey("users.id"), nullable=False, index=True)
    token_type = Column(String(16), nullable=False)
    operation_id = Column(Uuid(as_uuid=False), unique=True, nullable=False)


class GenerationJob(Base):
    """Durable generate/edit work. A claim ID is valid for exactly one lease."""

    __tablename__ = "generation_jobs"
    __table_args__ = (
        Index("ix_generation_claim", "status", "lease_until", "created_at"),
        CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')"),
    )

    operation_id = Column(Uuid(as_uuid=False), primary_key=True)
    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    wizard = Column(JSON, nullable=False)
    status = Column(String(16), nullable=False, default="queued")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    lease_id = Column(Uuid(as_uuid=False))
    lease_until = Column(Float)  # database clock, UTC epoch seconds
    attempts = Column(Integer, nullable=False, default=0)
    checkpoint = Column(LargeBinary)  # latest LangGraph checkpoint while work is outstanding


class ProjectWebBuild(Base):
    """The only Web job eligible for the current run. Replaced on edit."""

    __tablename__ = "project_web_builds"

    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    run_id = Column(Uuid(as_uuid=False), nullable=False)
    job_id = Column(Uuid(as_uuid=False))
    status = Column(String(16), nullable=False)  # waiting, blocked, exporting, ready, failed


class ModuleRollback(Base):
    """Pinned H19 data namespace and Web release, independent of the edit in flight."""

    __tablename__ = "module_rollbacks"

    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    run_id = Column(Uuid(as_uuid=False), nullable=False)
    job_id = Column(Uuid(as_uuid=False), nullable=False)
    data_key = Column(String(128), nullable=False)
    save_version = Column(Integer, nullable=False)
    edit_id = Column(Uuid(as_uuid=False), nullable=False)
    # Same data revision across manual Web re-exports. Keep the last working job during retry.
    active_job_id = Column(Uuid(as_uuid=False))
    # Private input for lease recovery only. Never in the prompt, checkpoint or export.
    save_copy = Column(Text)


class GenerationHistory(Base):
    """History of generation attempts for a project."""

    __tablename__ = "generation_history"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    attempt_number = Column(Integer, nullable=False)
    status = Column(String(50), nullable=False)  # pending, running, success, failed, rolled_back
    request_type = Column(String(50), nullable=False)  # create, update, incremental
    affected_modules = Column(JSON)
    error_message = Column(Text)
    stability_score = Column(Float)
    playtest_report = Column(JSON)
    credits_charged = Column(Integer, default=0)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True))

    # Relationships
    project = relationship("Project", back_populates="generations")


class Module(Base):
    """Generated module/plugin for a project."""

    __tablename__ = "modules"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    module_type = Column(String(100), nullable=False)  # PlayerController, InventorySystem, etc.
    module_name = Column(String(255), nullable=False)
    file_paths = Column(JSON)  # List of generated file paths
    signal_connections = Column(JSON)
    dependencies = Column(JSON)
    is_core = Column(Boolean, default=False)
    version = Column(String(20), default="1.0.0")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    project = relationship("Project", back_populates="modules")


class Asset(Base):
    """Generated asset metadata."""

    __tablename__ = "assets"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    path = Column(String(500), nullable=False)
    slot = Column(String(50), nullable=False)  # player, enemy, background, etc.
    asset_type = Column(String(50), nullable=False)  # sprite, texture, sound, music, ui
    tags = Column(JSON)
    dimensions = Column(JSON)  # [width, height] for images
    duration_s = Column(Float)  # for audio
    used_in = Column(JSON)  # module IDs
    prompt_used = Column(Text)
    provider = Column(String(50))  # local, fal, replicate
    generated_at = Column(DateTime(timezone=True), server_default=func.now())


class QuestGraph(Base):
    """Generated quest state machine graph."""

    __tablename__ = "quest_graphs"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    quest_id = Column(String(100), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text)
    stages = Column(JSON, nullable=False)
    dependencies = Column(JSON)
    npcs_involved = Column(JSON)
    items_required = Column(JSON)
    rewards = Column(JSON)
    validation_passed = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class DialogueTree(Base):
    """Generated branching dialogue tree."""

    __tablename__ = "dialogue_trees"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    dialogue_id = Column(String(100), nullable=False)
    npc_id = Column(String(100), nullable=False)
    trigger = Column(String(255))
    nodes = Column(JSON, nullable=False)
    conditions = Column(JSON)
    validation_passed = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class LevelLayout(Base):
    """Procedurally generated level layout."""

    __tablename__ = "level_layouts"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    algorithm = Column(String(50), nullable=False)  # bsp, cellular_automata, wfc, random_walk
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    rooms = Column(JSON)
    corridors = Column(JSON)
    points_of_interest = Column(JSON)
    enemy_spawn_points = Column(JSON)
    item_spawn_points = Column(JSON)
    start_room = Column(String(100))
    end_room = Column(String(100))
    validation_passed = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class GenerationTimingSample(Base):
    """Anonymous elapsed seconds for the successive visits to each stage."""

    __tablename__ = "generation_timing_samples"
    __table_args__ = (Index("ix_generation_timing_recent", "profile", "id"),)

    id = Column(Integer, primary_key=True)
    profile = Column(String(64), nullable=False)
    seconds = Column(JSON, nullable=False)


class GenerationProgressRecord(Base):
    """The latest admitted run, including its run ID and events in progress_json."""

    __tablename__ = "generation_progress"

    project_id = Column(String(255), primary_key=True)
    status = Column(String(50), nullable=False, default="pending", index=True)
    progress_pct = Column(Integer, nullable=False, default=0)
    current_stage = Column(String(100))
    attempt_number = Column(Integer, nullable=False, default=1)
    error_message = Column(Text)
    progress_json = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ArchivedGenerationRun(Base):
    """Frozen when the next run is admitted. IDs order admissions even on a clock tie."""

    __tablename__ = "archived_generation_runs"
    __table_args__ = (
        UniqueConstraint("project_id", "run_id"),
        Index("ix_run_history", "project_id", "id"),
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(ForeignKey("generation_progress.project_id", ondelete="CASCADE"), nullable=False)
    run_id = Column(String(255), nullable=False)
    progress_json = Column(JSON, nullable=False)
