# Related work (verified references)

Every entry below was confirmed to exist by web search on Dec 23 2026 (link = where it was confirmed).
Items marked **check** have a detail (page range / issue) taken from memory, not from the search result: confirm on the DOI page before submitting.

| # | Reference | Why it's in the paper | Link |
|---|---|---|---|
| 1 | AASHTO (2010). *Highway Safety Manual*, 1st ed. (3 vols; Part B network screening, Part C predictive SPFs, EB). | The method we follow: SPF + EB expected crash frequency. Note a 2nd edition is in progress. | https://www.highwaysafetymanual.org/Pages/About.aspx · https://highways.dot.gov/safety/data-analysis-tools/hsm/hsm-implementation-guide-managers/1-introduction-highway-safety |
| 2 | Hauer, E., Harwood, D. W., Council, F. M., Griffith, M. S. (2002). Estimating Safety by the Empirical Bayes Method: A Tutorial. *Transportation Research Record* 1784. doi:10.3141/1784-16. **check** pages (126–131). | The EB weight formula w = 1/(1 + αμ) we use. | https://journals.sagepub.com/doi/10.3141/1784-16 |
| 3 | Hauer, E. (1997). *Observational Before-After Studies in Road Safety*. Pergamon. | Regression to the mean; EB foundations. | https://shop.elsevier.com/books/observational-before-after-studies-in-road-safety/hauer/978-0-08-043053-9 |
| 4 | Persaud, B., Lyon, C. (2007). Empirical Bayes before–after safety studies: lessons learned from two decades of experience and future directions. *Accident Analysis & Prevention* 39, 546–555. doi:10.1016/j.aap.2006.09.009. | EB as accepted state of practice; the follow-on step (before-after once fixes are built). | https://www.pubmed.gov/17081487/ |
| 5 | Lord, D., Mannering, F. (2010). The statistical analysis of crash-frequency data: A review and assessment of methodological alternatives. *Transportation Research Part A* 44(5), 291–305. doi:10.1016/j.tra.2010.02.001. | Why NB (overdispersion) and what the alternatives are. | https://trid.trb.org/View/917816 |
| 6 | Cheng, W., Washington, S. (2005). Experimental evaluation of hotspot identification methods. *Accident Analysis & Prevention* 37(5), 870–881. | Closest prior evidence that EB beats simple ranking for hotspot ID (simulation). Ours is a real-data, out-of-time version. | https://trid.trb.org/View/760269 |
| 7 | Preston, H., Storm, R., Dowds Bennett, J., Wemple, B. (2013). *Systemic Safety Project Selection Tool*. FHWA-SA-13-019. | Systemic (risk-factor) screening; frames the "SPF only" baseline. | https://highways.dot.gov/safety/data-analysis-tools/systemic/systemic-safety-project-selection-tool |
| 8 | USDOT. Safe Streets and Roads for All (SS4A) grant program ($5B, FY2022–26, Bipartisan Infrastructure Law). | Policy motivation: data-driven Action Plans for small cities. | https://www.transportation.gov/grants/SS4A |
| 9 | Caltrans (2026). *Local Roadway Safety Manual*, v1.8 (HSIP). | California HSIP context; what local agencies are told to do. | https://dot.ca.gov/-/media/dot-media/programs/local-assistance/documents/hsip/2026/lrsm2026final.pdf |
| 10 | UC Berkeley SafeTREC. Transportation Injury Mapping System (TIMS), SWITRS geocoded. | Temple City data source. | https://tims.berkeley.edu/about.php |
| 11 | California Highway Patrol. California Crash Reporting System (CCRS) open data (replaced public iSWITRS, Jan 2025). | Data source for the 20 SGV cities. | https://lab.data.ca.gov/dataset/ccrs · https://www.chp.ca.gov/iswtrs |
| 12 | Boeing, G. (2017). OSMnx: New methods for acquiring, constructing, analyzing, and visualizing complex street networks. *Computers, Environment and Urban Systems* 65, 126–139. doi:10.1016/j.compenvurbsys.2017.05.004. | Intersection geometry from OSM. | https://arxiv.org/abs/1611.01890 |

## Gaps to fill before submitting (not searched yet)
- A citation for **why the SWITRS/TIMS KSI share jumps after 2017** (the repo's hypothesis is the move to the newer injury codes 5/6/7). Without a source, the paper must keep calling it "consistent with a coding change."
- Recent **ML-for-crash-risk** papers (gradient boosting / deep learning on crash + OSM data) so a reviewer sees we know the ML side. Pick 2–3 recent ones from TRR or *Accident Analysis & Prevention*.
- Literature on **SPFs without AADT** (surrogate exposure, road class as proxy) — the main methodological weakness.
- TRB uses **Chicago author-date** references; main.tex is close but should be redone with a .bib file.
