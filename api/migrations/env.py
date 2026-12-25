from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.core.db import Base
from app.modules.documents.models import Document, DocumentSection, DocumentVersion, SectionLock  # noqa: F401
from app.modules.identity.models import Profile, RoleAssignment, Token, User  # noqa: F401
from app.modules.lifecycle.models import (  # noqa: F401
    LifecycleTemplate,
    PhaseHistory,
    PhaseInstance,
    TemplatePhase,
)
from app.modules.projects.models import Invitation, Project, ProjectMember  # noqa: F401
from app.modules.provenance.models import AccessLog, AuditLog, ProvenanceRecord  # noqa: F401
from app.modules.similarity.models import (  # noqa: F401
    ProjectEmbedding,
    SimilarityAssessment,
    SimilarityMatch,
    StatementHistory,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _migration_url() -> str:
    return settings.migration_database_url or settings.database_url


def run_migrations_offline() -> None:
    url = _migration_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    cfg = config.get_section(config.config_ini_section, {})
    cfg["sqlalchemy.url"] = _migration_url()
    connectable = engine_from_config(
        cfg,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
