-- Apply once to an existing PostgreSQL database before deploying WhatsApp support.
-- Fresh databases receive these objects from SQLAlchemy metadata.

ALTER TABLE businesses
    ADD COLUMN IF NOT EXISTS whatsapp_phone_number_id VARCHAR(64),
    ADD COLUMN IF NOT EXISTS whatsapp_access_token_encrypted TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_businesses_whatsapp_phone_number_id
    ON businesses (whatsapp_phone_number_id)
    WHERE whatsapp_phone_number_id IS NOT NULL;

ALTER TABLE conversations
    ADD COLUMN IF NOT EXISTS channel VARCHAR(32) NOT NULL DEFAULT 'web',
    ADD COLUMN IF NOT EXISTS external_contact_id VARCHAR(64);

CREATE INDEX IF NOT EXISTS ix_conversations_business_channel_contact
    ON conversations (business_id, channel, external_contact_id);

ALTER TABLE messages
    ADD COLUMN IF NOT EXISTS external_message_id VARCHAR(255);

CREATE UNIQUE INDEX IF NOT EXISTS uq_messages_external_message_id
    ON messages (external_message_id)
    WHERE external_message_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS whatsapp_outbound_messages (
    id SERIAL PRIMARY KEY,
    message_id INTEGER NOT NULL UNIQUE
        REFERENCES messages(id) ON DELETE CASCADE,
    recipient VARCHAR(32) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ,
    provider_message_id VARCHAR(255) UNIQUE,
    last_error TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_whatsapp_outbound_retry
    ON whatsapp_outbound_messages (status, next_attempt_at);

ALTER TABLE whatsapp_outbound_messages
    ADD COLUMN IF NOT EXISTS message_type VARCHAR(16) NOT NULL DEFAULT 'text',
    ADD COLUMN IF NOT EXISTS template_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS template_language VARCHAR(16),
    ADD COLUMN IF NOT EXISTS template_parameters JSONB;
