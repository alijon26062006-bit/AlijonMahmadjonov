-- Магазины, люди, ревизии и журнал операций.
-- Деньги только NUMERIC(14,2). Валюта принадлежит магазину и после первой операции не меняется.

CREATE TABLE users (
    id          BIGINT PRIMARY KEY,                 -- Telegram ID
    first_name  TEXT NOT NULL DEFAULT '',
    last_name   TEXT NOT NULL DEFAULT '',
    username    TEXT,
    registered  BOOLEAN NOT NULL DEFAULT false,     -- имя и фамилия подтверждены
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE stores (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    city        TEXT NOT NULL DEFAULT '',
    currency    TEXT NOT NULL CHECK (currency IN ('KZT', 'RUB')),
    timezone    TEXT NOT NULL,
    archived    BOOLEAN NOT NULL DEFAULT false,
    admins_can_invite      BOOLEAN NOT NULL DEFAULT false,
    admins_manage_revision BOOLEAN NOT NULL DEFAULT false,
    staff_see_total        BOOLEAN NOT NULL DEFAULT true,
    max_price   NUMERIC(14,2) NOT NULL DEFAULT 10000000 CHECK (max_price > 0),
    created_by  BIGINT NOT NULL REFERENCES users(id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, currency)
);

CREATE TABLE memberships (
    store_id    BIGINT NOT NULL REFERENCES stores(id),
    user_id     BIGINT NOT NULL REFERENCES users(id),
    role        TEXT NOT NULL CHECK (role IN ('OWNER', 'ADMIN', 'SUPERVISOR', 'EMPLOYEE', 'VIEWER')),
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'blocked', 'removed')),
    invited_by  BIGINT,
    joined_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_active TIMESTAMPTZ,
    PRIMARY KEY (store_id, user_id)
);
CREATE INDEX memberships_user ON memberships (user_id);

CREATE TABLE invites (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id    BIGINT NOT NULL REFERENCES stores(id),
    token_hash  BYTEA NOT NULL UNIQUE,              -- сама ссылка в базе не хранится
    role        TEXT NOT NULL CHECK (role IN ('OWNER', 'ADMIN', 'SUPERVISOR', 'EMPLOYEE', 'VIEWER')),
    only_user   BIGINT,                             -- приглашение для конкретного Telegram ID
    note        TEXT NOT NULL DEFAULT '',
    max_uses    INT NOT NULL DEFAULT 1 CHECK (max_uses BETWEEN 1 AND 500),
    uses        INT NOT NULL DEFAULT 0,
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ,
    created_by  BIGINT NOT NULL REFERENCES users(id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX invites_store ON invites (store_id, id DESC);

CREATE TABLE revisions (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id    BIGINT NOT NULL,
    currency    TEXT NOT NULL,
    year        INT NOT NULL CHECK (year BETWEEN 2000 AND 2200),
    title       TEXT NOT NULL,
    annual      BOOLEAN NOT NULL DEFAULT false,
    status      TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'paused', 'finished')),
    everyone    BOOLEAN NOT NULL DEFAULT true,      -- false: только назначенные сотрудники
    total       NUMERIC(14,2) NOT NULL DEFAULT 0,
    tags        INT NOT NULL DEFAULT 0,
    doubtful    INT NOT NULL DEFAULT 0,
    corrections INT NOT NULL DEFAULT 0,
    skips       INT NOT NULL DEFAULT 0,
    started_at  TIMESTAMPTZ,
    paused_at   TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    finished_by BIGINT,
    journal_hash TEXT,                              -- отпечаток журнала на момент завершения
    created_by  BIGINT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, store_id),
    FOREIGN KEY (store_id, currency) REFERENCES stores (id, currency) ON UPDATE CASCADE
);
CREATE UNIQUE INDEX one_open_revision ON revisions (store_id) WHERE status IN ('active', 'paused');
CREATE UNIQUE INDEX one_annual_revision ON revisions (store_id, year) WHERE annual;

CREATE TABLE revision_staff (
    revision_id BIGINT NOT NULL,
    store_id    BIGINT NOT NULL,
    user_id     BIGINT NOT NULL,
    PRIMARY KEY (revision_id, user_id),
    FOREIGN KEY (revision_id, store_id) REFERENCES revisions (id, store_id),
    FOREIGN KEY (store_id, user_id) REFERENCES memberships (store_id, user_id)
);

-- Итоги по сотрудникам. Меняются в одной транзакции с журналом.
CREATE TABLE revision_users (
    revision_id BIGINT NOT NULL,
    store_id    BIGINT NOT NULL,
    user_id     BIGINT NOT NULL REFERENCES users(id),
    total       NUMERIC(14,2) NOT NULL DEFAULT 0,
    tags        INT NOT NULL DEFAULT 0,
    doubtful    INT NOT NULL DEFAULT 0,
    corrections INT NOT NULL DEFAULT 0,
    skips       INT NOT NULL DEFAULT 0,
    PRIMARY KEY (revision_id, user_id),
    FOREIGN KEY (revision_id, store_id) REFERENCES revisions (id, store_id)
);

-- Журнал. Строки только добавляются: исправление и отмена это новые строки.
CREATE TABLE operations (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id    BIGINT NOT NULL,
    revision_id BIGINT NOT NULL,
    user_id     BIGINT NOT NULL REFERENCES users(id),   -- на чей счёт
    actor_id    BIGINT NOT NULL REFERENCES users(id),   -- кто сделал
    actor_name  TEXT NOT NULL,
    client_key  UUID NOT NULL,                          -- ключ от повторной отправки
    type        TEXT NOT NULL CHECK (type IN ('SCAN', 'ADD', 'SUBTRACT', 'CORRECTION', 'VOID', 'SKIP')),
    amount      NUMERIC(14,2) NOT NULL,                 -- на сколько изменился итог, со знаком
    total_before NUMERIC(14,2) NOT NULL,
    total_after NUMERIC(14,2) NOT NULL,
    item_before NUMERIC(14,2),                          -- цена до исправления или отмены
    item_after  NUMERIC(14,2),
    target_id   BIGINT REFERENCES operations(id),
    reason      TEXT NOT NULL DEFAULT '',
    method      TEXT NOT NULL DEFAULT 'manual' CHECK (method IN ('auto', 'confirmed', 'edited', 'manual')),
    confidence  REAL,
    ai_value    NUMERIC(14,2),                          -- что прочитал AI
    ai_text     TEXT,
    fingerprint TEXT,                                   -- облик ценника, чтобы узнать его снова
    offline     BOOLEAN NOT NULL DEFAULT false,
    client_time TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (store_id, client_key),
    FOREIGN KEY (revision_id, store_id) REFERENCES revisions (id, store_id),
    CHECK (total_after = total_before + amount),
    CHECK (type <> 'SKIP' OR amount = 0),
    CHECK (type NOT IN ('CORRECTION', 'VOID') OR target_id IS NOT NULL)
);
CREATE INDEX operations_rev ON operations (revision_id, id DESC);
CREATE INDEX operations_rev_user ON operations (revision_id, user_id, id DESC);
CREATE INDEX operations_target ON operations (target_id) WHERE target_id IS NOT NULL;
CREATE UNIQUE INDEX one_void ON operations (target_id) WHERE type = 'VOID';

CREATE FUNCTION journal_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'журнал операций нельзя менять или удалять';
END $$;
CREATE TRIGGER operations_locked BEFORE UPDATE OR DELETE ON operations FOR EACH ROW EXECUTE FUNCTION journal_is_append_only();
CREATE TRIGGER operations_no_truncate BEFORE TRUNCATE ON operations FOR EACH STATEMENT EXECUTE FUNCTION journal_is_append_only();

CREATE FUNCTION finished_revision_is_locked() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'finished' THEN
        RAISE EXCEPTION 'завершённую ревизию нельзя менять';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER revisions_locked BEFORE UPDATE OR DELETE ON revisions FOR EACH ROW EXECUTE FUNCTION finished_revision_is_locked();

-- Вторая проверка: сервер сам перечитывает фото, принятое телефоном автоматически.
CREATE TABLE operation_checks (
    operation_id BIGINT PRIMARY KEY REFERENCES operations(id),
    store_id    BIGINT NOT NULL REFERENCES stores(id),
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'match', 'mismatch', 'unreadable', 'resolved')),
    server_value NUMERIC(14,2),
    photo       TEXT,                                   -- имя файла, пусто: фото удалено
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    checked_at  TIMESTAMPTZ
);
CREATE INDEX checks_open ON operation_checks (store_id, status);

CREATE TABLE audit_log (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id    BIGINT NOT NULL REFERENCES stores(id),
    actor_id    BIGINT NOT NULL,
    actor_name  TEXT NOT NULL,
    action      TEXT NOT NULL,
    details     JSONB NOT NULL DEFAULT '{}',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX audit_store ON audit_log (store_id, id DESC);

-- Разделение магазинов на уровне базы: даже запрос с ошибкой не увидит чужой магазин.
-- app.store = номер магазина, в котором идёт работа; 0 = служебный доступ сервера.
DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['invites', 'revisions', 'revision_staff', 'revision_users', 'operations', 'operation_checks', 'audit_log', 'memberships'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY store_only ON %I USING (store_id = NULLIF(current_setting(''app.store'', true), '''')::bigint
                        OR current_setting(''app.store'', true) = ''0'')', t);
    END LOOP;
END $$;
