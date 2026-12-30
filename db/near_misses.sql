-- Near-miss reports for api/near-miss.js. Run once in the Supabase SQL editor (docs/near_miss.md has the steps).
-- Row level security is on with no policies, so the public anon key can't read or write anything;
-- only the server-side secret key used by the API function can.
-- To show a report on the map: Table editor -> near_misses -> tick "approved". To remove one: untick it or delete the row.

create table if not exists public.near_misses (
  id           bigint generated always as identity primary key,
  created_at   timestamptz not null default now(),
  approved     boolean not null default false,
  city         text not null check (city ~ '^[a-z-]{3,30}$'),
  place        text not null check (char_length(place) between 3 and 160),    -- the corner, or "Near <corner>"
  lat          numeric(7,5) not null check (lat between 33.9 and 34.4),       -- the corner, or rounded to about 100 m;
  lon          numeric(8,5) not null check (lon between -118.3 and -117.7),   -- the exact pin never gets here
  kind         text not null check (kind in ('near-miss', 'speeding', 'signal', 'blocked-view', 'other')),
  who          text[] not null default '{}' check (who <@ array['walking', 'biking', 'driving', 'school-kid']),
  time_of_day  text not null check (time_of_day in ('morning', 'midday', 'after-school', 'evening', 'night', 'any')),
  day_type     text not null check (day_type in ('weekday', 'weekend', 'any')),
  note         text check (char_length(note) <= 400),   -- never shown on the site; erased after 180 days
  ip_hash      text  -- salted SHA-256 of the sender's connection, only for the limits; erased after a day
);

alter table public.near_misses enable row level security;

-- Explicit grants: the server key (service_role) needs these; the public roles get nothing, even if RLS were switched off.
revoke all on public.near_misses from anon, authenticated;
grant select, insert, update, delete on public.near_misses to service_role;

create index if not exists near_misses_rate_idx on public.near_misses (ip_hash, created_at);
create index if not exists near_misses_recent_idx on public.near_misses (created_at);
create index if not exists near_misses_public_idx on public.near_misses (approved, city, created_at desc);

-- What gets erased, and when. Called on every report and by the hourly job below.
create or replace function public.tidy_near_misses()
returns void language sql security invoker set search_path = public as $$
  update near_misses set ip_hash = null where ip_hash is not null and created_at < now() - interval '1 day';
  update near_misses set note = null where note is not null and created_at < now() - interval '180 days';
  delete from near_misses where not approved and created_at < now() - interval '365 days';
$$;

-- Limit check + duplicate check + insert in one locked transaction, so parallel posts can't slip past them.
-- Returns 'ok', 'limit' or 'duplicate' (same connection, same corner, same answers, within a day).
create or replace function public.submit_near_miss(p_city text, p_place text, p_lat numeric, p_lon numeric, p_kind text, p_who text[],
                                                   p_time_of_day text, p_day_type text, p_note text, p_ip_hash text,
                                                   p_per_ip int, p_all int)
returns text language plpgsql security invoker set search_path = public as $$
begin
  perform pg_advisory_xact_lock(hashtext('public.near_misses.submit'));
  perform tidy_near_misses();
  if exists (select 1 from near_misses where ip_hash = p_ip_hash and city = p_city and place = p_place and kind = p_kind
             and who = p_who and time_of_day = p_time_of_day and day_type = p_day_type) then
    return 'duplicate';
  end if;
  if (select count(*) from near_misses where ip_hash = p_ip_hash and created_at > now() - interval '1 hour') >= p_per_ip
     or (select count(*) from near_misses where created_at > now() - interval '1 hour') >= p_all then
    return 'limit';
  end if;
  insert into near_misses (city, place, lat, lon, kind, who, time_of_day, day_type, note, ip_hash)
    values (p_city, p_place, p_lat, p_lon, p_kind, p_who, p_time_of_day, p_day_type, nullif(p_note, ''), p_ip_hash);
  return 'ok';
end $$;

revoke all on function public.tidy_near_misses() from public, anon, authenticated;
revoke all on function public.submit_near_miss(text, text, numeric, numeric, text, text[], text, text, text, text, int, int) from public, anon, authenticated;
grant execute on function public.tidy_near_misses() to service_role;
grant execute on function public.submit_near_miss(text, text, numeric, numeric, text, text[], text, text, text, text, int, int) to service_role;

-- Erase on time even when nobody reports anything. Needs the pg_cron extension
-- (Supabase: Database -> Extensions -> pg_cron, or the line below).
create extension if not exists pg_cron;
select cron.schedule('near-misses-tidy', '27 * * * *', $$select public.tidy_near_misses()$$);
