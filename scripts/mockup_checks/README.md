Browser checks for `mockups/` (uses the Edge already on the PC). Run from the repo root:

    npm i --no-save --prefix scripts/mockup_checks playwright-core
    node scripts/mockup_checks/act.mjs                      # filter counts = data, tap, Escape, full screen, keyboard, reduced motion
    mkdir -p outputs/shots && node scripts/mockup_checks/shot.mjs mockups outputs/shots [a|b|c]   # phone + desktop screenshots

The built Safer SGV site (after `scripts/build_sgv_site.py`, with `scripts/serve.py 8123 site-sgv` running):

    node scripts/mockup_checks/site.mjs http://127.0.0.1:8123 outputs/shots home el-monte pasadena   # checks + phone/desktop screenshots
    node scripts/mockup_checks/local.mjs http://127.0.0.1:8123 outputs/shots schools commute schools/willard-f-payne-elementary commute/valley-blvd   # school + road pages, print = one page


"Report a near-miss" (build with `--near-miss`, run `node scripts/api_dev.js` and `scripts/serve.py 8124 site-sgv`). It empties `cache/near_miss_dev.json` first:

    node scripts/mockup_checks/near_miss.mjs http://127.0.0.1:8124 outputs/near_miss
