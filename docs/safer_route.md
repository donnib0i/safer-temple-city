# Lower-crash route: does it work?

## The rules, written down before looking at 2022-2026
1. Fit on 2016-2021 only. Any choice (how hard to weigh crashes, model form) is made inside those years: fit 2016-2019, check 2020-2021.
2. Score = injury crashes that really happened in 2022-2026 on the streets and corners of a route, divided by the vehicles that
   passed there. That is crashes **per trip**, not crashes per street.
3. Every method picks its route for the same trips under the same cap: at most 20% and at most 4 minutes longer than the fastest.
4. Dumb baselines: avoid big roads, fewest left turns, stay on big roads. The bar is the **best** of the three.
5. Pass = lower held-out risk than the best baseline, 95% interval not touching zero, **and** the same direction when the traffic
   volumes are swapped for rough ones (typical volume per kind of road; small streets at half and at double the guess).
   Reason: a wrong volume would be wrong in both the fit and the check, so it could fake a win.
6. Under-counted city-years are left out of both sides, and each city is scaled for crashes with no location.

**Locked before the final run (from 2016-2021 only):** the route's model trusts the counted volumes halfway (log scale) between the count
and the typical volume for that kind of road. Fully trusting them looked best on the main check (30% lower risk than the fastest route)
but almost vanished with rough volumes (4%), so part of that gain was probably errors in the volumes. Halfway had the best worst case.

**Walking, rules written before its run:** same trips-and-cap test, on crashes that hurt a person walking. Nobody counts walkers here, so
"per walk" needs a guess of how many more people walk a big road than a side street: the route's model assumes 4 times, and the check is
repeated at 1 (no difference), 4 and 10 times. Pass = beats the best of "avoid big roads" and "stay on big roads", interval not touching
zero at 4, same direction at 1 and 10. Biking is not tested: no bike volumes and no bike-lane data in the model.
