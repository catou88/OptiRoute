# Power, Minimum Detectable Effect, and Sample Size for Paired, Clustered Router-vs-Baseline Comparisons

Case: a router is compared with an "always pick the globally stronger chatbot" baseline on N = 7,487 held-out Chatbot Arena pairwise comparisons, clustered by prompt. Per comparison the score is 1 if the chosen model won, 0.5 for a tie, and 0 for a loss. Observed gain: +0.03 points per 100 comparisons. 95% cluster-bootstrap CI: -0.52 to +0.59. Switch rate: s = 9.2%. The per-item difference d_i is exactly 0 on the 90.8% of comparisons where the router agrees with the baseline.

Calculations marked **[CALC]** are mine. They use only the numbers above and the cited formulas, computed in Python with exact normal quantiles (z_0.975 = 1.95996, z_0.80 = 0.84162).

---

## Q1. MDE formula at 80% power and alpha = 0.05, clustering, and worked numbers for this case

### Takeaway
MDE ≈ (z_{1-α/2} + z_{1-β}) × SE ≈ 2.80 × SE. The cluster bootstrap SE is about 0.283 points per 100, so the current MDE is about **0.79 points per 100 comparisons**. Detecting +0.5 needs about **18,800** comparisons (2.5× the current set). Detecting +1 needs about **4,700**, so the current set has about 94% power for it. Detecting +2 needs about **1,200**. These estimates hold only if the new data have the same switch rate, tie mix and clustering structure. The observed +0.03 is far below the MDE: the result is a null, not evidence of "no effect" larger than about 0.8.

### Cited Findings
- J-PAL's power guide defines the MDE as "the smallest effect that, if true, has (1-β)% chance of producing an estimate that is statistically significant" at level α, and attributes this definition to Bloom (1995). — [J-PAL, Power calculations](https://www.povertyactionlab.org/resource/power-calculations)
- The J-PAL guide gives MDE = (t_{1-κ} + t_{α/2}) · sqrt( (1/(P(1-P))) · σ²/N ) for individual randomization. κ is the Type II error rate and P is the treated share. The 1/(P(1-P)) term belongs to two-arm designs. In a paired design the same idea becomes MDE = multiplier × SE(mean of the paired difference). — [J-PAL](https://www.povertyactionlab.org/resource/power-calculations)
- With clustering, J-PAL multiplies the variance by the design effect (1 + (m-1)ρ), where m is the average cluster size and ρ is the ICC. Example: with m = 50 and ICC = 0.07 the MDE doubles and the required sample size quadruples. — [J-PAL](https://www.povertyactionlab.org/resource/power-calculations)
- Bloom (1995), "Minimum Detectable Effects: A Simple Way to Report the Statistical Power of Experimental Designs," *Evaluation Review* 19(5):547–556. Per the search snippet of the PDF, the one-sided α = .05 multipliers are about 2.49 at 80% power, 2.93 at 90% power and 2.17 at 70% power. A U.S. Dept. of Education presentation of Bloom's approach states MDE = 2.80·SE for a two-sided test. I could not machine-read the scanned PDF to confirm the two-sided row myself. — [Bloom 1995 PDF (UCI mirror)](https://sites.uci.edu/gduncan/files/2021/03/Bloom-MDES-Eval-Rev-1995-Bloom.pdf); [RePEc record](https://econpapers.repec.org/RePEc:sae:evarev:v:19:y:1995:i:5:p:547-556); [ED.gov presentation (archived)](https://webarchive.library.unt.edu/web/20090510073234/http://www.ed.gov/offices/OUS/PES/Day2Sessions1_2.pdf)
- Miller (2024), "Adding Error Bars to Evals," applies the same formulas to LLM evals:
  - sample size n = (z_{α/2} + z_β)² · (ω² + σ²_A/K_A + σ²_B/K_B) / δ² (Eq. 9)
  - MDE δ = (z_{α/2} + z_β) · sqrt((ω² + σ²_A/K_A + σ²_B/K_B)/n) (Eq. 10)
  - ω² = Var(x_A) + Var(x_B) − 2Cov(x_A, x_B) is the variance of the paired per-question difference.
  - Worked example: α = 0.05, β = 0.2, δ = 0.03, ω² = 1/9 gives n ≈ 969.

  — [Miller 2024, arXiv:2411.00640](https://arxiv.org/html/2411.00640v1)
- Miller gives a paired-and-clustered SE: SE = (1/n)·( Σ_c Σ_i Σ_j (d_{i,c} − d̄)(d_{j,c} − d̄) )^{1/2}, which sums cross-products within clusters. He reports that "the cluster adjustment in our real-world example is far from trivial (up to 3X)." — [Miller 2024](https://arxiv.org/html/2411.00640v1)
- Cameron & Miller (2015) give the Moulton/Kloek variance-inflation result. Default OLS variance is inflated by roughly 1 + ρ_x·ρ_u·(N̄_g − 1). The inflation grows with the within-cluster correlation of the regressor, the within-cluster correlation of the error, and the cluster size. There is "no cluster problem" if either correlation is 0 or cluster size is 1. — [Cameron & Miller 2015, JHR 50(2):317–372 (author PDF)](https://cameron.econ.ucdavis.edu/research/Cameron_Miller_JHR_2015_February.pdf); [journal page](https://jhr.uwpress.org/content/50/2/317)
- Cameron & Miller advise basing inference on cluster-robust SEs when the number of clusters is large. They define "few" clusters as anything from "less than 20 to less than 50 clusters in the balanced case, and even more clusters in the unbalanced case." — [Cameron & Miller 2015](https://cameron.econ.ucdavis.edu/research/Cameron_Miller_JHR_2015_February.pdf)
- Card et al. (2020) report that small test sets leave most comparisons with state-of-the-art models underpowered. Their estimated 80%-power MDEs are:

  | GLUE task | Test items | MDE |
  |---|---|---|
  | WNLI | 147 | +5.26 pts |
  | MRPC | 1,725 | +1.62 pts |
  | SST-2 | 1,821 | +1.02 pts |
  | QQP | 390,965 | +0.11 pts |

  Average reported improvements on MRPC (0.63) and SST-2 (0.57) were below the MDE, and only "46%" of comparisons would have predicted adequate power. Typical MT test sets of 2,000 sentences have about 75% power to detect 1 BLEU. — [Card et al. 2020, EMNLP](https://aclanthology.org/2020.emnlp-main.745); [arXiv/ar5iv](https://ar5iv.labs.arxiv.org/html/2010.06595)

### Inferences
**[CALC] SE and MDE now**
- SE ≈ (0.59 − (−0.52)) / (2 × 1.96) = 1.11 / 3.92 = **0.283 points per 100** (0.00283 in score units). This assumes the bootstrap CI is roughly symmetric and normal, which it is (it is centred near +0.03).
- Multiplier = 1.960 + 0.842 = 2.802. **MDE = 2.802 × 0.283 = 0.79 points per 100.**

**[CALC] Required N for a target gain δ**
SE scales as 1/sqrt(N) when the cluster structure is unchanged (same comparisons per prompt and ICC), so N_req = 7,487 × (0.793 / δ)².

| Target gain δ (pts per 100) | N required (comparisons) | Power with current N = 7,487 |
|---|---|---|
| 0.5 | ≈ 18,850 | ≈ 42% |
| 1.0 | ≈ 4,710 | ≈ 94% |
| 2.0 | ≈ 1,180 | ≈ 100% |

The 0.5 row is 2.5× the current set.

**[CALC] Effective per-comparison SD**
SD_eff = 0.00283 × sqrt(7,487) ≈ 0.245, so variance ≈ 0.060. This already includes any design effect, because the bootstrap resampled whole prompts. With extra data, the effective sample is N / DEFF, so collecting more comparisons per existing prompt yields less than collecting new prompts when the ICC > 0.

**[CALC] Design effect**
DEFF = 1 + (m̄ − 1)·ICC, using J-PAL's notation. The design effect can be estimated directly as DEFF = (cluster-bootstrap SE / naive iid paired SE)². This step was not computed because the iid SE was not provided; it is a one-line check on the data.

Clusters here are prompts and number in the thousands, well beyond Cameron & Miller's "few clusters" zone. Cluster-robust or pairs-cluster-bootstrap SEs should therefore be reliable.

### Gaps
- I could not read Bloom's scanned Table 1 directly. The 2.80 two-sided multiplier is confirmed by the formula (1.96 + 0.84) and by J-PAL, Miller and the ED.gov slides, not by my own reading of Bloom's two-sided row.
- I did not fetch Cohen (1988), *Statistical Power Analysis for the Behavioral Sciences*, or Kohavi, Tang & Xu (2020), *Trustworthy Online Controlled Experiments*. No claims here rest on them. Both are standard sources for the same z-sum formula and for the "n ≈ 16σ²/δ²" rule of thumb from Kohavi et al., but I have not verified the latter rule against the source text.
- The number of prompts and the distribution of comparisons per prompt are not given, so the ICC and DEFF cannot be computed here.

---

## Q2. How the 9.2% switch rate shapes power

### Takeaway
Because d_i = 0 whenever the router agrees with the baseline, all the signal and all the noise come from switched items:
- gain = s × μ_s, where μ_s is the mean gain per switched comparison
- Var(d) ≈ s × E[d² | switched] − (s·μ_s)²

The test is effectively a paired sign/McNemar-type test on about 690 discordant items. At s = 9.2%, an overall gain of 1 point per 100 requires the router to beat the baseline by about 10.9 points per 100 on the switched items. An overall gain of 0.5 requires about 5.4 points per 100 on switched items. The observed result implies a switched-item gain of only about +0.33 per 100.

### Cited Findings
- Card et al. (2020) note that power for comparing two classifiers on the same test set (McNemar's test) depends on the test-set size, the expected accuracy difference, and the expected agreement rate P_a, meaning the proportion of examples where both models have the same outcome. Worked example: at n = 500, with 90% agreement and a 2-point improvement, "the power of this test is approximately 0.25." With 2,000 examples power is "nearly 80%." At 97.5% agreement, 500 examples would suffice. — [Card et al. 2020 (ar5iv)](https://ar5iv.labs.arxiv.org/html/2010.06595)
- Miller (2024) states that the paired-difference variance is Var(unpaired) − 2Cov(x_A, x_B)/n. He calls pairing "a 'free' reduction in estimator variance" and recommends the paired SE "wherever practicable." — [Miller 2024](https://arxiv.org/html/2411.00640v1)

### Inferences
**[CALC] Decomposition**
- d_i ∈ {−1, 0, +1} on switched items: a tie gives 0.5 − 0.5 = 0, a win for the router's pick gives +1, and a loss gives −1. All agreeing items have d_i = 0.
- Mean: E[d] = s·μ_s, with μ_s = P(win | switch) − P(loss | switch).
- Variance: Var(d) = s·(1 − t_s) − (s·μ_s)², where t_s is the tie rate on switched items.
- Observed: μ_s = 0.0003 / 0.092 ≈ **0.0033** (+0.33 points per 100 switched comparisons).

**[CALC] Consistency check against the observed SE**
- With no ties on switched items, the iid SD would be sqrt(0.092) = 0.303 and the SE would be 0.35 points per 100. The observed cluster SE is 0.283 points per 100, with SD_eff² = 0.060.
- Solving 0.092·(1 − t_s) ≈ 0.060 gives (1 − t_s) ≈ 0.65, i.e. an implied tie rate of about 35% on switched items, if clustering is negligible.
- If DEFF > 1, the implied tie rate would be even higher. This is a checkable prediction: compute t_s directly from the data. It also explains why ties *help* power here, since they add no variance.

**[CALC] Sample size expressed in switched items**
- Approximately n_switched ≈ (2.80)² · (1 − t_s) / μ_s².
- For μ_s = 0.109 (an overall gain of 1 point per 100) and 1 − t_s = 0.65: n_switched ≈ 7.84 × 0.65 / 0.0119 ≈ 430. Then N ≈ 430 / 0.092 ≈ 4,670, consistent with the 4,710 in Q1.

**[CALC] Check against Card et al.'s example**
- Card's example: 10% disagreement, a 2-point gain so μ_s = 0.2, and no ties.
- My formula gives n_switched ≈ 7.84 × 0.96 / 0.04 ≈ 188, so N ≈ 1,880.
- Computed power is 0.29 at n = 500 and 0.81 at n = 2,000. This closely matches Card's simulated about 0.25 and "nearly 80%," so the approximation is credible.

**Implications**
1. For a fixed per-switch quality μ_s, the z-statistic grows like sqrt(N·s)·μ_s / sqrt(1 − t_s). Doubling the switch rate at the same μ_s raises z by sqrt(2), about 1.41.
2. The reverse also holds. Raising the switch rate by routing marginal items, where μ_s ≈ 0, dilutes the gain linearly while adding variance.
3. Report μ_s and its CI on the switched subset alongside the overall gain. That is where the decision lives. Note that s is itself a data-dependent quantity, but it is known for the test set. The switched subset is defined by the router's choice, not by the outcomes, so conditioning on it is legitimate.
4. Pairing is already exploited: the baseline and the router share each vote on agreeing items. This is why the variance is about s·(1 − t_s) rather than about 2 × 0.25.

### Gaps
- The actual tie rate on switched items and the actual DEFF were not given. The 35% figure is an inference that needs checking on the data.
- The Arena "both bad" vs "tie" coding was not checked. If "both bad" is scored differently from 0.5 / 0.5, the d ∈ {−1, 0, 1} decomposition still holds as long as both policies receive the same score on a tie.

---

## Q3. Variance-reduction methods relevant here

### Takeaway
The gains available:
- **Pairing:** already used, and the largest lever.
- **Stratification by switched/not switched:** no further gain, because agreeing items have exactly zero variance already.
- **Control variates (CUPED-style) or prediction-powered inference using a model-predicted win probability:** can cut variance by a factor of (1 − ρ²) without bias, if the predictor is fit on separate data.
- **Replacing realized votes with predicted probabilities entirely:** removes vote noise but changes the estimand and introduces model bias.
- **Inference:** use a cluster (by prompt) bootstrap or cluster-robust SE. With thousands of prompts, both are reliable.

### Cited Findings
- Deng, Xu, Kohavi & Walker (WSDM 2013), CUPED, uses pre-experiment data to reduce metric variability and so improve sensitivity. Using the same metric from the pre-period typically gives the largest variance reduction. The method was validated on Bing experiments. — [Deng et al. 2013, exp-platform](https://exp-platform.com/cuped/)
- A 2023 follow-up frames CUPED as "augmentation." It extends the method to ratio and percentile metrics and to in-experiment data. — [arXiv:2312.02935](https://arxiv.org/html/2312.02935v1)
- J-PAL: covariates "may be useful to reduce the residual variance of the outcome variable." Stratification "will typically reduce the residual variance … increasing power," with gains depending on the covariate–outcome correlation. If that correlation is zero, there is no gain. — [J-PAL](https://www.povertyactionlab.org/resource/power-calculations)
- Miller (2024) on reducing within-question noise:
  - Resampling K answers per question reduces the conditional variance term σ²/K.
  - When possible, "the conditional variance can be removed by analyzing next-token probabilities" (Var(μ̂) = Var(p)/n).
  - Increasing K stops helping once σ²/K is small relative to Var(x).

  — [Miller 2024](https://arxiv.org/html/2411.00640v1)
- Angelopoulos, Bates, Fannjiang, Jordan & Zrnic (2023), "Prediction-powered inference" (*Science* 382:669–674), combine many model predictions with a smaller set of true labels to correct the predictions' bias. This yields valid confidence intervals. Extensions include PPI++. — [arXiv:2301.09633](https://arxiv.org/abs/2301.09633); [PPI++ arXiv:2311.01453](https://arxiv.org/abs/2311.01453)
- Cameron & Miller (2015) discuss the pairs cluster bootstrap, which resamples whole clusters. For few clusters they recommend the wild cluster bootstrap, citing Monte Carlo evidence from Cameron, Gelbach & Miller (2008) on better rejection rates. — [Cameron & Miller 2015](https://cameron.econ.ucdavis.edu/research/Cameron_Miller_JHR_2015_February.pdf)

### Inferences
**[CALC] Control variate / CUPED**
- Let X_i be a covariate fit without using the test votes, for example a held-out reward model's predicted P(router's pick beats baseline's pick) minus 0.5, or that prediction × 2 − 1. X_i is zero on agreeing items.
- Estimator: d̃_i = d_i − θ(X_i − X̄), with θ = Cov(d, X)/Var(X).
- Then Var(d̃) = Var(d)(1 − ρ²), so the MDE scales by sqrt(1 − ρ²):

| Correlation ρ | MDE (pts per 100) | N needed for δ = 0.5 |
|---|---|---|
| 0.3 | 0.76 | ≈ 17,150 |
| 0.5 | 0.69 | ≈ 14,140 |
| 0.7 | 0.57 | ≈ 9,610 |

- Because d is noisy (a single human vote), a realistic ρ between a predicted win probability and a realized vote is modest. Even a perfect probability model has ρ² = Var(p-based difference) / Var(d), which is bounded by vote noise.

**Model-based (predicted-probability) estimates vs realized votes**
- Averaging predicted win probabilities instead of votes is the analogue of Miller's "next-token probabilities." It removes the Bernoulli vote noise E[p(1 − p)] from the variance, potentially a large reduction.
- The catch: the estimand becomes "gain according to the model," which is biased if the model is miscalibrated on the switched items. This is a real risk, because the router likely selects items using a similar model.
- PPI or control variates keep realized votes as ground truth and use the model only for variance reduction. In a fully labeled test set, PPI reduces to a control variate. It adds more power only if extra unlabeled prompts, with router/baseline choices but no votes, are available.

**Stratification**
- Post-stratifying on "switched vs not" gives no gain, because the non-switched stratum is already exactly zero.
- Useful strata are *within* the switched set, for example by category, which model pair was switched to, or prompt length. These help only if μ_s or the variance differs across strata.

**Bootstrap**
- Resample prompts (clusters) with replacement and keep all of a prompt's comparisons together. This is what was done.
- With thousands of prompt clusters, pairs-cluster bootstrap, cluster-robust (CR1) SEs and Miller's Eq. 8 should agree closely. A wild cluster bootstrap is unnecessary here.
- Reporting the iid vs clustered SE ratio documents the DEFF.

**Design-stage levers beyond estimation**
- More votes on the *switched* prompts would help. Votes on agreeing prompts are worthless for this contrast: they contribute exactly zero signal and zero variance. That is roughly an 11× efficiency gain over collecting Arena comparisons at random, assuming targeted collection is possible.
- Within a cluster, repeated votes on the same switched prompt reduce vote noise. As with Miller's K-resampling, their value diminishes once vote noise is small relative to between-prompt variance and the ICC.

### Gaps
- I did not find a published source applying CUPED or PPI specifically to LLM routers or Chatbot Arena votes. The application above is my inference.
- I did not fetch the full CUPED PDF. Its θ formula and (1 − ρ²) result are the standard control-variate result and are described here from the method's framing, not quoted.

---

## Q4. Sequential testing / optional stopping, and multiple comparisons

### Takeaway
Repeatedly checking the CI while adding data, and stopping when it excludes zero, inflates the false-positive rate unless you use a pre-planned group-sequential or "always-valid" method. Trying many routers or thresholds on the same 7,487 items and reporting the best inflates the apparent gain (winner's curse) and the Type I error. With a Bonferroni correction over K = 10 variants, the MDE rises from 0.79 to about 1.03 points per 100. Thresholds should be tuned on a separate validation split, with one pre-specified comparison on the test split.

### Cited Findings
- Johari, Pekelis & Walsh: standard p-values assume the experimenter will not continuously monitor the test. They propose "always valid" p-values and confidence intervals that keep Type I error control under any data-dependent stopping time, and extend this to multiple testing in the sequential setting. The method was deployed at Optimizely. Published in *Operations Research* 70(3) (2022). — [arXiv:1512.04922](https://arxiv.org/abs/1512.04922); [RePEc (Oper. Res.)](https://econpapers.repec.org/RePEc:inm:oropre:v:70:y:2022:i:3:p:1806-1821)
- Card et al. (2020) recommend running power analyses *before* evaluation, choosing test-set size from the minimum effect of interest, and releasing predictions so that others can do power calculations. — [Card et al. 2020](https://ar5iv.labs.arxiv.org/html/2010.06595)

### Inferences
**[CALC] Bonferroni-adjusted MDE (two-sided, family α = 0.05, 80% power)**

| Variants K | Multiplier z_{1−0.025/K} + 0.842 | MDE (pts per 100) | N for δ = 0.5 | N for δ = 1.0 |
|---|---|---|---|---|
| 5 | 3.42 | 0.97 | ≈ 28,000 | ≈ 7,000 |
| 10 | 3.65 | 1.03 | ≈ 32,000 | ≈ 8,000 |
| 20 | 3.86 | 1.09 | ≈ 35,900 | ≈ 9,000 |
| 50 | 4.13 | 1.17 | ≈ 41,000 | ≈ 10,300 |

Bonferroni is conservative when variants are highly correlated, which they will be: thresholds of one router switch on nested item sets. A max-statistic cluster bootstrap captures that correlation and gives a less conservative familywise test. This is my recommendation; I did not find a source specific to this setting.

**Optional stopping**
If more Arena data are added in batches and the CI is re-checked each time, either:
- pre-register a fixed target N from the table in Q1, or
- use always-valid / mixture-SPRT confidence sequences (Johari et al.) or a group-sequential alpha-spending plan.

The size of the inflation depends on the number of looks. I did not retrieve a source giving specific numbers, so none are stated here.

**Selection on the test set**
If the 9.2% switch threshold was chosen by looking at test-set outcomes, the +0.03 estimate is optimistically biased and the CI is anti-conservative. Even so, it is null here. The clean fix is a three-way split (train / threshold-tuning / test), or nested cross-fitting with the cluster bootstrap at the prompt level so that no prompt straddles splits.

### Gaps
- I found no source quantifying false-positive inflation from peeking specifically for Arena-style evaluations. The classical group-sequential literature (e.g., Armitage et al. 1969; Pocock; O'Brien–Fleming) was not fetched, so no specific inflation figures are given.
- I did not retrieve Benjamini–Hochberg (FDR) sources. FDR control is an alternative to Bonferroni when many variants are screened, but it is not cited here.
