"""Streamlit dashboard. Run it with: uv run streamlit run app/dashboard.py

Anything measured on recorded votes is under "Historical evidence".
Anything the model predicts for a typed prompt is under "Model estimate (hypothetical)".
"""
import altair as alt
import pandas as pd
import streamlit as st

from optiroute import common
from optiroute.common import TAU_GRID, TIE, A, B, task_category
from optiroute.data import load_comparisons
from optiroute.evaluation import (
    calibration_table,
    cluster_se,
    policy_choices,
    policy_table,
    utility,
)
from optiroute.router import Router, UnsupportedModelError

ACCENT = "#257de0"   # readable on both the light and the dark background
POLICIES = {
    "global": "Always the stronger model (baseline)",
    "simple": "Best model for the task type",
    "ml": "Prompt-aware model",
    "threshold": "Prompt-aware, only when confident",
}
SPLITS = {"val": "Validation", "test": "Final test"}
EXAMPLE = "Write a Python function that checks whether a string is a palindrome."
MIN_SCORED = 30   # below this, a sensitivity result is not worth showing


# ---------- Loading. The file's modification time is an argument so that new results are picked up. ----------

@st.cache_resource
def load_router(path, modified):
    return Router.load(path)


@st.cache_data
def load_predictions(path, modified):
    return pd.read_parquet(path)


@st.cache_data
def load_training_votes(path, modified):
    return load_comparisons(("train",))[["model_a", "model_b", "y", "category"]]


@st.cache_data(show_spinner="Scoring the policies")
def score_policies(predictions, tau, tie=0.5, by=None):
    return policy_table(predictions, tau, tie=tie, by=by)


def cached(loader, path):
    return loader(str(path), path.stat().st_mtime_ns)


# ---------- Shared pieces ----------

def points(x):
    return f"{100 * x:+.2f}"


def describe_gain(gain, lo, hi):
    """One sentence on what the interval supports, whichever way the result went."""
    if lo == hi == 0:
        finding = "Using the prompt never changed the choice, so there was no gain to measure."
    elif lo > 0:
        finding = "Using the prompt scored higher than always choosing the stronger model."
    elif hi < 0:
        finding = "Using the prompt scored lower than always choosing the stronger model."
    else:
        finding = "No difference detected between using the prompt and always choosing the stronger model."
    return (f"**{finding}** The gain is {points(gain)} points, with a 95% range from "
            f"{points(lo)} to {points(hi)}.")


def gain_chart(table, label):
    """A dot with its 95% range per row. The grey line marks no difference from the baseline."""
    data = table[[label]].assign(**{c: 100 * table[c] for c in ["gain", "gain_lo", "gain_hi"]})
    tooltip = [alt.Tooltip(f"{label}:N", title=" ")] + [
        alt.Tooltip(f"{c}:Q", format="+.2f", title=t)
        for c, t in [("gain", "Gain"), ("gain_lo", "Range from"), ("gain_hi", "Range to")]]
    rows = alt.Chart(data).encode(y=alt.Y(f"{label}:N", sort=None, title=None,
                                          axis=alt.Axis(labelLimit=260)), tooltip=tooltip)
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#888888").encode(x="x:Q")
    x = alt.X("gain_lo:Q", title="Gain over the baseline (points per 100 comparisons)", axis=alt.Axis(tickCount=7))
    ranges = rows.mark_rule(color=ACCENT, strokeWidth=2).encode(x=x, x2="gain_hi:Q")
    dots = rows.mark_circle(color=ACCENT, size=110, opacity=1).encode(x="gain:Q")
    st.altair_chart((zero + ranges + dots).properties(height=alt.Step(32)), width="stretch")


def choose_models(router):
    """Every model in the data, including those the router will refuse."""
    return router.model_names + router.excluded_models


# ---------- Tabs ----------

@st.fragment
def recommendation_tab(router):
    st.write("Type a prompt to see which models the router would expect people to prefer.")
    prompt = st.text_area("Prompt", EXAMPLE, key="rank_prompt")
    pool = st.multiselect("Models to consider", choose_models(router), key="rank_pool",
                          placeholder="All supported models")
    if not prompt.strip():
        st.info("Enter a prompt to see a ranking.")
        return
    if len(pool) == 1:
        st.info("Choose at least two models, or none to use them all.")
        return
    try:
        ranking = router.rank(prompt, pool or None)
        strongest = router.strongest(pool or None)
    except UnsupportedModelError as error:
        st.error(str(error))
        return

    category = task_category(prompt)
    st.subheader("Model estimate (hypothetical)")
    st.warning(f"This ranking of {len(ranking)} models is an extrapolation. The project only tested choosing "
               "between two models that people had actually compared.")
    left, right = st.columns(2)
    left.metric("Highest expected preference for this prompt", ranking["model"][0])
    right.metric("Strongest model overall", strongest,
                 help="The global-strength baseline: the model with the best record across all prompts, "
                      "whatever the prompt says.")
    st.caption("Average expected preference is the chance of winning plus half the chance of a tie, averaged over "
               "the other models in the list.")
    if router.family != "davidson":
        st.caption("With this type of model, preferences can be circular (A over B, B over C, C over A), "
                   "so treat the order as approximate.")
    st.dataframe(ranking[["model", "score"]].round(3), hide_index=True, height=300, column_config={
        "model": "Model",
        "score": st.column_config.ProgressColumn("Average expected preference", format="percent",
                                                 min_value=0, max_value=1)})

    st.subheader("Historical evidence")
    st.write(f"How many recorded comparisons the router learned from. This prompt looks like **{category}**.")
    st.dataframe(ranking[["model", "n_train", "n_category", "warning"]], hide_index=True, height=300, column_config={
        "model": "Model", "n_train": "All comparisons", "n_category": f"Comparisons on {category}",
        "warning": "Note"})


@st.fragment
def compare_tab(router):
    models = choose_models(router)
    left, right = st.columns(2)
    most_compared = max(router.saved["pair_counts"], key=router.saved["pair_counts"].get)
    model_a = left.selectbox("Model A", models, models.index(most_compared[0]), key="model_a")
    model_b = right.selectbox("Model B", models, models.index(most_compared[1]), key="model_b")
    prompt = st.text_area("Prompt", EXAMPLE, key="pair_prompt")
    if model_a == model_b:
        st.info("Choose two different models.")
        return
    if not prompt.strip():
        st.info("Enter a prompt to see an estimate.")
        return
    try:
        estimate = router.pair(prompt, model_a, model_b)
    except UnsupportedModelError as error:
        st.error(str(error))
        return

    st.subheader("Model estimate (hypothetical)")
    for column, label, key in zip(st.columns(3), [f"{model_a} preferred", f"{model_b} preferred", "Tie"],
                                  ["p_a", "p_b", "p_tie"]):
        column.metric(label, f"{estimate[key]:.0%}")
    preference = estimate["p_a"] + 0.5 * estimate["p_tie"]
    if estimate["interval"]:
        lo, hi = estimate["interval"]
        st.write(f"Expected preference for {model_a}, counting a tie as half: **{preference:.0%}** "
                 f"(90% range {lo:.0%} to {hi:.0%}).")
    else:
        st.write(f"Expected preference for {model_a}, counting a tie as half: **{preference:.0%}**. "
                 "A range is not available for this type of model.")
    st.write(f"Stronger model overall, ignoring the prompt: **{router.strongest([model_a, model_b])}**.")

    st.subheader("Historical evidence")
    votes = cached(load_training_votes, common.COMPARISONS)
    as_shown = votes[(votes["model_a"] == model_a) & (votes["model_b"] == model_b)]
    swapped = votes[(votes["model_a"] == model_b) & (votes["model_b"] == model_a)]
    outcomes = pd.concat([as_shown, swapped.assign(y=swapped["y"].map({A: B, B: A, TIE: TIE}))])
    if outcomes.empty:
        st.info("These two models were never compared in the training data, so the estimate above has no "
                "direct evidence behind it.")
        return
    category = task_category(prompt)
    groups = {"All prompts": outcomes, f"Prompts like this one ({category})": outcomes[outcomes["category"] == category]}
    st.write("What people voted for when these two models answered the same prompt (training data).")
    st.dataframe(pd.DataFrame([
        {"Prompts": name, "Comparisons": len(g), f"{model_a} won": int((g["y"] == A).sum()),
         f"{model_b} won": int((g["y"] == B).sum()), "Tied": int((g["y"] == TIE).sum())}
        for name, g in groups.items()]), hide_index=True)


@st.fragment
def analytics_tab(router, available):
    st.write("Does choosing a model by reading the prompt beat always choosing the stronger one? "
             "Each policy picked one of the two models in comparisons that were not used for training.")
    with st.expander("What the terms mean", expanded=True):
        st.markdown(
            "- **Score**: 1 if people preferred the chosen model, 0.5 for a tie, 0 otherwise, then averaged.\n"
            "- **Global-strength baseline**: always choose whichever of the two models has the better record across "
            "all prompts.\n"
            "- **Gain**: a policy's score minus the baseline's, in points per 100 comparisons.\n"
            "- **Switching rate**: how often a policy chooses a different model from the baseline.")
    split = st.segmented_control("Comparisons", list(available)[::-1], format_func=SPLITS.get, required=True,
                                 default=list(available)[-1], key="analytics_split")
    if split == "val":
        st.info("Validation comparisons were used to choose the model, so these gains are probably optimistic.")
    if "test" not in available:
        st.caption("The final test has not been run yet.")

    predictions = available[split]
    overall = score_policies(predictions, router.tau).assign(label=lambda t: t["policy"].map(POLICIES))
    ml = overall.set_index("policy").loc["ml"]
    st.subheader("Historical evidence")
    st.markdown(describe_gain(ml["gain"], ml["gain_lo"], ml["gain_hi"]))
    first, second, third = st.columns(3)
    first.metric("Comparisons scored", f"{len(predictions):,}")
    second.metric("Prompt-aware model's score", f"{ml['mean_score']:.1%}")
    third.metric("Switching rate", f"{ml['switch_rate']:.1%}")

    st.markdown("**Gain over the baseline, by policy**")
    gain_chart(overall[overall["policy"] != "global"], "label")
    st.caption("The line is the 95% range. If it crosses zero, no difference was detected, which is not proof that "
               "there is none. It leaves out the uncertainty from training the model again.")
    if router.tau == 0:
        st.caption("On validation the best switching threshold was 0, so \"Prompt-aware, only when confident\" makes "
                   "the same choices as the prompt-aware model.")
    show_policy_numbers(overall)

    st.markdown("**When the prompt-aware model disagreed with the baseline**")
    if ml["n_switched"]:
        st.write(f"It switched on {int(ml['n_switched']):,} comparisons. On those it scored "
                 f"{ml['switched_score']:.1%}, and the baseline scored {ml['switched_baseline_score']:.1%}.")
    else:
        st.write("It never chose a different model from the baseline.")

    st.markdown("**Prompt-aware model's gain, by task type**")
    by_category = score_policies(predictions, router.tau, by="category")
    by_category = by_category.query("policy == 'ml' and group != 'all'").sort_values("n", ascending=False)
    by_category = by_category.assign(label=by_category["group"] + " (" + by_category["n"].map("{:,}".format) + ")")
    gain_chart(by_category, "label")
    st.caption("Descriptive only: each task type has few comparisons, and some will differ by chance.")

    st.markdown("**Do the predicted chances match what happened?**")
    calibration_charts(predictions)


def show_policy_numbers(table):
    with st.expander("Show the numbers"):
        columns = ["mean_score", "switch_rate", "gain", "gain_lo", "gain_hi"]
        st.dataframe(pd.concat([table["label"], 100 * table[columns]], axis=1), hide_index=True,
                     column_config={
                         "label": "Policy",
                         "mean_score": st.column_config.NumberColumn("Score (%)", format="%.2f"),
                         "switch_rate": st.column_config.NumberColumn("Switching rate (%)", format="%.2f"),
                         "gain": st.column_config.NumberColumn("Gain (points)", format="%.2f"),
                         "gain_lo": st.column_config.NumberColumn("Range from", format="%.2f"),
                         "gain_hi": st.column_config.NumberColumn("Range to", format="%.2f")})


def calibration_charts(predictions):
    """Predicted chance against observed share, one panel per outcome. The grey line is a perfect match."""
    table = calibration_table(predictions[["p_a", "p_b", "p_tie"]].to_numpy(), predictions["y"])
    perfect = alt.Chart(pd.DataFrame({"x": [0, 1]})).mark_line(color="#888888", strokeWidth=1).encode(x="x:Q", y="x:Q")
    titles = {"A": "First model won", "B": "Second model won", "tie": "Tie"}
    for column, (outcome, title) in zip(st.columns(3), titles.items()):
        dots = alt.Chart(table[table["outcome"] == outcome], title=title).mark_circle(color=ACCENT, opacity=1).encode(
            x=alt.X("predicted:Q", title="Predicted chance", axis=alt.Axis(format="%")),
            y=alt.Y("observed:Q", title="How often it happened", axis=alt.Axis(format="%")),
            size=alt.Size("n:Q", legend=None, scale=alt.Scale(range=[50, 300])),
            tooltip=[alt.Tooltip("predicted:Q", title="Predicted", format=".1%"),
                     alt.Tooltip("observed:Q", title="Happened", format=".1%"),
                     alt.Tooltip("n:Q", title="Comparisons", format=",")])
        column.altair_chart(perfect + dots, width="stretch")
    st.caption("Larger dots cover more comparisons. Dots near the grey line mean the predictions can be taken at "
               "face value.")


@st.fragment
def sensitivity_tab(router, available):
    st.write("Change an assumption and see whether the result holds. Nothing is retrained: these are the stored "
             "predictions, scored again. The router here leaves the stronger model only when it is confident enough.")
    split = st.radio("Comparisons", list(available), format_func=SPLITS.get, horizontal=True, key="sens_split")
    if split == "test":
        st.warning("**Exploratory.** Do not choose settings from test results: the test data is only a fair check "
                   "if nothing was tuned on it.")
    else:
        st.caption("Validation comparisons were used to choose the model and its threshold, so these results are "
                   "probably optimistic.")
    left, right = st.columns(2)
    tie = left.slider("What a tie is worth", 0.0, 1.0, 0.5, 0.25, key="tie")
    default_tau = min(TAU_GRID, key=lambda t: abs(t - router.tau))
    tau = right.select_slider("Advantage needed before switching", TAU_GRID, default_tau, key="tau",
                              format_func=lambda t: "never switch" if t == 1 else f"{t:.1%}",
                              help="The switching threshold. The router leaves the stronger model only when the other "
                                   "model's expected preference is ahead by more than this.")
    pool = st.multiselect("Models to include", choose_models(router), key="sens_pool",
                          placeholder="All supported models")
    try:
        router.check_supported(pool)
    except UnsupportedModelError as error:
        st.error(str(error))
        return

    predictions = available[split]
    if pool:
        predictions = predictions[predictions["model_a"].isin(pool) & predictions["model_b"].isin(pool)]
    if len(predictions) < MIN_SCORED:
        st.info(f"Only {len(predictions)} comparisons are between these models. Include more models to see a result.")
        return

    st.subheader("Historical evidence")
    row = score_policies(predictions, tau, tie=tie).set_index("policy")
    policy = row.loc["threshold"]
    columns = st.columns(4)
    columns[0].metric("Comparisons scored", f"{len(predictions):,}")
    columns[1].metric("Router's score", f"{policy['mean_score']:.1%}")
    columns[2].metric("Baseline's score", f"{row.loc['global', 'mean_score']:.1%}",
                      help="The global-strength baseline always chooses the model with the better overall record.")
    columns[3].metric("Switching rate", f"{policy['switch_rate']:.1%}",
                      help="How often the router chooses a different model from the baseline.")
    st.markdown(describe_gain(policy["gain"], policy["gain_lo"], policy["gain_hi"]))

    st.markdown("**Switching threshold**")
    choices = {t: policy_choices(predictions, t) for t in TAU_GRID}
    gain_chart(threshold_gains(predictions, choices), "label")
    st.caption("Each row is one advantage needed before switching. Picking the best-looking row overstates the gain. Ranges are approximate.")

    st.markdown("**What a tie is worth**")
    st.write("The gain is the same in every row. When people call a tie, both policies get the same score whatever "
             "a tie is worth, so only the scores move.")
    st.dataframe(tie_scores(predictions, choices[tau]).round(4), hide_index=True, column_config={
        "tie": st.column_config.NumberColumn("A tie is worth", format="%.2f"),
        "router": st.column_config.NumberColumn("Router's score (%)", format="%.2f"),
        "baseline": st.column_config.NumberColumn("Baseline's score (%)", format="%.2f"),
        "gain": st.column_config.NumberColumn("Gain (points)", format="%.2f")})


def threshold_gains(predictions, choices):
    """Gain of the threshold policy at each threshold, with a normal-approximation 95% range."""
    rows = []
    for tau, choice in choices.items():
        difference = utility(choice["threshold"], predictions["y"]) - utility(choice["global"], predictions["y"])
        gain, margin = difference.mean(), 1.96 * cluster_se(difference, predictions["group_id"])
        rows.append({"label": "Never switch" if tau == 1 else f"{tau:.1%}",
                     "gain": gain, "gain_lo": gain - margin, "gain_hi": gain + margin})
    return pd.DataFrame(rows)


def tie_scores(predictions, choice):
    rows = []
    for tie in [0, 0.25, 0.5, 0.75, 1]:
        router = utility(choice["threshold"], predictions["y"], tie).mean()
        baseline = utility(choice["global"], predictions["y"], tie).mean()
        rows.append({"tie": tie, "router": 100 * router, "baseline": 100 * baseline,
                     "gain": 100 * (router - baseline)})
    return pd.DataFrame(rows)


def main():
    st.set_page_config(page_title="OptiRoute", layout="wide")
    st.title("Does the prompt help choose between two chatbots?")
    st.write("People on Chatbot Arena compared two chatbots' answers to the same prompt and voted for one. This "
             "project tests whether reading the prompt picks the preferred chatbot more often than always choosing "
             "the one that is stronger overall.")

    model_path = common.ARTIFACTS / "final_model.joblib"
    prediction_paths = {s: common.ARTIFACTS / f"predictions_{s}.parquet" for s in SPLITS}
    if not all(p.exists() for p in [common.COMPARISONS, model_path, prediction_paths["val"]]):
        st.warning("The saved results are missing. Create them with this command, then reload the page "
                   "(it takes about 30 minutes):")
        st.code("uv run optiroute all", language="bash")
        return

    test_path = prediction_paths["test"]
    if test_path.exists() and test_path.stat().st_mtime < model_path.stat().st_mtime:
        st.info("The model was selected again after the final test, so the old test results are hidden. "
                "Run `uv run optiroute test` to score it.")
        del prediction_paths["test"]

    router = cached(load_router, model_path)
    available = {s: cached(load_predictions, p) for s, p in prediction_paths.items() if p.exists()}
    recommend, compare, analytics, sensitivity = st.tabs(
        ["Recommendation", "Compare two", "Routing analytics", "Sensitivity"])
    with recommend:
        recommendation_tab(router)
    with compare:
        compare_tab(router)
    with analytics:
        analytics_tab(router, available)
    with sensitivity:
        sensitivity_tab(router, available)


if __name__ == "__main__":
    main()
