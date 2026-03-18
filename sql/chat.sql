BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE SCHEMA IF NOT EXISTS app;

CREATE OR REPLACE FUNCTION app.current_user_id()
RETURNS uuid
LANGUAGE sql
STABLE
AS $$
    SELECT NULLIF(current_setting('app.current_user_id', true), '')::uuid
$$;

CREATE OR REPLACE FUNCTION app.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

CREATE TABLE IF NOT EXISTS users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email varchar(320) NOT NULL,
    password_hash text NOT NULL,
    display_name varchar(100),
    is_active boolean NOT NULL DEFAULT TRUE,
    last_login_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT NOW(),
    updated_at timestamptz NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_users_email_not_blank CHECK (length(trim(email)) > 0)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_lower ON users (lower(email));

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash text NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    replaced_by_token_id uuid REFERENCES refresh_tokens(id) ON DELETE SET NULL,
    issued_ip inet,
    issued_user_agent text,
    created_at timestamptz NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_refresh_tokens_token_hash UNIQUE (token_hash),
    CONSTRAINT chk_refresh_tokens_expiry CHECK (expires_at > created_at)
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title varchar(200) NOT NULL DEFAULT 'New Chat',
    context_summary text,
    summary_covered_until_sequence integer NOT NULL DEFAULT 0,
    summary_updated_at timestamptz,
    status varchar(16) NOT NULL DEFAULT 'active',
    last_message_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT NOW(),
    updated_at timestamptz NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_chat_sessions_id_user_id UNIQUE (id, user_id),
    CONSTRAINT chk_chat_sessions_title_not_blank CHECK (length(trim(title)) > 0),
    CONSTRAINT chk_chat_sessions_status CHECK (status IN ('active', 'archived')),
    CONSTRAINT chk_chat_sessions_summary_sequence CHECK (summary_covered_until_sequence >= 0)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id uuid NOT NULL,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    sequence_number integer NOT NULL,
    role varchar(16) NOT NULL,
    status varchar(16) NOT NULL DEFAULT 'completed',
    content text NOT NULL DEFAULT '',
    provider varchar(32),
    model_name varchar(128),
    finish_reason varchar(64),
    prompt_tokens integer NOT NULL DEFAULT 0,
    completion_tokens integer NOT NULL DEFAULT 0,
    error_message text,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT NOW(),
    updated_at timestamptz NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_chat_messages_session_owner
        FOREIGN KEY (session_id, user_id)
        REFERENCES chat_sessions(id, user_id)
        ON DELETE CASCADE,
    CONSTRAINT uq_chat_messages_session_sequence UNIQUE (session_id, sequence_number),
    CONSTRAINT chk_chat_messages_sequence_positive CHECK (sequence_number > 0),
    CONSTRAINT chk_chat_messages_role CHECK (role IN ('system', 'user', 'assistant', 'tool')),
    CONSTRAINT chk_chat_messages_status CHECK (status IN ('pending', 'streaming', 'completed', 'stopped', 'error')),
    CONSTRAINT chk_chat_messages_prompt_tokens CHECK (prompt_tokens >= 0),
    CONSTRAINT chk_chat_messages_completion_tokens CHECK (completion_tokens >= 0)
);

CREATE TABLE IF NOT EXISTS usage_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id uuid REFERENCES chat_sessions(id) ON DELETE SET NULL,
    message_id uuid REFERENCES chat_messages(id) ON DELETE SET NULL,
    provider varchar(32) NOT NULL DEFAULT 'anthropic',
    model_name varchar(128) NOT NULL,
    operation_type varchar(24) NOT NULL,
    request_status varchar(16) NOT NULL DEFAULT 'success',
    input_tokens integer NOT NULL DEFAULT 0,
    output_tokens integer NOT NULL DEFAULT 0,
    estimated_cost numeric(12, 6),
    latency_ms integer,
    provider_request_id varchar(128),
    created_at timestamptz NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_usage_records_operation_type CHECK (operation_type IN ('chat', 'summary', 'title')),
    CONSTRAINT chk_usage_records_request_status CHECK (request_status IN ('success', 'error', 'aborted')),
    CONSTRAINT chk_usage_records_input_tokens CHECK (input_tokens >= 0),
    CONSTRAINT chk_usage_records_output_tokens CHECK (output_tokens >= 0),
    CONSTRAINT chk_usage_records_latency_ms CHECK (latency_ms IS NULL OR latency_ms >= 0),
    CONSTRAINT chk_usage_records_estimated_cost CHECK (estimated_cost IS NULL OR estimated_cost >= 0)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_refresh_tokens_token_hash ON refresh_tokens (token_hash);
CREATE UNIQUE INDEX IF NOT EXISTS uq_chat_sessions_id_user_id ON chat_sessions (id, user_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_chat_messages_session_sequence ON chat_messages (session_id, sequence_number);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_active
    ON refresh_tokens (user_id, expires_at DESC)
    WHERE revoked_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_updated
    ON chat_sessions (user_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_last_message
    ON chat_sessions (user_id, last_message_at DESC NULLS LAST);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session_sequence
    ON chat_messages (session_id, sequence_number);

CREATE INDEX IF NOT EXISTS idx_chat_messages_user_created
    ON chat_messages (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_usage_records_user_created
    ON usage_records (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_usage_records_session_created
    ON usage_records (session_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_users_set_updated_at ON users;
CREATE TRIGGER trg_users_set_updated_at
BEFORE UPDATE ON users
FOR EACH ROW
EXECUTE FUNCTION app.set_updated_at();

DROP TRIGGER IF EXISTS trg_chat_sessions_set_updated_at ON chat_sessions;
CREATE TRIGGER trg_chat_sessions_set_updated_at
BEFORE UPDATE ON chat_sessions
FOR EACH ROW
EXECUTE FUNCTION app.set_updated_at();

DROP TRIGGER IF EXISTS trg_chat_messages_set_updated_at ON chat_messages;
CREATE TRIGGER trg_chat_messages_set_updated_at
BEFORE UPDATE ON chat_messages
FOR EACH ROW
EXECUTE FUNCTION app.set_updated_at();

CREATE OR REPLACE FUNCTION app.sync_chat_session_activity()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        UPDATE chat_sessions
        SET
            last_message_at = (
                SELECT MAX(created_at)
                FROM chat_messages
                WHERE session_id = OLD.session_id
            ),
            updated_at = NOW()
        WHERE id = OLD.session_id;

        RETURN OLD;
    END IF;

    UPDATE chat_sessions
    SET
        last_message_at = GREATEST(COALESCE(last_message_at, NEW.created_at), NEW.created_at),
        updated_at = NOW()
    WHERE id = NEW.session_id;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_chat_messages_sync_session_activity_after_insert ON chat_messages;
CREATE TRIGGER trg_chat_messages_sync_session_activity_after_insert
AFTER INSERT ON chat_messages
FOR EACH ROW
EXECUTE FUNCTION app.sync_chat_session_activity();

DROP TRIGGER IF EXISTS trg_chat_messages_sync_session_activity_after_delete ON chat_messages;
CREATE TRIGGER trg_chat_messages_sync_session_activity_after_delete
AFTER DELETE ON chat_messages
FOR EACH ROW
EXECUTE FUNCTION app.sync_chat_session_activity();

ALTER TABLE refresh_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_records ENABLE ROW LEVEL SECURITY;

ALTER TABLE refresh_tokens FORCE ROW LEVEL SECURITY;
ALTER TABLE chat_sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE chat_messages FORCE ROW LEVEL SECURITY;
ALTER TABLE usage_records FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS refresh_tokens_owner_policy ON refresh_tokens;
CREATE POLICY refresh_tokens_owner_policy
    ON refresh_tokens
    USING (user_id = app.current_user_id())
    WITH CHECK (user_id = app.current_user_id());

DROP POLICY IF EXISTS chat_sessions_owner_policy ON chat_sessions;
CREATE POLICY chat_sessions_owner_policy
    ON chat_sessions
    USING (user_id = app.current_user_id())
    WITH CHECK (user_id = app.current_user_id());

DROP POLICY IF EXISTS chat_messages_owner_policy ON chat_messages;
CREATE POLICY chat_messages_owner_policy
    ON chat_messages
    USING (user_id = app.current_user_id())
    WITH CHECK (user_id = app.current_user_id());

DROP POLICY IF EXISTS usage_records_owner_policy ON usage_records;
CREATE POLICY usage_records_owner_policy
    ON usage_records
    USING (user_id = app.current_user_id())
    WITH CHECK (user_id = app.current_user_id());

COMMIT;
