-- Milk Drop is accessed solely through the milkdrop Edge Function.
-- The Data API and browser clients get no privileges on this schema.
create schema milkdrop;
revoke all on schema milkdrop from public, anon, authenticated;

create table milkdrop.accounts (
 id uuid primary key default gen_random_uuid(),
 username text unique not null,
 display_name text not null,
 email text unique,
 phone text unique,
 password_hash text not null,
 kind text not null check (kind in ('customer','driver','admin','farm')),
 supplier uuid references milkdrop.accounts,
 group_id integer,
 last_group integer,
 profile jsonb not null default '{}',
 plans jsonb not null default '[]',
 created date not null default (now() at time zone 'Asia/Kolkata')::date
);
create table milkdrop.groups (
 id integer generated always as identity primary key,
 name text not null,
 owner_id uuid not null references milkdrop.accounts,
 code text unique,
 offered text[] not null default '{cow}',
 unique(owner_id,name)
);
alter table milkdrop.accounts add foreign key(group_id) references milkdrop.groups;
create index on milkdrop.accounts(group_id);
create table milkdrop.sessions (
 digest text primary key,
 account_id uuid not null references milkdrop.accounts,
 active_group integer references milkdrop.groups,
 expires timestamptz not null default now()+interval '7 days'
);
create index on milkdrop.sessions(expires);
create table milkdrop.limits (
 bucket text primary key, count integer not null, until_time timestamptz not null
);
create table milkdrop.removed (
 group_id integer not null references milkdrop.groups,
 customer uuid not null references milkdrop.accounts,
 primary key(group_id,customer)
);
create table milkdrop.messages (
 id bigint generated always as identity primary key,
 group_id integer not null references milkdrop.groups,
 customer uuid not null references milkdrop.accounts,
 sender text not null check(sender in ('driver','customer')),
 body text not null check(length(body) between 1 and 1200),
 sent timestamptz not null default clock_timestamp(),
 seen boolean not null default false
);
create index on milkdrop.messages(group_id,customer,id);
create table milkdrop.news (
 id uuid primary key default gen_random_uuid(),
 group_id integer not null references milkdrop.groups,
 author uuid not null references milkdrop.accounts,
 updated timestamptz not null default now(),
 post jsonb not null
);
create index on milkdrop.news(group_id,updated);
create table milkdrop.stock (
 group_id integer not null references milkdrop.groups,
 day date not null,
 milk text not null check(milk in ('cow','goat','buffalo')),
 litres real not null check(litres>=0),
 primary key(group_id,day,milk)
);
create table milkdrop.deliveries (
 id bigint generated always as identity primary key,
 group_id integer not null references milkdrop.groups,
 customer uuid not null references milkdrop.accounts,
 day date not null,
 milk text not null check(milk in ('cow','goat','buffalo')),
 q real not null check(q>0),
 a real not null default 0 check(a between 0 and q),
 fixed real check(fixed between 0 and q),
 sub boolean not null,
 status text not null default 'Pending' check(status in ('Pending','Delivered','No-show','Skipped','Late cancellation')),
 unique(group_id,customer,day,milk)
);
create index on milkdrop.deliveries(group_id,day,milk);
create table milkdrop.orders (
 id text primary key,
 account_id uuid not null references milkdrop.accounts,
 group_id integer references milkdrop.groups,
 details jsonb not null,
 receipt text unique,
 conflict boolean not null default false
);
create table milkdrop.payments (
 id bigint generated always as identity primary key,
 group_id integer not null references milkdrop.groups,
 customer uuid not null references milkdrop.accounts,
 day date not null,
 amount numeric(12,2) not null,
 reason text not null,
 milk text,
 order_id text not null references milkdrop.orders
);
create index on milkdrop.payments(group_id,customer,day);

-- No client policies. Only the backend database owner operates on these tables.
do $$
declare tbl text;
begin
 for tbl in select tablename from pg_tables where schemaname='milkdrop' loop
  execute format('alter table milkdrop.%I enable row level security',tbl);
 end loop;
end $$;
revoke all on all tables in schema milkdrop from public, anon, authenticated;
revoke all on all sequences in schema milkdrop from public, anon, authenticated;
