Browser checks for `mockups/` (uses the Edge already on the PC). Run from the repo root:

    npm i --no-save --prefix scripts/mockup_checks playwright-core
    node scripts/mockup_checks/act.mjs                      # filter counts = data, tap, Escape, full screen, keyboard, reduced motion
    mkdir -p outputs/shots && node scripts/mockup_checks/shot.mjs mockups outputs/shots [a|b|c]   # phone + desktop screenshots
