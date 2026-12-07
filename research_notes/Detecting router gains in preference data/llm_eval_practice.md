# How LLM-Evaluation and LLM-Routing Papers Establish Statistically Significant Differences (with focus on pairwise human-preference data)

Context for the report writer: the project tests whether a prompt-aware router (choosing between two chatbots per prompt) beats always choosing the globally stronger chatbot, on 7,487 held-out Chatbot Arena comparisons. Observed gain +0.03 points per 100 (95% CI -0.52 to +0.59), router switches on 9.2% of prompts.

## 1. Miller (2024), "Adding Error Bars to Evals" (Anthropic, arXiv 2411.00640)

### Takeaway
Miller treats an eval as an experiment on questions drawn from a super-population. He gives five recommendations: CLT standard errors, clustered SEs, variance reduction, paired question-level differences, and power analysis. He also gives an explicit sample-size / minimum-detectable-effect (MDE) formula. Its worked example needs about 1,000 questions to detect a 3-point accuracy difference with 80% power.

### Cited Findings
- Framing: evaluation questions are treated as "drawn from an unseen super-population". The paper gives formulas for analyzing eval data, measuring differences between two models, and planning an evaluation experiment. — [arXiv abs](https://arxiv.org/abs/2411.00640)
- The five numbered recommendations:
  1. Compute CLT standard errors of the mean.
  2. Use clustered SEs when questions come in related groups.
  3. Reduce variance by resampling answers and by using next-token probabilities.
  4. When comparing two models, analyze question-level paired differences rather than population-level summaries.
  5. Use power analysis to check whether an eval can test the hypothesis of interest.

  — [arXiv HTML v1](https://arxiv.org/html/2411.00640v1)
- SE = sqrt(Var(s)/n). For binary scores, SE = sqrt(p(1-p)/n). The 95% CI is mean ± 1.96·SE. Bootstrapping is called unnecessary when the CLT applies, unless "a complicated sampling scheme or estimator is being used." — [arXiv HTML](https://arxiv.org/html/2411.00640v1)
- Clustered SE adds the within-cluster cross-products: SE_clustered = sqrt(SE_CLT² + (1/n²)·Σ_c Σ_i Σ_{j≠i}(s_ic − s̄)(s_jc − s̄)).
  - Examples given: DROP, QuAC, RACE, SQuAD (several questions per passage) and MGSM (translated copies of the same question).
  - In the paper's example, the clustered SE was up to about 3× the naive SE, so naive SEs are anti-conservative.

  — [arXiv HTML](https://arxiv.org/html/2411.00640v1)
- Paired comparison:
  - SE_paired = sqrt(SE_A² + SE_B² − 2·SE_A·SE_B·Corr(s_A, s_B)), equivalent to the SE of question-level differences.
  - Pairing helps whenever the two models agree on which questions are hard.
  - Example correlations: 0.50 (MATH), 0.64 (HumanEval), 0.37 (MGSM).
  - Miller recommends reporting pairwise differences, their SEs, 95% CIs, and the score correlations.

  — [arXiv HTML](https://arxiv.org/html/2411.00640v1)
- Power and sample size:
  - n = (z_{α/2} + z_β)² · (ω² + σ_A²/K_A + σ_B²/K_B) / δ²
  - MDE δ = (z_{α/2} + z_β) · sqrt((ω² + σ_A²/K_A + σ_B²/K_B)/n)
  - Here ω² = Var(x_A) + Var(x_B) − 2Cov(x_A, x_B), σ² is the within-question (sampling) variance, and K is the number of samples per question.
  - Worked example: ω² = 1/9, δ = 0.03, α = 0.05, 80% power gives n ≈ 969, so the paper recommends at least about 1,000 questions for new evals.
  - Second example: n = 198 with K raised from 1 to 10 lowers the MDE from about 13.2% to 7.5%.

  — [arXiv HTML](https://arxiv.org/html/2411.00640v1)
- Variance reduction: resample K answers per question and compute the SE over question-level means, not by pooling all K·n answers. Do not lower the temperature to cut variance. — [arXiv HTML](https://arxiv.org/html/2411.00640v1)

### Inferences
- Applied to the project, the router-vs-baseline comparison is naturally paired, because both policies are evaluated on the same held-out prompt. On the 90.8% of prompts where the router picks the same model as the baseline, the paired difference is exactly 0. All of the variance and all of the signal come from the 9.2% of switched prompts. The paired SE is therefore dominated by about 690 switched comparisons (0.092 × 7,487), not 7,487.
- Using Miller's MDE logic with the project's own CI: half-width ≈ 0.55 points/100 implies SE ≈ 0.28. The 80%-power MDE is then ≈ 2.8 × 0.28 ≈ 0.79 points per 100 prompts. The observed +0.03 is about 26× smaller than the MDE. Detecting a true +0.03 at 80% power would need roughly (0.79/0.03)² × 7,487 ≈ 5 million comparisons. This is my own back-of-envelope calculation, not a figure from the paper.
- Clustering matters for Arena: many votes come from the same user, conversation, or near-duplicate prompt. Miller's clustered-SE recommendation implies that user- or prompt-clustered SEs could widen the CI further.

### Gaps
- An automated extractor flagged a possible arithmetic inconsistency in Miller's worked paired example: "1/6 to 1/9" versus the 1/12 implied by its own inputs. It also flagged a possibly missing square root in the paired-clustered formula. I did not verify either against the PDF.
- Miller's paper is about per-question scores. It does not specifically address Bradley-Terry or pairwise-preference data.

## 2. Chatbot Arena (Chiang et al. 2024, arXiv 2403.04132) and LMSYS statistical practice

### Takeaway
Arena estimates Bradley-Terry (BT) scores by reweighted maximum likelihood. It reports sandwich (Huber) robust CIs, chosen over the pivot bootstrap because they were narrower in large samples, with a multiplicity correction for rankings. Active sampling saves 54% of votes for estimating the win matrix but only 5% for BT scores. Crowd-expert agreement is only 72–83%. The paper gives no "votes needed to separate two models" rule.

### Cited Findings
- BT model: P(m beats m′) = 1/(1 + e^(ξ_m′ − ξ_m)), with ξ₁ = 0. Votes are reweighted by 1/P(A_t) so the target is uniform over model pairs. — [arXiv 2403.04132 HTML](https://arxiv.org/html/2403.04132)
- CIs come from two methods, the pivot bootstrap and sandwich robust SEs. Sandwich intervals were chosen because they were smaller in large samples. A chi-squared-based simultaneous interval corrects for multiplicity when ranking. — [arXiv HTML](https://arxiv.org/html/2403.04132)
- Scale as of 2024-01-21: 243,329 conversations, 50 models, 90,051 users, 149 languages, averaging about 8K votes per model. A replay experiment used 213,576 historical votes. — [arXiv HTML](https://arxiv.org/html/2403.04132)
- Active sampling (Eq. 9):
  - To reach precision 0.2 on the win matrix, random sampling needs 6,800 samples versus 4,400 adaptive (54% more).
  - To reach precision 0.3 on BT scores, random needs 17,200 versus 16,400 adaptive (only 5% more).

  — [arXiv HTML](https://arxiv.org/html/2403.04132)
- Vote-quality check on 160 battles. Crowd-vs-expert agreement is 72.8% to 83.1%, expert-vs-expert agreement is 79.4% to 89.8%, and crowd-vs-GPT-4-judge agreement is 75.6%.

  | Battles | Crowd vs Expert 1 | Crowd vs Expert 2 | Expert 1 vs Expert 2 |
  |---|---|---|---|
  | GPT-4-Turbo vs Llama-2-13b | 72.8% | 77.8% | 89.8% |
  | GPT-4-Turbo vs GPT-3.5-Turbo-0613 | 73.8% | 83.1% | 79.4% |

  — [arXiv HTML](https://arxiv.org/html/2403.04132)
- Anomalous-user detection reaches about 90% true-positive and 60–70% true-negative rates on 25 + 25 hand-labelled users. — [arXiv HTML](https://arxiv.org/html/2403.04132)
- LMSYS blog (Dec 2023) on the switch from online Elo to BT MLE:
  - Online Elo depends on game order. The earlier permutation-based CIs were too wide.
  - BT CIs come from bootstrapping the MLE.
  - Ties count as half a win and half a loss.
  - There were over 130K votes across 45+ models, with per-model counts from 1,041 to 15,974. Models with fewer votes get wider CIs.
  - The blog gives no explicit vote threshold for separating two models.

  — [LMSYS blog](https://lmsys.org/blog/2023-12-07-leaderboard/)
- Ties: the Arena interface offers "tie" and "tie (both bad)". The Chiang et al. paper does not report a tie rate. — [arXiv HTML](https://arxiv.org/html/2403.04132); [arena-human-preference-55k card](https://huggingface.co/datasets/lmarena-ai/arena-human-preference-55k/blob/main/README.md)
- Secondary sources on tie rates:
  - About 29.4% of samples are ties in lmsys-chatbot_arena_conversations, per the TODO paper ([arXiv 2411.02442](https://arxiv.org/pdf/2411.02442)).
  - A 7,738-record Arena subset used by DIAL has 814 ties and 1,494 "both bad", about 30% combined by my arithmetic ([arXiv 2609.31215](https://arxiv.org/pdf/2609.31215)).

### Inferences
- Arena's own practice for model-level claims is BT with sandwich or bootstrap CIs. For a policy comparison like router vs. always-strong, the closer analogue is Miller's paired, user-clustered difference in per-prompt win scores, or a bootstrap over prompts or users.
- Ties of about 30% (if similar in the project's data) carry little or no signal for a win/loss-based gain. They dilute the effective sample size, and the gain metric depends on how ties are scored.
- Crowd-expert agreement of about 72–83% means a sizeable share of labels can flip between reasonable raters. This puts a noise ceiling on how well any prompt-level predictor can match the votes.

### Gaps
- I could not verify an official Arena statement on how many votes are needed to separate two models of a given score gap. Neither the paper nor the blog gives one.
- I did not find an exact tie rate for the arena-human-preference-55k or 100k releases. It should be computed directly from the project's data.
- I did not find a quantified position (left/right) bias for Arena human voters in these sources.

## 3. Router papers: do they report CIs or significance, and how large are prompt-aware gains?

### Takeaway
Most router papers report point estimates with no CIs or significance tests. Some list multiple seeds; LLMRouterBench averages 5 seeds. Where routers are compared against the best single model on quality, the gains are small or zero: +0.006 accuracy on HELM, rounding-level on MixInstruct, "none significantly outperform" in RouterBench, and many routers fail to beat Best Single in LLMRouterBench. RouteLLM trained on Arena preferences alone was at or below random on MMLU and GSM8K. The one large positive result on Arena preference data is P2L (+25 Arena points over the best single model, live). Its authors attribute part of that result to statistical variation.

### Cited Findings
- **RouteLLM (Ong et al. 2024, arXiv 2406.18665)**
  - Data: about 80K Arena battles; after removing prompts under 16 characters, about 65K pairs across 64 models. 5K were held out for validation, and models were grouped into 10 tiers (strong = top 2 tiers, weak = 3rd tier).
  - Metrics: APGR / CPT, measured against a random router.
  - Arena-only routers on MT-Bench: APGR 0.580–0.610, versus 0.500 random. With GPT-4-judge augmentation, matrix factorization reaches APGR 0.802.
  - Arena-only routers on MMLU range from −5.4% to +4.9% versus random. On GSM8K they are below random, from −4.3% to −11.8%.
  - Augmentation was needed to beat random: about 1,500 MMLU gold labels, or about 120K GPT-4-judged Nectar samples at about $700.
  - Only the random baseline gets an interval (for example ±4% on CPT(50%)). Router rows have no error bars or significance tests.

  — [arXiv 2406.18665 HTML](https://arxiv.org/html/2406.18665)
- **RouterBench (Hu et al. 2024, arXiv 2403.12031)**
  - 405,467 inference outcomes, 11 models (14 including RAG-only), 8 datasets.
  - The Oracle beats GPT-4 everywhere, for example MMLU 0.957 vs 0.828 and GSM8K 0.748 vs 0.654.
  - The KNN and MLP predictive routers reach best-single-model performance at lower or similar cost, but "none significantly outperform the baseline Zero router".
  - Each task uses a single 70/30 split, with no CIs, significance tests, or seed variance.

  — [arXiv 2403.12031v2 HTML](https://arxiv.org/html/2403.12031v2)
- **Large Language Model Routing with Benchmark Datasets (Shnitzer et al. 2023, arXiv 2309.15789)**
  - On HELM (29 tasks), the best-on-average model (llama-2-70b) scores 0.688 accuracy versus 0.694 for the best router (S3), a +0.006 gain. The Oracle scores 0.773, and the router given the true correctness probabilities scores 0.735.
  - On MixInstruct, BERTScore is 74.68 for the best single model, 74.75 for the router (+0.07), and 77.67 for the Oracle.
  - The authors say the method "does not consistently outperform" and that there is "a fairly large variance". No CIs are given in the tables.

  — [arXiv 2309.15789 HTML](https://arxiv.org/html/2309.15789)
- **LLMRouterBench (Li et al., Jan 2026, arXiv 2601.07206)**
  - Scope: 33 models, 21 datasets, about 400K instances, and 10 routers including OpenRouter.
  - Top methods reach up to a +4% average accuracy gain over Best Single. Several routers fail to beat Best Single, and OpenRouter is −24.7% relative to Best Single. "Many routing methods exhibit similar performance under unified evaluation".
  - A substantial gap to the Oracle remains, driven by model-recall failures.
  - Results are averaged over 5 seeds with 70/30 splits. I saw no significance tests or CIs in the portion I read.

  — [arXiv 2601.07206 HTML](https://arxiv.org/html/2601.07206)
- **Zooter (Lu et al., NAACL 2024, arXiv 2311.08692)**
  - Zooter is a reward-guided router. It "outperforms the best single model on average and ranks first on 44% of tasks". — [arXiv 2311.08692](https://arxiv.org/pdf/2311.08692)
  - A survey reports that on HumanEval it trails GPT-4 badly (32.3 vs 88.3). — [Survey arXiv 2502.00409](https://arxiv.org/pdf/2502.00409)
- **Hybrid LLM (Ding et al., ICLR 2024, arXiv 2404.14618)**
  - Routes between a small and a large model, aiming for cost savings rather than a quality gain. It reports "up to 40% fewer calls to the large model, with no drop in response quality."
  - The abstract reports no CIs. — [arXiv abs](https://arxiv.org/abs/2404.14618)
- **P2L / Prompt-to-Leaderboard (Frick et al. 2025, arXiv 2502.14855)**
  - Method: an LLM maps each prompt to per-prompt BT coefficients. It was trained on up to 1.5M Arena pairs covering 130 models.
  - Live Arena routing test, 2025-01-19 to 01-27: 8,616 comparisons across 34 models. The P2L-1.5B router scored 1389 versus 1364 for the best single model (Gemini-exp-1206), a gain of +25 points that ranked #1. All P2L router sizes beat Gemini-exp-1206.
  - Figure 5 reports 95% CIs. The authors attribute P2L-1.5B's out-of-trend strong result partly to statistical variation in its BT estimate.
  - On out-of-distribution LiveBench, the margin is 59.3 vs 59.2 (+0.1) with no CI.
  - The validation set has 41,507 comparisons.

  — [arXiv 2502.14855 HTML](https://arxiv.org/html/2502.14855)

### Inferences
- The project's null result (+0.03/100, CI spanning 0) matches most of the literature. Gains over the best single model on preference-style or broad data are typically tiny (Shnitzer, RouterBench) or need extra data or augmentation (RouteLLM).
- P2L shows larger gains are possible, but with very large training data (1.5M pairs) and many candidate models (34), not a two-model choice. With only two candidates and one clearly stronger, the per-prompt headroom is much smaller.
- A +25 BT-point gain corresponds to about a 53.6% head-to-head win rate (logistic, 400/ln10 scale). That is still a modest per-vote effect, detected with 8,616 votes plus pooling across a whole leaderboard. This conversion is my own.
- Reporting norm: the field rarely reports router CIs. Reporting a paired, clustered CI and an MDE, as this project does, would exceed common practice.

### Gaps
- I did not verify the exact interval widths for P2L Figure 5 (1389 vs 1364), so I cannot say whether the +25 gap is individually significant.
- I did not fetch Arena's own per-category leaderboard analysis, and did not check RouterEval (a separate benchmark) in detail.
- I did not verify the full-text metrics for Hybrid LLM (it reportedly uses BART score).

## 4. Reliability of pairwise human preferences (annotator noise, ties, position bias) and how noise caps detectable gains

### Takeaway
Human-human agreement on chatbot pairwise preferences is about 63% when ties are included and about 81% on non-tie votes (MT-Bench experts). Arena crowd-expert agreement is 72–83%. Ties make up about 30% of Arena votes in some releases. A 2026 analysis argues most human-preference comparisons sit in a "diffuse", small-margin regime where no allocation strategy rescues detectability.

### Cited Findings
- **Zheng et al. 2023, MT-Bench / LLM-as-a-judge (arXiv 2306.05685).** Agreement by setup, about 3K expert votes from 58 labelers:

  | Pair | Turn | S1: ties included (random = 33%) | S2: non-tie only (random = 50%) |
  |---|---|---|---|
  | Human–human | 1 | 63% | 81% |
  | GPT-4 pairwise–human | 1 | 66% | 85% |
  | Human–human | 2 | 67% | 82% |

  — [arXiv 2306.05685 HTML](https://arxiv.org/html/2306.05685)
- LLM-judge position consistency (default prompt): GPT-4 65.0%, GPT-3.5 46.2%, Claude-v1 23.8%. The mitigation is to swap positions and count a win only if it is consistent in both orders, otherwise a tie. — [arXiv 2306.05685 HTML](https://arxiv.org/html/2306.05685)
- Arena crowd-vs-expert agreement is 72–83%, and expert-vs-expert agreement is 79–90%. — [arXiv 2403.04132 HTML](https://arxiv.org/html/2403.04132)
- **Lee (Jan 2026), "How Many Human Judgments Are Enough?" (arXiv 2601.09084)**
  - In the "diffuse" regime, where preference signal is spread across prompts, proportional allocation is minimax-optimal.
  - Most comparisons in large human-preference datasets fall in this regime with small margins.
  - Curated benchmarks reduce prompt-level variance by 1.5×.
  - Null human-eval results "often reflect underpowered studies rather than true model equivalence."

  — [arXiv 2601.09084](https://arxiv.org/abs/2601.09084)
- Tie rates of about 29–30% in Arena-derived datasets are cited in Section 2. — [arXiv 2411.02442](https://arxiv.org/pdf/2411.02442)

### Inferences
- If repeated human judgments on the same pair agree only about 63–81% of the time, the achievable per-prompt "who wins" accuracy of any router is capped well below 100%. Much of the vote variance is irreducible label noise, which inflates the variance in Miller's formula (the σ² term with K = 1 vote per prompt).
- The Lee (2026) diffuse-regime result directly supports interpreting the project's CI (−0.52, +0.59) as "inconclusive / underpowered" rather than "the router has no effect". It also supports reporting an MDE alongside the CI.

### Gaps
- I did not find a published test-retest reliability figure for Arena votes on the same prompt and pair, or a quantified human left/right position bias on Arena.

## 5. Card et al. 2020, "With Little Power Comes Great Responsibility" (EMNLP 2020, arXiv 2010.06595)

### Takeaway
Underpowered comparisons are common in NLP. Small GLUE test sets leave most state-of-the-art comparisons underpowered, typical human-rating designs cannot detect small differences, and 2,000-sentence MT test sets have only about 75% power for a 1-BLEU difference.

### Cited Findings
- Authors: Card, Henderson, Khandelwal, Jia, Mahowald, Jurafsky. EMNLP 2020, pp. 9263–9274, DOI 10.18653/v1/2020.emnlp-main.745. — [ACL Anthology](https://aclanthology.org/2020.emnlp-main.745/); [arXiv 2010.06595](https://arxiv.org/abs/2010.06595)
- "Underpowered experiments are common in the NLP literature". For GLUE, "small test sets mean that most attempted comparisons to state of the art models will not be adequately powered". — [arXiv 2010.06595](https://arxiv.org/abs/2010.06595)
- "The most typical experimental design for human rating studies will be underpowered to detect small model differences". — [arXiv 2010.06595](https://arxiv.org/abs/2010.06595)
- MT: "typical test sets of 2000 sentences have approximately 75% power to detect differences of 1 BLEU point". The paper releases power-analysis notebooks and best-practice guidance. — [arXiv 2010.06595](https://arxiv.org/abs/2010.06595)

### Inferences
- Card et al. recommend simulation-based power analysis before running a study, and they warn that underpowered significant results exaggerate effect sizes (Type M error). Both points argue for pre-specifying the MDE for the router test and not over-reading any single positive point estimate. The Type M framing is from my knowledge of the paper, not verified in the fetched abstract.

### Gaps
- I did not extract the paper's specific GLUE power percentages or its human-evaluation simulation parameters from the full text.
