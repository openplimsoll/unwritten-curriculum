-- The Unwritten Curriculum: invite-only study store.
-- Run this whole file once in the Supabase SQL editor (Dashboard > SQL editor > New query > Run).
-- Safe to run again: it creates what is missing and replaces the functions.
--
-- Design:
--   * Three tables, all with row level security ON and NO policies.
--     The public (anon) key therefore reads and writes nothing directly.
--   * The study page talks to the database only through the four functions
--     at the bottom. Each one checks the invite token first.
--   * The invite label (the person's name, as the author typed it) lives only
--     in study_invites. Research exports read study_participants and
--     study_trials, which hold no name and no token.

create table if not exists study_participants (
  id            uuid primary key default gen_random_uuid(),
  created_at    timestamptz not null default now(),
  consent_at    timestamptz not null default now(),
  cohort        text not null default '',             -- pilot, test, colleague, panel ... copied from the invite
  items_version text not null default '',
  meta          jsonb not null default '{}'::jsonb,   -- device class, viewport, topic order
  profile       jsonb,                                -- the "about you" answers
  profile_at    timestamptz
);

create table if not exists study_invites (
  token          text primary key check (length(token) between 20 and 64),
  label          text not null default '',            -- private: who the link was sent to
  cohort         text not null default '',
  created_at     timestamptz not null default now(),
  disabled       boolean not null default false,
  participant_id uuid unique,
  first_opened   timestamptz,
  last_seen      timestamptz
);

create table if not exists study_trials (
  id             bigint generated always as identity primary key,
  participant_id uuid not null references study_participants(id) on delete cascade,
  term_id        text not null check (length(term_id) <= 20),
  block          text not null default '' check (length(block) <= 40),
  position       integer not null default 0,
  payload        jsonb not null,                      -- answers, option order, timings, taps
  created_at     timestamptz not null default now(),
  unique (participant_id, term_id)
);

-- Deleting a participant (a withdrawal) frees the invite instead of breaking it.
alter table study_invites drop constraint if exists study_invites_participant_fk;
alter table study_invites add constraint study_invites_participant_fk
  foreign key (participant_id) references study_participants(id) on delete set null;

alter table study_invites      enable row level security;
alter table study_participants enable row level security;
alter table study_trials       enable row level security;

revoke all on study_invites, study_participants, study_trials from anon, authenticated;
grant usage on schema public to anon, authenticated, service_role;
grant select, insert, update, delete on study_invites, study_participants, study_trials to service_role;

-- Internal: lock the invite row and return it fresh, or raise.
-- The row lock lasts for the calling function, so two opens of one link cannot both start.
create or replace function study__invite(p_token text)
returns study_invites
language plpgsql security definer set search_path = public, pg_temp as $$
declare inv study_invites;
begin
  if p_token is null or length(p_token) < 20 or length(p_token) > 64 then
    raise exception 'invalid_invite' using errcode = 'P0001';
  end if;
  update study_invites
     set last_seen = now(), first_opened = coalesce(first_opened, now())
   where token = p_token and not disabled
  returning * into inv;
  if not found then
    raise exception 'invalid_invite' using errcode = 'P0001';
  end if;
  return inv;
end $$;

-- 1. Open the link. Says whether this person has started, and what is done.
create or replace function study_enter(p_token text)
returns jsonb
language plpgsql security definer set search_path = public, pg_temp as $$
declare inv study_invites; done jsonb; p study_participants;
begin
  inv := study__invite(p_token);
  if inv.participant_id is null then
    return jsonb_build_object('status', 'new');
  end if;
  select * into p from study_participants where id = inv.participant_id;
  select coalesce(jsonb_agg(jsonb_build_object(
           'term_id', t.term_id, 'block', t.block,
           'bare', t.payload->>'bare', 'ctx', t.payload->>'ctx', 'knew', t.payload->>'knew')
           order by t.id), '[]'::jsonb)
    into done from study_trials t where t.participant_id = inv.participant_id;
  return jsonb_build_object('status', 'started', 'done', done,
    'profile_done', p.profile is not null, 'topics_order', p.meta->'topics_order');
end $$;

-- 2. Consent given. Creates the anonymous participant row once.
create or replace function study_start(p_token text, p_items_version text, p_meta jsonb)
returns jsonb
language plpgsql security definer set search_path = public, pg_temp as $$
declare inv study_invites; pid uuid;
begin
  inv := study__invite(p_token);
  if inv.participant_id is not null then
    return jsonb_build_object('ok', true);
  end if;
  if p_meta is null or jsonb_typeof(p_meta) <> 'object' or length(p_meta::text) > 2000 then
    raise exception 'bad_shape' using errcode = 'P0001';
  end if;
  insert into study_participants (items_version, meta, cohort)
       values (left(coalesce(p_items_version, ''), 60), p_meta, inv.cohort)
    returning id into pid;
  update study_invites set participant_id = pid where token = p_token;
  return jsonb_build_object('ok', true);
end $$;

-- 3. One card. The first save stores both answers as soon as they exist.
--    A second save for the same word adds only the two reveal taps.
create or replace function study_trial(p_token text, p_term_id text, p_block text, p_position integer, p_payload jsonb)
returns jsonb
language plpgsql security definer set search_path = public, pg_temp as $$
declare inv study_invites; n integer;
begin
  inv := study__invite(p_token);
  if inv.participant_id is null then
    raise exception 'not_started' using errcode = 'P0001';
  end if;
  if p_term_id is null or p_term_id !~ '^[A-Za-z0-9_-]{1,20}$' then
    raise exception 'bad_term' using errcode = 'P0001';
  end if;
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' or length(p_payload::text) > 4000
     or coalesce(p_position, 0) not between 0 and 500 then
    raise exception 'bad_shape' using errcode = 'P0001';
  end if;
  select count(*) into n from study_trials where participant_id = inv.participant_id;
  if n >= 200 then
    raise exception 'too_many' using errcode = 'P0001';
  end if;
  insert into study_trials (participant_id, term_id, block, position, payload)
       values (inv.participant_id, p_term_id, left(coalesce(p_block, ''), 40), coalesce(p_position, 0), p_payload)
  on conflict (participant_id, term_id) do update
     set payload = study_trials.payload || jsonb_strip_nulls(jsonb_build_object(
           'heard', excluded.payload->'heard', 'knew', excluded.payload->'knew', 'rt3', excluded.payload->'rt3'))
   where study_trials.payload->>'knew' is null;
  return jsonb_build_object('ok', true);
end $$;

-- 4. The "about you" answers. Saved once; later calls do not overwrite.
create or replace function study_profile(p_token text, p_profile jsonb)
returns jsonb
language plpgsql security definer set search_path = public, pg_temp as $$
declare inv study_invites;
begin
  inv := study__invite(p_token);
  if inv.participant_id is null then
    raise exception 'not_started' using errcode = 'P0001';
  end if;
  if p_profile is null or jsonb_typeof(p_profile) <> 'object' or length(p_profile::text) > 3000 then
    raise exception 'bad_shape' using errcode = 'P0001';
  end if;
  update study_participants
     set profile = p_profile, profile_at = now()
   where id = inv.participant_id and profile is null;
  return jsonb_build_object('ok', true);
end $$;

revoke all on function study__invite(text) from public, anon, authenticated;
revoke all on function study_enter(text), study_start(text, text, jsonb),
              study_trial(text, text, text, integer, jsonb), study_profile(text, jsonb) from public;
grant execute on function study_enter(text), study_start(text, text, jsonb),
              study_trial(text, text, text, integer, jsonb), study_profile(text, jsonb) to anon, authenticated;
