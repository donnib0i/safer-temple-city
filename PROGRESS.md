# Safer Temple City: progress

Live: https://www.safer-temple-city.com (Vercel, static site in `site/` + `api/reviews.js`)

## Done
- Crash map + risk model, 5 languages (en, es, vi, zh-hans, zh-hant)
- Reviews: `api/reviews.js` → Supabase `reviews` table (env set on Vercel Nov 19–22). 0 real reviews as of Dec 6.
- PR #4: email alert code for new reviews (merged, but **not switched on**; see Blockers)
- PR #5 (share cards, share button, flyer PDF, sitemap, hreflang, analytics): preview checked Dec 6, all good
- Vercel Web Analytics turned on in the project (0 data until PR #5 ships the script)

## Next
1. **Merge PR #5** → production deploys → check `/sitemap.xml`, `/og-en.png`, `/safer-temple-city-flyer.pdf` return 200
2. Test a link preview (paste the URL in iMessage) and check Vercel Analytics shows a visit
3. Turn on review email alerts (below)
4. Then the distribution push: WeChat post (Control Center #457), bigger flyer run. Analytics has to be live first, or the push can't be measured.

## Blockers
- Review email alerts: Vercel is missing `RESEND_API_KEY` + `REVIEW_NOTIFY_TO`. Make a Resend account, add both with
  `vercel env add <NAME> production`, redeploy. Without a verified domain, `REVIEW_NOTIFY_TO` must be the Resend account's own email.
- Until then, new reviews only show up in Supabase → Table editor → `reviews` (tick `approved` to publish).
