-- Reviews table for api/reviews.js. Run once in the Supabase SQL editor.
-- Row level security is on with no policies, so the public anon key can't read or write anything;
-- only the server-side secret key used by the API function can.
-- To publish a review: Table editor -> reviews -> tick "approved". To remove one: untick it or delete the row.

create table if not exists public.reviews (
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  name        text check (char_length(name) <= 40),
  role        text not null check (role in ('parent', 'caregiver', 'older-adult', 'neighbor', 'other')),
  text        text not null check (char_length(text) between 5 and 600),  -- 10 for most languages, 5 for Chinese (checked in the API)
  lang        text not null default 'en' check (lang in ('en', 'zh-hant', 'zh-hans', 'vi', 'es')),
  approved    boolean not null default false,
  ip_hash     text  -- salted SHA-256 of the sender's connection, only for the hourly limit; erased after a day
);

alter table public.reviews enable row level security;

-- Explicit grants: newer Supabase projects may not auto-grant new public tables to the API roles.
-- The server key (service_role) needs these; the public roles get nothing, even if RLS were ever switched off.
revoke all on public.reviews from anon, authenticated;
grant select, insert, update, delete on public.reviews to service_role;

create index if not exists reviews_rate_idx on public.reviews (ip_hash, created_at);
create index if not exists reviews_recent_idx on public.reviews (created_at);
create index if not exists reviews_public_idx on public.reviews (approved, created_at desc);

-- Limit check + insert in one locked transaction, so parallel posts can't slip past the hourly limits.
-- Also erases connection hashes older than a day. Returns 'ok' or 'limit'.
create or replace function public.submit_review(p_name text, p_role text, p_text text, p_lang text, p_ip_hash text,
                                                p_per_ip int, p_all int)
returns text language plpgsql security invoker set search_path = public as $$
begin
  perform pg_advisory_xact_lock(hashtext('public.reviews.submit'));
  update reviews set ip_hash = null where ip_hash is not null and created_at < now() - interval '1 day';
  if (select count(*) from reviews where ip_hash = p_ip_hash and created_at > now() - interval '1 hour') >= p_per_ip
     or (select count(*) from reviews where created_at > now() - interval '1 hour') >= p_all then
    return 'limit';
  end if;
  insert into reviews (name, role, text, lang, ip_hash) values (nullif(p_name, ''), p_role, p_text, p_lang, p_ip_hash);
  return 'ok';
end $$;

revoke all on function public.submit_review(text, text, text, text, text, int, int) from public, anon, authenticated;
grant execute on function public.submit_review(text, text, text, text, text, int, int) to service_role;

-- Erase connection hashes older than a day every hour, even when nobody posts. Needs the pg_cron extension
-- (Supabase: Database -> Extensions -> pg_cron, or the line below).
create extension if not exists pg_cron;
select cron.schedule('reviews-erase-ip-hash', '17 * * * *',
  $$update public.reviews set ip_hash = null where ip_hash is not null and created_at < now() - interval '1 day'$$);
