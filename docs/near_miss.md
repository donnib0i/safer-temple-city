# Near-miss reports: setup, approving, deleting

The code is done and switched **off** (`config/near_miss.json`). Nothing here has been run for you. About 20 minutes.

```
SQL in Supabase  ->  3 settings in Vercel  ->  switch on + build  ->  deploy  ->  send one test report, approve it, delete it
```

## Turn it on

**1. Make the table (Supabase).** Use a project you own; the one for Safer Temple City's reviews works, the tables don't touch each other.
- [ ] supabase.com -> your project -> **SQL Editor** -> New query
- [ ] Paste all of `db/near_misses.sql` -> **Run**. It should say "Success". If it stops at `pg_cron`: Database -> Extensions ->
      turn on `pg_cron`, then run it again (running it twice is fine).
- [ ] Table Editor -> `near_misses` is there, empty, and says RLS is enabled.

**2. Add 3 settings (Vercel).** Project **safer-sgv** (not safer-temple-city) -> Settings -> Environment Variables -> **Production** only:

| Name | Value |
|---|---|
| `SUPABASE_URL` | Supabase -> Project Settings -> Data API -> Project URL |
| `SUPABASE_SECRET_KEY` | Supabase -> Project Settings -> API Keys -> a **secret** key (`sb_secret_...`). Never the publishable one, never in the repo or a chat |
| `NEAR_MISS_SALT` | any long random string (30+ characters from a password manager). Don't change it later |

**3. Switch it on, build, deploy.**
- [ ] `config/near_miss.json` -> `{"on": true}`, commit
- [ ] `python scripts/build_sgv_site.py`, then link + deploy with the two `npx vercel` commands in PROGRESS.md (Dec 28 entry)

**4. Prove it works before telling anyone.**
- [ ] `https://<site>/api/near-miss` says `"open":true`. If it says false, the SQL or a setting is missing, and the site shows no form.
- [ ] On your phone: send a report, see "Got it", find the row in Supabase.
- [ ] Tick `approved`, wait 2 minutes, open that city's map -> Layers -> "Neighbor reports, not verified".
- [ ] Delete the test row.

**Turn it off:** remove `NEAR_MISS_SALT` in Vercel and redeploy. The form and every button disappear; saved reports stay in Supabase.
To take the code off the site too, set the switch to `false` and build.

## Approve
Supabase -> Table Editor -> `near_misses` -> tick **approved** -> save. It shows within about 2 minutes. Untick to hide it again.
There's no email alert, so check once a week. Before ticking:
- Does it sound like something that happened on a street? Leave jokes and rants unticked.
- Several reports at one corner in one day can be one person. Approve one.
- The note is never public, so a rude note can still be a real report. If it names a person, blank the `note` cell.

Unticked reports are deleted after a year, so you can just ignore bad ones.

## Delete a report when someone asks
People don't leave a name, so ask them: which corner, what kind, about which day. Table Editor -> filter `place` and `created_at` ->
right-click the row -> Delete. If you can't tell which row is theirs, untick the likely ones, blank their notes, and say so.
**You need somewhere for people to ask**: the site has no contact address yet.

## What is stored, and for how long

| Stored | Example | Public if approved? | Kept |
|---|---|---|---|
| City + nearest corner | `Peck Rd & Valley Blvd` | yes | until you delete it (unapproved: 1 year) |
| Point: the corner, or rounded to about 100 m when it's over 120 m from one | `34.06329, -118.02727` | yes | same |
| What happened | `speeding` | yes | same |
| Date and time it was sent | | month only | same |
| Who was at risk, time of day, kind of day | `walking`, `after-school`, `weekday` | no | same |
| Note, up to 300 characters | | **never** | 180 days |
| Scrambled connection code (salted hash) | | never | about 1 day |

- The exact pin is turned into a corner on our server **before** anything is saved. "Use my location" runs in the browser, only when tapped.
- Emails, phone numbers and California-style plates are cut out of notes. Names can't be caught that way, so read before you share anything.
- Vercel and Supabase keep their own short-lived server logs, which can include IP addresses. We don't control those.
- Approved reports are never added to a crash count, a ranking or a risk score, and there is no "most reported corner" list: a few people could fake it.

If this table changes, change the privacy note too (`site_src/sgv_near_miss/copy/en.json`). `tests/test_near_miss.py` checks they agree on time limits.

## Limits
5 reports an hour per connection, 120 an hour in all, and the same report from the same connection counts once a day. A school's wifi is
one connection, so a class doing this together will hit the limit; raise `PER_IP_HOUR` in `api/near-miss.js` for the day.

## Try it on this computer (no accounts, nothing leaves the PC)
```
python scripts/build_sgv_site.py --near-miss
node scripts/api_dev.js                            # leave open; reports go to cache/near_miss_dev.json
python scripts/serve.py 8124 site-sgv              # http://127.0.0.1:8124/report/
```
Set `"approved": true` on a report in that file to see it on the map. Without `api_dev.js` running you see what the public sees when storage is off.

## City contacts
`site_src/sgv_near_miss/city_contacts.json`: where "Tell the city too" points, the page it came from, and the date checked. Recheck twice a year.
Rule: if a number isn't on the city's own page, it doesn't go in.

## Other languages
Copy `copy/en.json` to `es.json`, `zh-hant.json` or `vi.json` and have a fluent person translate it. Only English is wired up; adding a
second page is a small change in `scripts/near_miss_pages.py`. Don't publish a machine translation as finished.
