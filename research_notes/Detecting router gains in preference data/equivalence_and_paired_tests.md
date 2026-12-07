# Claiming "no meaningful difference" rigorously: equivalence testing and paired tests for a router vs. an always-strongest-model baseline

Case under study (from the assignment): 7,487 held-out Chatbot Arena pairwise human-preference comparisons, clustered by prompt. Per-comparison score: 1 if the chosen model was preferred, 0.5 for a tie, 0 for a loss. Router minus baseline gain = +0.03 points per 100 comparisons, 95% cluster-bootstrap CI -0.52 to +0.59. The router switches away from the baseline on 9.2% of comparisons (about 686 of 7,487). On those, the router scored about 50.1% and the baseline about 49.9%.

Convention: every calculation marked **[own calc]** is mine, not from a source. It uses a normal approximation backed out of the reported CI: SE ≈ (0.59 + 0.52) / (2 × 1.96) ≈ **0.283 points per 100** **[own calc]**. A real analysis should recompute these numbers from the bootstrap replicates (percentile intervals) rather than from this approximation.

Source-access caveat: I read the full text of Lakens (2017) on PMC. For Dietterich (1998), Dror et al. (2018), Berg-Kirkpatrick et al. (2012), Koehn (2004), Greenland et al. (2016), Schuirmann (1987), Kruschke (2018) and Durkalski et al. (2003), I could not extract the full text in this environment (PDF rendering failed, and PMC returned a CAPTCHA). Claims about those papers come from abstracts, publisher and indexing pages, and search summaries, plus standard textbook statements of the methods. They are marked where that matters.

---

## 1. Why "not significant" ≠ "no effect", and how to frame a null result

### Takeaway
A CI of -0.52 to +0.59 that includes zero shows only that the data are *compatible* with zero. On its own it is not evidence that the effect is zero. A null claim needs either a pre-stated equivalence margin that the CI falls inside, or an explicit statement of which effect sizes the data rule out. The right framing is: "the data rule out router gains or losses larger than about ±0.6 points per 100 comparisons." The wrong framing is: "the router has no effect."

### Cited Findings
- Altman & Bland (BMJ 1995; 311:485) argue that trials without a significant difference are often wrongly called "negative". They say such a trial usually shows an *absence of evidence* of a difference rather than evidence of no difference, and that small trials often lack power to detect worthwhile differences. — [Altman & Bland 1995, BMJ (PMC)](https://pmc.ncbi.nlm.nih.gov/articles/PMC2550545/); [PubMed record of the 2004 follow-up letter noting the title's 1983 origin](https://pubmed.ncbi.nlm.nih.gov/14988165/)
- Greenland, Senn, Rothman, Carlin, Poole, Goodman & Altman (Eur J Epidemiol 2016; 31:337–350) list 25 common misinterpretations of P values, CIs and power. They treat the P value as a measure of *compatibility* between the data and the whole statistical model, not just the null hypothesis. They argue that estimating effect sizes with their uncertainty matters more than a significant/non-significant split. — [Greenland et al. 2016, Springer (open access)](https://link.springer.com/article/10.1007/s10654-016-0149-3); [PMC4877414](https://pmc.ncbi.nlm.nih.gov/articles/PMC4877414/)
  - The specific misinterpretations relevant here are: "a non-significant P value means the null is true or supported", "a CI containing the null supports the null", and post hoc ("observed") power being used to interpret a null. They are among the 25, but I could not fetch the full text to quote the item numbers (see Gaps).
- Lakens (2017): "It is not possible to conclude there is no effect when" p > α, because the test may have lacked power. A result can be "undetermined": not statistically different from zero *and* not statistically equivalent. — [Lakens 2017, Soc Psychol Personal Sci (PMC5502906)](https://pmc.ncbi.nlm.nih.gov/articles/PMC5502906/)

### Inferences
- **[own calc]** Minimum detectable effect (MDE). With SE ≈ 0.283, a two-sided α = .05 test at 80% power detects a true effect of about 2.80 × 0.283 ≈ **0.79 points per 100**. The study was therefore well powered against gains of about 0.8 points per 100 or more, and poorly powered against gains of about 0.3 or less. This "sensitivity" statement is legitimate. It should be reported in place of post hoc observed power, which Greenland et al. list as a misinterpretation.
- Suggested framing: "The router's gain over always choosing the stronger model was +0.03 points per 100 comparisons (95% CI -0.52 to +0.59). Effects larger than about ±0.6 points per 100 are incompatible with the data. At a pre-specified margin of ±X, the two policies are statistically equivalent (TOST p = …)."
- The point estimate (+0.03) should not be read as "the router is slightly better". The interval is almost symmetric around zero.

### Gaps
- Exact item numbers and wording of Greenland et al.'s misinterpretations about "non-significance supports the null" and "post hoc power" were not checked (PMC served a CAPTCHA). Check them in the open-access Springer PDF before quoting.

---

## 2. Equivalence and non-inferiority testing (TOST, SESOI, ROPE) applied to CI -0.52 to +0.59

### Takeaway
TOST at α = .05 declares equivalence if the **90%** CI lies inside ±Δ. The approximate 90% CI here is **-0.44 to +0.50 points per 100** **[own calc]**. So equivalence holds for any symmetric margin Δ ≥ about 0.50: easily at ±1 (TOST p ≈ 0.0003), only barely at ±0.5 (p ≈ 0.048), and not at ±0.25. The margin must be justified (a SESOI), ideally pre-registered. Otherwise the conclusion can be steered by choosing the bound after seeing the CI.

### Cited Findings
- **Origin of TOST.** Schuirmann (1987), *J Pharmacokinet Biopharm* 15:657–680, compared the Two One-Sided Tests procedure with the "power approach" (a non-significant test plus ≥ 80% power). TOST gives the same conclusion as Westlake's approach based on the usual (shortest) 1 − 2α CI. At α = .05 it had uniformly better properties than the power approach in most cases. — [Schuirmann 1987, DOI 10.1007/BF01068419](https://doi.org/10.1007/BF01068419); [Zenodo copy](https://zenodo.org/record/1232484)
- **Bioequivalence practice.** Bioequivalence is shown when the 90% two-sided CI lies within log-scale bounds of ±ln 1.25 (±0.2231). — [arXiv 2306.06698, "On the Confidence Intervals in Bioequivalence Studies"](https://arxiv.org/html/2306.06698v1)
- **Lakens (2017)** on TOST: "When both these one-sided tests can be statistically rejected, we can conclude that" the effect lies within the bounds. It uses "A 90% confidence interval (CI; 1 − 2α) … instead of a 95% CI (1 − α) because two one-sided tests" are performed. There are four possible outcomes: equivalent and not different; different and not equivalent; different *and* equivalent (a trivially small but detectable effect); and undetermined. — [Lakens 2017 (PMC5502906)](https://pmc.ncbi.nlm.nih.gov/articles/PMC5502906/)
- **Lakens (2017) on choosing bounds.** "By far the best solution would be for researchers to specify their SESOI." Without theoretical or practical bounds, a fallback is to use "the smallest effect size they have sufficient power to detect", and "the maximum sample size you are willing to collect implicitly determines your SESOI". Abstracts that claim equivalence should state the bounds. — [Lakens 2017 (PMC5502906)](https://pmc.ncbi.nlm.nih.gov/articles/PMC5502906/)
- **Lakens, Scheel & Isager (2018)**, AMPPS 1(2):259–269, is a tutorial on how to set the SESOI (theoretical predictions, practical or cost-benefit thresholds, resource-based bounds) and how to perform and report equivalence tests. Software: the TOSTER R package. — [Lakens, Scheel & Isager 2018, DOI 10.1177/2515245918770963](https://doi.org/10.1177/2515245918770963); [TOSTER vignette (CRAN)](https://cran.r-project.org/web/packages/TOSTER/vignettes/IntroductionToTOSTER.html)
- **Bayesian alternative.** Kruschke (2018), AMPPS 1(2):270–280, sets out the HDI+ROPE decision rule. If the 95% highest-density interval lies entirely inside a region of practical equivalence (ROPE) around the null, the null value is "accepted for practical purposes". If it lies entirely outside, the null is rejected. Otherwise, no decision is made. The ROPE limits depend on the practical purpose. — [Kruschke 2018, DOI 10.1177/2515245918771304](https://doi.org/10.1177/2515245918771304); [author copy (IU ScholarWorks)](https://scholarworks.iu.edu/dspace/items/bada026d-fe1b-4f53-ad5b-db6e8bf99711); [bayestestR ROPE documentation](https://easystats.github.io/bayestestR/articles/region_of_practical_equivalence.html)
- **Non-inferiority.** Reporting standards are in the CONSORT extension for non-inferiority and equivalence trials (Piaggio et al., JAMA 2012; 308:2594–2604). The margin should be pre-specified and justified. — [Piaggio et al. 2012, JAMA](https://jamanetwork.com/journals/jama/fullarticle/1487502); [EQUATOR network listing](https://www.equator-network.org/?p=7626)

### Inferences: applying the methods to the router numbers (all **[own calc]**, normal approximation, SE = 0.283)
- 90% CI ≈ 0.03 ± 1.645 × 0.283 = **[-0.44, +0.50]** points per 100.

| Symmetric margin ±Δ (points / 100 comparisons) | 90% CI inside? | TOST p (max of the two one-sided p) | Approx. posterior P(\|gain\| < Δ), flat prior | HDI+ROPE (95% HDI -0.52 to +0.59) |
|---|---|---|---|---|
| ±0.25 | No | 0.22 | 0.62 | Undecided |
| ±0.50 | Barely (upper limit 0.496) | 0.048 | 0.92 | Undecided (HDI exceeds ROPE) |
| ±0.60 | Yes | 0.022 | 0.96 | Accept (HDI ⊂ ROPE, just) |
| ±0.75 | Yes | 0.0055 | 0.99 | Accept |
| **±1.00** | **Yes** | **0.0003** | **0.9996** | **Accept** |
| ±2.00 | Yes | < 1e-11 | ≈1 | Accept |

- **Smallest symmetric margin that can be declared** at α = .05 (TOST): Δ ≈ **0.50 points per 100**. Using the Kruschke 95% HDI instead, it is about 0.59 (the larger absolute end of the 95% interval).
- **Non-inferiority reading** ("the router is not worse than the baseline by more than Δ"):
  - One-sided α = .05: the lower 90% limit is -0.44, so non-inferiority holds for any Δ > 0.44.
  - CONSORT-style one-sided α = .025: the lower 95% limit is -0.52, so non-inferiority holds for Δ > 0.52.
  - The router cannot be shown to be *superior*: the lower limit is below 0.
- **Rescaling the margin to the switched subset.** All the difference comes from the 9.2% of comparisons where the policies disagree. An overall margin of ±1 point per 100 therefore allows the router to win or lose by up to about ±10.9 points per 100 on its switched comparisons (1 / 0.092). A margin chosen only on the overall scale can hide a large per-decision effect. A pre-registered margin should be justified on both scales: the overall scale (what a user experiences) and the per-switch scale (whether routing decisions are any good).
- **Recommended SESOI rationale for this setting.** Options from Lakens et al. (2018):
  - (a) a practical threshold, e.g., the win-rate gain that would justify the router's added cost or latency;
  - (b) the resource-based bound, which here is about the MDE of 0.8 points per 100 at 80% power;
  - (c) a benchmark-noise bound, e.g., typical Arena win-rate differences between adjacent leaderboard ranks.
  - Whichever is chosen, it must be fixed before looking at the test split (see section 4).
- **Caveat.** These numbers rely on a normal approximation to the cluster bootstrap. For the actual claim, take the 5th and 95th percentiles of the bootstrap replicates for the 90% interval. Also report the TOST p-values computed as the share of replicates beyond each bound, or use the bootstrap-t method.

### Gaps
- I could not read the full text of Lakens et al. (2018) or Kruschke (2018), so their specific SESOI-setting examples and default ROPE recommendations (Kruschke's ±0.1 SD default for standardized effects comes from a search summary) are not quoted directly.
- The CONSORT 2012 margin wording was not verified verbatim.
- I found no published SESOI for Chatbot Arena win-rate differences. Any margin here would be a new, author-justified choice.

---

## 3. Paired tests for two policies on the same items: McNemar, sign test, paired bootstrap; ties and clustering

### Takeaway
The router and the baseline are evaluated on the same comparisons. On the about 91% of comparisons where they choose the same model, their scores are identical, so those comparisons carry no information about the difference. On a switched comparison the two policies pick *opposite* sides of the same human vote. The router's score is therefore s and the baseline's is 1 − s, and the paired difference is +1 (router win), -1 (router loss), or 0 (tie). This is exactly the discordant-pair structure that McNemar's test and the exact sign test condition on. The appropriate primary test is a sign or McNemar test on non-tie switched comparisons, adjusted for clustering by prompt (or a paired cluster bootstrap, which the team already uses). Every version gives roughly p ≈ 0.9 here **[own calc]**.

### Cited Findings
- **Dietterich (1998)**, *Neural Computation* 10(7):1895–1923, reviewed five approximate tests for comparing two classifiers. It found McNemar's test had low Type I error. For algorithms that can be run only once (a single fixed train/test split), it recommends McNemar's test. Its 5×2cv paired t-test is recommended when algorithms can be run 10 times. The paired t-test on resampled or 10-fold CV differences had elevated Type I error. — [Dietterich 1998, author PDF](https://web.engr.oregonstate.edu/~tgd/publications/dietterich-approximate-statistical-tests-nc1998.pdf); [DOI 10.1162/089976698300017197](https://doi.org/10.1162/089976698300017197); [abstract (mlanthology)](https://mlanthology.org/neco/1998/dietterich1998neco-approximate/)
  - McNemar's statistic as standardly stated, and used in Dietterich: χ² = (|n01 − n10| − 1)² / (n01 + n10), compared with χ²(1) (critical value 3.841 at α = .05). Here n01 and n10 are the items one classifier gets right and the other wrong. Items where the two agree (n00, n11) do not enter the statistic. The test reflects test-set sampling variability only, not retraining variability. *(The formula is standard; I did not extract the paper text to quote it verbatim.)*
- **Koehn (2004)**, EMNLP, introduced bootstrap resampling of the test set to judge whether a difference between two MT systems reflects a real quality difference, with paired comparisons on the same resampled sentences. — [Koehn 2004, ACL Anthology](https://aclanthology.org/W04-3250/); [PDF mirror](https://aclanthology.org/www.mt-archive.info/EMNLP-2004-Koehn.pdf)
- **Berg-Kirkpatrick, Burkett & Klein (2012)**, EMNLP-CoNLL, pp. 995–1005. They studied the paired bootstrap empirically across NLP tasks: how often a metric gain of a given size is significant, and how significance levels vary with test-set factors such as domain. They found the paired bootstrap's significance estimates hold within a test domain but do not reliably carry over to other domains. — [Berg-Kirkpatrick et al. 2012, ACL Anthology D12-1091](https://aclanthology.org/D12-1091/); [PDF](https://nlp.cs.berkeley.edu/pubs/BergKirkpatrick-Burkett-Klein_2012_Significance_paper.pdf) *(the domain-transfer result comes from the paper's known conclusions; I could not extract its text in this session)*
- **Dror, Baumer, Shlomov & Reichart (2018)**, ACL, pp. 1383–1392. They surveyed ACL and TACL 2017 empirical papers and found significance testing often ignored or misused. They propose a protocol for choosing tests: parametric tests (paired t-test) when the metric's distribution assumptions hold, otherwise non-parametric tests such as the sign test, Wilcoxon, McNemar for paired binary outcomes, or sampling-based tests (paired bootstrap, permutation/randomization). — [Dror et al. 2018, ACL Anthology P18-1128](https://aclanthology.org/P18-1128/) *(protocol details are from the abstract and the paper's known structure; full text not extracted)*
- **Clustering.** The standard McNemar test assumes independent pairs. When several pairs come from the same unit (here, the same prompt), the variance must be adjusted. Durkalski, Palesch, Lipsitz & Rust (Stat Med 2003; 22:2417–2428) proposed a method-of-moments variance adjustment to McNemar's test for clustered matched-pair data. Alternatives include Obuchowski (1998), Eliasziw, and Yang. All are implemented in the R package `clust.bin.pair`. — [Durkalski et al. 2003, PubMed](https://pubmed.ncbi.nlm.nih.gov/12872299/); [clust.bin.pair (CRAN)](https://cran.r-project.org/web/packages/clust.bin.pair/refman/clust.bin.pair.html)

### Inferences: applying the methods to the router numbers (all **[own calc]**)
- **Structural identity.** On a switched comparison the two policies chose the two different models in the same human vote. So router score + baseline score = 1 on that comparison. This explains why the reported 50.1% and 49.9% sum to 100%. On agreed comparisons the difference is exactly 0.
  - Overall gain = 0.092 × (2 × router score on switched − 1).
  - Check: 0.092 × (2 × 0.501 − 1) × 100 ≈ 0.018 points per 100, against the reported 0.03. The gap is consistent with 50.1/49.9 being rounded: 0.03 / 0.092 ≈ 0.33 points per 100 on switched, i.e., about 50.16% vs 49.84%.
- **Net wins.** Sum of paired differences ≈ 0.0003 × 7,487 ≈ **2.2**. The router wins only about 2 more switched comparisons than it loses (n+ − n− ≈ 2).
- **Ties (0.5 scores).** A tie on a switched comparison gives a paired difference of 0. For McNemar or the sign test, the standard choice is to drop ties and test n+ against n−, i.e., the router's win rate among decisive switched comparisons against 0.5. The mean-difference bootstrap keeps ties as zeros, which shrinks the effect but does not bias its sign. Both treatments should be pre-specified. Reporting n+, n−, and n0 directly is the most transparent option.
- **Implied number of decisive switched comparisons.** Under independence, SE of the overall mean difference = √(n+ + n−) / 7,487. Matching that to the bootstrap SE of 0.283 per 100 gives n+ + n− ≈ (0.00283 × 7,487)² ≈ **449**, so about 237 of the 686 switched comparisons (about 35%) would be ties. If clustering inflates the variance, the true decisive count is smaller. These counts should be read from the data, not inferred.
- **McNemar / sign test.**
  - z = (n+ − n−) / √(n+ + n−) ≈ 2 / √449 ≈ 0.09, two-sided p ≈ 0.92.
  - Across plausible decisive counts of 300–686, p ranges from 0.91 to 0.94.
  - Router win rate among decisive switches ≈ 0.502, with 95% CI about ±0.046 (≈ 0.456 to 0.548) under independence.
  - On this subset scale, a ±1-point overall margin corresponds to a decisive-switch win rate of roughly 0.5 ± 0.083 (1 / 0.092 / 100 / 2 × 7,487 / 449, approx.). The CI fits inside that, so the equivalence conclusion is consistent across scales.
- **Clustering by prompt.** The reported bootstrap SE (0.283) almost exactly matches the independence-based SE implied by about 449 decisive switches. This suggests little within-prompt correlation among switched comparisons, possibly because most prompts contribute only one switched comparison. That is plausible, but it should be checked by comparing cluster-bootstrap and iid-bootstrap SEs. Durkalski-adjusted McNemar is the analytic counterpart of the cluster bootstrap.
- **Why condition on discordant pairs.** Conditioning on switched comparisons does not change the test of the overall difference; it is the same hypothesis. It does make the effective sample size explicit: about 450–690 informative comparisons, not 7,487. This explains why the overall CI is ±0.55 points even though N is large. It also shows that **power to detect a router gain is limited by switch rate × decisive rate**.
- **Recommended test set** for a pre-registered analysis:
  1. Primary: paired cluster bootstrap (prompt-level resampling) of the overall mean score difference, with 90% CI for TOST and 95% CI for estimation.
  2. Confirmatory: Durkalski-adjusted McNemar (or exact sign test if clusters are mostly singletons) on decisive switched comparisons.
  3. Descriptive: n+, n−, n0 on switched comparisons, and the router's win rate on switches with its CI.
- **Caution on selection.** Analysing only switched comparisons is valid because the router decides to switch from the prompt and models, *before* the human vote. Conditioning on a pre-outcome variable does not bias the paired comparison. Conditioning on anything defined after the vote would.

### Gaps
- Verbatim text of Dietterich, Dror et al., Berg-Kirkpatrick et al. and Koehn was not extracted (the PDF tools were unavailable). Formulae and recommendations follow the abstracts and standard statements of the methods.
- No source found that specifically treats McNemar or sign tests with three-valued (win/tie/loss) preference outcomes in LLM evaluation. Dropping ties is the classical sign-test convention, but I did not locate a primary citation for it in this session.
- Actual counts n+, n−, n0 and the cluster-size distribution among switched comparisons are not in the brief. The 449 / 237 split above is a back-calculation, not data.

---

## 4. Pre-registration: fixing the primary metric and margin before seeing test data

### Takeaway
An equivalence claim is only credible if the margin (SESOI), the primary metric, the tie handling, the clustering unit and the test were fixed before the held-out split was examined. With this CI, choosing the margin afterwards could make the claim come out either way: ±0.4 fails, ±0.5 barely passes, ±1 passes easily.

### Cited Findings
- Lakens (2017): "In randomized controlled trials, it is expected that equivalence bounds are prespecified", and "By far the best solution would be for researchers to specify their SESOI". The bounds should appear wherever equivalence is claimed. — [Lakens 2017 (PMC5502906)](https://pmc.ncbi.nlm.nih.gov/articles/PMC5502906/)
- CONSORT extension for non-inferiority and equivalence trials (Piaggio et al. 2012): the margin should be specified in advance and justified, and the analysis populations and the stability of conclusions across them reported. — [Piaggio et al. 2012, JAMA](https://jamanetwork.com/journals/jama/fullarticle/1487502)
- Dror et al. (2018) found that significance testing in ACL/TACL 2017 papers was often absent or misapplied, and argue the choice of test should follow a principled protocol rather than convenience. — [Dror et al. 2018](https://aclanthology.org/P18-1128/)
- Lakens, Scheel & Isager (2018) give procedures for justifying the SESOI *before* data collection. — [Lakens et al. 2018](https://doi.org/10.1177/2515245918770963)

### Inferences
- A minimal pre-registration for this router study would record:
  - primary metric (mean per-comparison score difference, ties = 0.5);
  - unit of resampling (prompt);
  - equivalence margin with a stated rationale (e.g., ±1 point per 100 overall, also expressed as a per-switch win-rate margin);
  - α = .05 TOST via 90% cluster-bootstrap CI;
  - secondary tests (clustered McNemar on decisive switches);
  - the frozen held-out split (7,487 comparisons) and router configuration;
  - a rule that router hyperparameters are not tuned on the test split.
- If the margin was not pre-registered, report the full equivalence curve: the smallest Δ declarable at each α, which is about 0.50 here. That lets readers apply their own SESOI. Frame the result as "equivalence at any margin ≥ 0.5 points per 100" rather than picking one post hoc.
- If any threshold or router setting was tuned on these 7,487 comparisons, the CI is optimistic for the router, and a fresh held-out split is needed for a confirmatory claim.

### Gaps
- I did not fetch a general pre-registration reference in ML evaluation. Candidates are Nosek et al. 2018, "The preregistration revolution", PNAS, https://doi.org/10.1073/pnas.1708274114, and NLP/ML-specific pre-registration workshops. These URLs were not verified in this session.
- CONSORT 2012 verbatim margin wording was not retrieved.
