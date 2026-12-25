-- База экономики DUSHANBE DRIVE (PostgreSQL 14+). Деньги — целые игровые сомони.
-- Главное правило: баланс меняется только вместе со строкой в ledger, в одной транзакции. Журнал нельзя править и стирать.
create table if not exists players (
  id bigserial primary key, tg_id bigint unique, name text not null, balance integer not null default 0 check (balance >= -1000), xp integer not null default 0, rep integer not null default 50,
  job text, state jsonb not null, frozen boolean not null default false, flags integer not null default 0, online_at timestamptz not null default now(), created_at timestamptz not null default now());
create index if not exists players_job on players (job) where job is not null;
create table if not exists sessions (token_hash bytea primary key, player_id bigint not null references players on delete cascade, expires_at timestamptz not null);
create table if not exists ledger (id bigserial primary key, player_id bigint not null references players on delete restrict, amount integer not null check (amount <> 0), kind text not null, note text not null default '', ref text, balance_after integer not null, at timestamptz not null default now());
create index if not exists ledger_player on ledger (player_id, id desc);
create index if not exists ledger_day on ledger (at, kind);
-- повтор запроса (обрыв связи, двойное нажатие) возвращает прежний ответ и ничего не проводит второй раз
create table if not exists requests (player_id bigint not null references players on delete cascade, key text not null, reply jsonb not null, at timestamptz not null default now(), primary key (player_id, key));
create table if not exists work_log (id bigserial primary key, player_id bigint not null references players on delete cascade, job text not null, title text not null, quality real not null, seconds integer not null, norm integer not null, pay integer not null, client_id bigint, boss_id bigint, at timestamptz not null default now());
create index if not exists work_log_job on work_log (job, at);
create index if not exists work_log_player on work_log (player_id, at desc);
-- услуги между игроками: деньги клиента лежат в резерве, пока работа не сделана
create table if not exists orders (id bigserial primary key, client_id bigint not null references players on delete cascade, kind text not null, detail jsonb not null default '{}', price integer not null check (price > 0), status text not null default 'wait' check (status in ('wait','taken','done','reserve','cancel')), worker_id bigint references players on delete set null, stars integer, created_at timestamptz not null default now(), taken_at timestamptz, done_at timestamptz);
create index if not exists orders_wait on orders (kind, id) where status = 'wait';
create unique index if not exists orders_one on orders (client_id, kind) where status in ('wait','taken');
-- люди в бизнесе игрока
create table if not exists vacancies (id bigserial primary key, owner_id bigint not null references players on delete cascade, biz_id integer not null, job text not null, mult real not null check (mult between 0.8 and 1.6), places integer not null default 1, open boolean not null default true, at timestamptz not null default now());
create table if not exists staff (player_id bigint primary key references players on delete cascade, owner_id bigint not null references players on delete cascade, biz_id integer not null, job text not null, mult real not null, since timestamptz not null default now());
create table if not exists shifts_plan (player_id bigint not null references players on delete cascade, job text not null, starts timestamptz not null, came boolean, primary key (player_id, starts));
create table if not exists notices (id bigserial primary key, player_id bigint not null references players on delete cascade, text text not null, seen boolean not null default false, at timestamptz not null default now());
create index if not exists notices_new on notices (player_id) where not seen;
create table if not exists reports (id bigserial primary key, from_id bigint not null references players on delete cascade, about_id bigint references players on delete set null, ref text, text text not null, status text not null default 'new' check (status in ('new','work','right','wrong')), decision text, admin text, at timestamptz not null default now(), closed_at timestamptz);
create table if not exists alarms (id bigserial primary key, player_id bigint references players on delete cascade, kind text not null, detail jsonb not null default '{}', at timestamptz not null default now(), closed boolean not null default false);
create table if not exists settings (key text primary key, value jsonb not null, by text not null, at timestamptz not null default now());
create table if not exists admin_log (id bigserial primary key, admin text not null, action text not null, target text, detail jsonb not null default '{}', at timestamptz not null default now());
-- крупная выдача или изъятие денег: предлагает один администратор, подтверждает другой
create table if not exists adjustments (id bigserial primary key, player_id bigint not null references players on delete restrict, amount integer not null check (amount <> 0), reason text not null, by text not null, confirmed_by text, at timestamptz not null default now(), check (confirmed_by is null or confirmed_by <> by));
create or replace function no_change() returns trigger language plpgsql as $$ begin raise exception 'журнал нельзя менять'; end $$;
do $$ begin
  if not exists (select 1 from pg_trigger where tgname = 'ledger_fixed') then create trigger ledger_fixed before update or delete on ledger for each row execute function no_change(); end if;
  if not exists (select 1 from pg_trigger where tgname = 'admin_log_fixed') then create trigger admin_log_fixed before update or delete on admin_log for each row execute function no_change(); end if;
end $$;

-- вход по логину (приложение на телефоне). Пароль хранится только как scrypt со своей солью.
create table if not exists accounts (player_id bigint primary key references players on delete cascade, login text not null unique, salt bytea not null, hash bytea not null, fails integer not null default 0, locked_until timestamptz, created_at timestamptz not null default now());
-- анкета и внешность героя; возраст не храним — только отметка «18 и старше»
create table if not exists profiles (player_id bigint primary key references players on delete cascade, first text not null, last text not null, adult boolean not null default false, city text not null default '', area text not null default '', home jsonb, look jsonb not null default '{}', updated_at timestamptz not null default now());
-- где игрок вышел из игры и его личное состояние (сытость, силы, права). Денег здесь нет.
create table if not exists saves (player_id bigint primary key references players on delete cascade, x real, z real, yaw real, car jsonb, life jsonb, at timestamptz not null default now());
create table if not exists blocks (player_id bigint not null references players on delete cascade, other_id bigint not null references players on delete cascade, at timestamptz not null default now(), primary key (player_id, other_id), check (player_id <> other_id));
-- предложения между игроками: вещь или машина в обмен на игровые деньги. Проводится одной операцией.
create table if not exists offers (id bigserial primary key, from_id bigint not null references players on delete cascade, to_id bigint not null references players on delete cascade, kind text not null check (kind in ('car','item')), what text not null, n integer not null default 1 check (n > 0), price integer not null check (price >= 0), status text not null default 'wait' check (status in ('wait','done','no','cancel')), at timestamptz not null default now(), check (from_id <> to_id));
create index if not exists offers_to on offers (to_id) where status = 'wait';
create index if not exists offers_from on offers (from_id) where status = 'wait';
create table if not exists chat_log (id bigserial primary key, player_id bigint not null references players on delete cascade, channel text not null, text text not null, at timestamptz not null default now());
create index if not exists chat_log_at on chat_log (at);
