"""Initial BeforeCode v0.1 schema and least-privilege role.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TYPE project_state AS ENUM ('proposed','ongoing','completed','archived');
        CREATE TYPE visibility AS ENUM ('private','team_supervisor','astu_internal','public_abstract');
        CREATE TYPE phase_status AS ENUM ('locked','open','submitted','approved','waived');
        CREATE TYPE job_status AS ENUM ('queued','running','done','failed');
        CREATE TYPE affiliation AS ENUM ('unaffiliated','affiliated');

        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email text NOT NULL,
            password_hash text NOT NULL,
            email_verified_at timestamptz,
            affiliation_status affiliation NOT NULL DEFAULT 'unaffiliated',
            failed_logins int NOT NULL DEFAULT 0,
            locked_until timestamptz,
            token_version int NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE UNIQUE INDEX users_email_uq ON users (lower(email));

        CREATE TABLE profiles (
            user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
            full_name text NOT NULL,
            department text,
            academic_year int,
            skills text[] NOT NULL DEFAULT '{}',
            interests text[] NOT NULL DEFAULT '{}'
        );

        CREATE TABLE role_assignments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users,
            role text NOT NULL CHECK (role IN ('student','supervisor','admin')),
            granted_by uuid REFERENCES users,
            granted_at timestamptz NOT NULL DEFAULT now(),
            revoked_at timestamptz
        );
        CREATE UNIQUE INDEX role_active_uq ON role_assignments (user_id, role)
            WHERE revoked_at IS NULL;

        CREATE TABLE tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
            type text NOT NULL CHECK (type IN ('refresh','verify_email')),
            token_hash text NOT NULL UNIQUE,
            family_id uuid,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            revoked_at timestamptz
        );
        CREATE INDEX tokens_hash_idx ON tokens (token_hash);

        CREATE TABLE projects (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            title text NOT NULL CHECK (char_length(title) BETWEEN 5 AND 150),
            abstract text NOT NULL CHECK (char_length(abstract) <= 5000),
            problem_statement text NOT NULL,
            objectives text NOT NULL,
            description text,
            category text NOT NULL CHECK (category IN ('web_mobile','ai_ml','embedded_iot','research')),
            keywords text[] NOT NULL,
            technologies text[] NOT NULL,
            academic_year int NOT NULL,
            state project_state NOT NULL DEFAULT 'proposed',
            visibility visibility NOT NULL,
            supervisor_id uuid REFERENCES users,
            search_vector tsvector,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX projects_search_idx ON projects USING gin (search_vector);
        CREATE INDEX projects_filter_idx ON projects (state, category, academic_year);

        CREATE TABLE project_members (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id uuid NOT NULL REFERENCES projects,
            user_id uuid NOT NULL REFERENCES users,
            project_role text NOT NULL CHECK (project_role IN ('owner','contributor')),
            joined_at timestamptz NOT NULL DEFAULT now(),
            left_at timestamptz
        );
        CREATE UNIQUE INDEX member_active_uq ON project_members (project_id, user_id)
            WHERE left_at IS NULL;
        CREATE UNIQUE INDEX one_owner_uq ON project_members (project_id)
            WHERE project_role = 'owner' AND left_at IS NULL;

        CREATE TABLE invitations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id uuid NOT NULL REFERENCES projects,
            email text NOT NULL,
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','accepted','declined','expired')),
            invited_by uuid NOT NULL REFERENCES users,
            expires_at timestamptz NOT NULL
        );

        CREATE TABLE project_embeddings (
            project_id uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
            field text NOT NULL,
            vector real[] NOT NULL,
            model_version text NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (project_id, field)
        );

        CREATE TABLE similarity_assessments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id uuid NOT NULL REFERENCES projects,
            status job_status NOT NULL DEFAULT 'queued',
            model_version text,
            threshold real NOT NULL,
            error text,
            run_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX assessments_project_idx ON similarity_assessments (project_id, run_at DESC);

        CREATE TABLE similarity_matches (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            assessment_id uuid NOT NULL REFERENCES similarity_assessments ON DELETE CASCADE,
            matched_project_id uuid NOT NULL REFERENCES projects,
            score_embedding real NOT NULL CHECK (score_embedding BETWEEN 0 AND 1),
            score_tfidf real NOT NULL CHECK (score_tfidf BETWEEN 0 AND 1),
            score_combined real NOT NULL CHECK (score_combined BETWEEN 0 AND 1),
            explanation jsonb NOT NULL DEFAULT '{}',
            statement text
        );

        CREATE TABLE statement_history (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            match_id uuid NOT NULL REFERENCES similarity_matches ON DELETE RESTRICT,
            text text NOT NULL,
            author_id uuid NOT NULL REFERENCES users,
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE lifecycle_templates (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL,
            category text,
            version int NOT NULL DEFAULT 1,
            is_default boolean NOT NULL DEFAULT false
        );

        CREATE TABLE template_phases (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            template_id uuid NOT NULL REFERENCES lifecycle_templates,
            order_no int NOT NULL,
            name text NOT NULL,
            objectives text NOT NULL,
            activities text NOT NULL,
            rules jsonb NOT NULL,
            depends_on int[] NOT NULL DEFAULT '{}',
            approval text NOT NULL CHECK (approval IN ('none','supervisor')),
            responsible_roles text[] NOT NULL,
            UNIQUE (template_id, order_no)
        );

        CREATE TABLE phase_instances (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id uuid NOT NULL REFERENCES projects,
            template_phase_id uuid NOT NULL REFERENCES template_phases,
            status phase_status NOT NULL DEFAULT 'locked',
            submitted_at timestamptz,
            decided_by uuid REFERENCES users,
            decision text,
            reason text,
            UNIQUE (project_id, template_phase_id)
        );

        CREATE TABLE phase_history (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            phase_instance_id uuid NOT NULL REFERENCES phase_instances ON DELETE RESTRICT,
            from_status phase_status NOT NULL,
            to_status phase_status NOT NULL,
            actor_id uuid NOT NULL REFERENCES users,
            comment text,
            at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE documents (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id uuid NOT NULL REFERENCES projects,
            type text NOT NULL CHECK (type IN ('idea','research','pad','srs','diagram','other')),
            title text NOT NULL,
            visibility visibility NOT NULL DEFAULT 'team_supervisor',
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE document_sections (
            document_id uuid NOT NULL REFERENCES documents,
            key text NOT NULL,
            order_no int NOT NULL,
            title text NOT NULL,
            body text NOT NULL DEFAULT '',
            updated_by uuid REFERENCES users,
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (document_id, key)
        );

        CREATE TABLE section_locks (
            document_id uuid NOT NULL,
            key text NOT NULL,
            user_id uuid NOT NULL REFERENCES users,
            expires_at timestamptz NOT NULL,
            PRIMARY KEY (document_id, key),
            FOREIGN KEY (document_id, key) REFERENCES document_sections ON DELETE CASCADE
        );

        CREATE TABLE document_versions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id uuid NOT NULL REFERENCES documents ON DELETE RESTRICT,
            version_no int NOT NULL,
            content bytea NOT NULL,
            content_hash char(64) NOT NULL,
            prev_hash char(64) NOT NULL,
            record_hash char(64) NOT NULL,
            author_id uuid NOT NULL REFERENCES users,
            created_at timestamptz NOT NULL,
            UNIQUE (document_id, version_no)
        );

        CREATE TABLE provenance_records (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id uuid NOT NULL REFERENCES projects ON DELETE RESTRICT,
            event text NOT NULL,
            payload bytea NOT NULL,
            content_hash char(64) NOT NULL,
            prev_hash char(64) NOT NULL,
            record_hash char(64) NOT NULL,
            actor_id uuid NOT NULL REFERENCES users,
            created_at timestamptz NOT NULL
        );

        CREATE TABLE access_log (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id uuid NOT NULL REFERENCES documents ON DELETE RESTRICT,
            user_id uuid NOT NULL REFERENCES users,
            at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX access_log_doc_idx ON access_log (document_id, at DESC);

        CREATE TABLE audit_log (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            actor_id uuid REFERENCES users,
            action text NOT NULL,
            target_type text,
            target_id uuid,
            source_ip inet,
            created_at timestamptz NOT NULL DEFAULT now()
        );

        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bc_app') THEN
                CREATE ROLE bc_app LOGIN PASSWORD 'bc_app_dev_pw';
            END IF;
        END
        $$;

        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO bc_app;
        REVOKE UPDATE, DELETE ON document_versions, provenance_records, audit_log,
            access_log, phase_history, statement_history FROM bc_app;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS audit_log CASCADE;
        DROP TABLE IF EXISTS access_log CASCADE;
        DROP TABLE IF EXISTS provenance_records CASCADE;
        DROP TABLE IF EXISTS document_versions CASCADE;
        DROP TABLE IF EXISTS section_locks CASCADE;
        DROP TABLE IF EXISTS document_sections CASCADE;
        DROP TABLE IF EXISTS documents CASCADE;
        DROP TABLE IF EXISTS phase_history CASCADE;
        DROP TABLE IF EXISTS phase_instances CASCADE;
        DROP TABLE IF EXISTS template_phases CASCADE;
        DROP TABLE IF EXISTS lifecycle_templates CASCADE;
        DROP TABLE IF EXISTS statement_history CASCADE;
        DROP TABLE IF EXISTS similarity_matches CASCADE;
        DROP TABLE IF EXISTS similarity_assessments CASCADE;
        DROP TABLE IF EXISTS project_embeddings CASCADE;
        DROP TABLE IF EXISTS invitations CASCADE;
        DROP TABLE IF EXISTS project_members CASCADE;
        DROP TABLE IF EXISTS projects CASCADE;
        DROP TABLE IF EXISTS tokens CASCADE;
        DROP TABLE IF EXISTS role_assignments CASCADE;
        DROP TABLE IF EXISTS profiles CASCADE;
        DROP TABLE IF EXISTS users CASCADE;

        DROP TYPE IF EXISTS affiliation;
        DROP TYPE IF EXISTS job_status;
        DROP TYPE IF EXISTS phase_status;
        DROP TYPE IF EXISTS visibility;
        DROP TYPE IF EXISTS project_state;
        """
    )
