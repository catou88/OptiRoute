import { animate, inView } from "./vendor.js";
import { liquidGlass } from "./glass.js";
import { createRelief } from "./relief.js";

const $ = (id) => document.getElementById(id);
const percent = (x, digits = 0) => `${(100 * x).toFixed(digits)}%`;
const points = (x) => (x < 0 ? "−" : "+") + Math.abs(100 * x).toFixed(2);
const number = (x) => x.toLocaleString("en-US");
const still = matchMedia("(prefers-reduced-motion: reduce)");

const POLICIES = {
  ml: "Prompt-aware model",
  threshold: "Prompt-aware, only when confident",
  simple: "Best model for the task type",
};
const SPLITS = { test: "Final test", val: "Validation" };

async function call(name, body) {
  const response = await fetch(`api/${name}`, body && { method: "POST", body: JSON.stringify(body) });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error ?? "The server did not answer. Reload the page to try again.");
  return result;
}

// Run `load`, then `show` its result, unless a newer request has started. Errors go to `box`.
function latest(load, show, box) {
  let current = 0;
  return async () => {
    const mine = ++current;
    try {
      const result = await load();
      if (mine !== current) return;
      box.hidden = true;
      show(result);
    } catch (error) {
      if (mine !== current) return;
      box.textContent = error.message;
      box.hidden = false;
      show(null);
    }
  };
}

function debounce(run, wait) {
  let timer;
  return () => { clearTimeout(timer); timer = setTimeout(run, wait); };
}

// ---------- Shared controls ----------

const tip = $("tip");
function showTip(html, event) {
  tip.hidden = !html;
  if (!html) return;
  tip.innerHTML = html;
  const left = Math.min(event.clientX + 16, innerWidth - tip.offsetWidth - 12);
  tip.style.transform = `translate(${Math.max(12, left)}px, ${Math.max(12, event.clientY - tip.offsetHeight - 14)}px)`;
}

// A drop-down list of models to tick. Fewer than two ticks means every supported model.
function modelPool(box, label, models, onChange) {
  box.innerHTML = `<summary></summary><div class="panel"><input type="search" placeholder="Find a model" aria-label="Find a model">
    <div class="list">${models.map((m) => `<label><input type="checkbox" value="${m}"> ${m}</label>`).join("")}</div>
    <button type="button" class="quiet">Use all models</button></div>`;
  const ticks = [...box.querySelectorAll("[type=checkbox]")];
  const ticked = () => ticks.filter((t) => t.checked).map((t) => t.value);
  const refresh = () => {
    const count = ticked().length;
    box.querySelector("summary").textContent = `${label}: ${count > 1 ? `${count} chosen` : count ? "all, until you tick another" : "all"}`;
  };
  box.querySelector(".list").addEventListener("change", () => { refresh(); onChange(); });
  box.querySelector("button").addEventListener("click", () => {
    ticks.forEach((t) => { t.checked = false; });
    refresh();
    onChange();
  });
  box.querySelector("[type=search]").addEventListener("input", (e) => {
    ticks.forEach((t) => { t.parentElement.hidden = !t.value.toLowerCase().includes(e.target.value.toLowerCase()); });
  });
  addEventListener("click", (e) => { if (!box.contains(e.target)) box.open = false; });
  box.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && box.open) { box.open = false; box.querySelector("summary").focus(); }
  });
  refresh();
  return () => (ticked().length > 1 ? ticked() : []);
}

function splitSwitch(box, splits, selected, onChange) {
  box.insertAdjacentHTML("beforeend", splits.map((s) => `<label><input type="radio" name="${box.id}" value="${s}"
    ${s === selected ? "checked" : ""}><span>${SPLITS[s]}</span></label>`).join(""));
  box.addEventListener("change", onChange);
  return () => box.querySelector(":checked").value;
}

// ---------- Charts ----------

// A dot with its 95% range per row, on one shared scale in points per 100 comparisons
function gainPlot(box, rows) {
  const ends = rows.flatMap((r) => [100 * r.gain_lo, 100 * r.gain_hi, 0]);
  const step = [0.25, 0.5, 1, 2, 5, 10, 20].find((s) => (Math.max(...ends) - Math.min(...ends)) / s <= 6) ?? 50;
  const lo = Math.floor(Math.min(...ends) / step) * step, hi = Math.ceil(Math.max(...ends) / step) * step;
  const at = (x) => `${(100 * (x - lo)) / (hi - lo)}%`;
  const ticks = Array.from({ length: Math.round((hi - lo) / step) + 1 }, (_, i) => lo + i * step);
  const tickText = (t) => (t === 0 ? "0" : (t < 0 ? "−" : "+") + Math.abs(t));
  box.innerHTML = rows.map((r) => `<div class="row${r.current ? " current" : ""}${r.gold ? " gold" : ""}">
      <span class="name">${r.label}${r.detail ? ` <small>${r.detail}</small>` : ""}</span>
      <span class="track" aria-hidden="true">${ticks.map((t) => `<i class="${t === 0 ? "zero" : ""}" style="left:${at(t)}"></i>`).join("")}
        <b style="left:${at(100 * r.gain_lo)};right:calc(100% - ${at(100 * r.gain_hi)})"></b><em style="left:${at(100 * r.gain)}"></em></span>
      <span class="value">${points(r.gain)} <small>${points(r.gain_lo)} to ${points(r.gain_hi)}</small></span>
    </div>`).join("") + `<div class="row axis" aria-hidden="true"><span></span><span class="track">${
    ticks.map((t) => `<span style="left:${at(t)}">${tickText(t)}</span>`).join("")}</span><span></span></div>`;
}

// One whole bar split into first model, tie and second model
function shareBar(shares, names, title) {
  const parts = ["a", "tie", "b"].filter((k) => shares[k] > 0);
  return `<figure class="share"><figcaption>${title}</figcaption><div class="bar" aria-hidden="true">${
    parts.map((k) => `<i class="${k}" style="flex-grow:${shares[k]}"></i>`).join("")}</div>
    <dl>${["a", "tie", "b"].map((k) => `<div class="${k}"><dt>${names[k]}</dt><dd>${percent(shares[k])}</dd></div>`).join("")}</dl></figure>`;
}

function calibrationPlot(rows, title) {
  const place = (x) => 8 + 184 * x, flip = (y) => 192 - 184 * y;
  const most = Math.max(...rows.map((r) => r.n));
  return `<figure><figcaption>${title}</figcaption><svg viewBox="-40 0 252 226" role="img" aria-label="${title}: predicted chance against how often it happened">
    ${[0, 0.5, 1].map((t) => `<path class="grid" d="M8 ${flip(t)}H192M${place(t)} 8V192"/>
      <text x="2" y="${flip(t) + 4}" text-anchor="end">${percent(t)}</text><text x="${place(t)}" y="208" text-anchor="middle">${percent(t)}</text>`).join("")}
    <text x="100" y="221" text-anchor="middle">Predicted</text><text transform="translate(-29 100) rotate(-90)" text-anchor="middle">Happened</text>
    <path class="perfect" d="M8 192L192 8"/>
    ${rows.map((r) => `<circle cx="${place(r.predicted)}" cy="${flip(r.observed)}" r="${3.5 + 4.5 * Math.sqrt(r.n / most)}"
      data-tip="Predicted ${percent(r.predicted, 1)}, happened ${percent(r.observed, 1)}<br>${number(r.n)} comparisons"/>`).join("")}
  </svg></figure>`;
}

// ---------- The prompt: relief, answer and ranking ----------

let setup, relief, latestRank, pool, showAll = false;
const SHORT = 10;

function showRank(result) {
  $("ranking-table").classList.toggle("stale", !result);
  $("answer").classList.toggle("stale", !result);
  if (!result) return;
  latestRank = result;
  const { ranking, order, pairs, strongest, category, n_changed } = result;
  relief?.update(order.length, pairs);

  if (relief) {
    const { row, column, value } = relief.spotlit();
    $("spot").textContent = `The lit pin is ${order[row]} over ${order[column]}, at ${percent(value)}.`;
  }
  $("tipped").textContent = `For the prompt in the demo, that is ${number(n_changed)} of ${number(pairs.length)}.`;

  const same = ranking[0].model === strongest ? "" : ` The strongest overall is ${strongest}.`;
  $("answer").innerHTML = `<h3>Model estimate (hypothetical)</h3>
    <ol>${ranking.slice(0, 5).map((r) => `<li><span>${r.model}</span> ${percent(r.score, 1)}</li>`).join("")}</ol>
    <p>By average expected preference.${same}</p>
    <p class="changed"><i></i>Reading the prompt changes the pick in ${number(n_changed)} of ${number(pairs.length)} pairings. <a href="#verdict">Does that help?</a></p>`;

  $("ranking-note").textContent = `This ranking of ${ranking.length} models is an extrapolation. The project only tested `
    + "choosing between two models that people had actually compared. Average expected preference is the chance of "
    + "winning plus half the chance of a tie, averaged over the other models in the list."
    + (setup.circular ? " Preferences can be circular (A over B, B over C, C over A), so treat the order as approximate." : "");
  $("category-head").textContent = `On ${category} prompts`;
  drawRanking();
}

function drawRanking() {
  const body = $("ranking-table").tBodies[0], rows = new Map([...body.rows].map((r) => [r.dataset.model, r]));
  const before = new Map([...rows].map(([m, r]) => [m, r.getBoundingClientRect().top]));
  const shown = latestRank.ranking.slice(0, showAll ? undefined : SHORT);
  body.replaceChildren(...shown.map((r) => {
    const row = rows.get(r.model) ?? document.createElement("tr");
    if (!row.dataset.model) {
      row.dataset.model = r.model;
      row.innerHTML = `<th scope="row">${r.model}</th><td class="meter"><i></i></td><td class="score"></td>
        <td class="real"></td><td class="real"></td>`;
    }
    row.querySelector(".meter i").style.transform = `scaleX(${r.score})`;
    row.cells[2].textContent = percent(r.score, 1);
    row.cells[3].textContent = number(r.n_train);
    row.cells[4].innerHTML = `${number(r.n_category)}${r.warning ? ` <small>${r.warning}</small>` : ""}`;
    return row;
  }));
  if (!still.matches) {
    for (const row of body.rows) {                                    // models slide to their new place
      const moved = (before.get(row.dataset.model) ?? NaN) - row.getBoundingClientRect().top;
      if (Math.abs(moved) > 1) animate(row, { y: [moved, 0] }, { type: "spring", duration: 0.6, bounce: 0 });
    }
  }
  $("more").hidden = latestRank.ranking.length <= SHORT;
  $("more").textContent = showAll ? `Show the top ${SHORT}` : `Show all ${latestRank.ranking.length} models`;
  $("more").setAttribute("aria-expanded", showAll);
}

function hoverPin(pin, event) {
  if (!pin || !latestRank) return showTip("");
  const row = latestRank.order[pin.row], column = latestRank.order[pin.column];
  showTip(`<strong>${row}</strong> over ${column}: ${percent(pin.value)}${
    pin.changed ? "<br>The prompt changes the pick here." : ""}`, event);
}

// ---------- Compare two ----------

function showCompare(result) {
  $("estimate").classList.toggle("stale", !result);
  $("votes").classList.toggle("stale", !result);
  if (!result) return;
  const names = { a: $("model-a").value, tie: "Tie", b: $("model-b").value };
  const { p_a, p_b, p_tie, interval, stronger, category, votes, category_votes } = result;
  $("estimate").innerHTML = shareBar({ a: p_a, tie: p_tie, b: p_b }, names, "Expected votes for your prompt")
    + `<p>Counting a tie as half, ${names.a} has an expected preference of ${percent(p_a + p_tie / 2)}${
      interval ? ` (90% range ${percent(interval[0])} to ${percent(interval[1])})` : ""}.
      Ignoring the prompt, ${stronger} is the stronger model.</p>`;
  const bar = (count, title) => {
    const n = count.a + count.tie + count.b;
    return n ? shareBar({ a: count.a / n, tie: count.tie / n, b: count.b / n }, names, `${title}: ${number(n)} ${n === 1 ? "vote" : "votes"}`)
      : `<p>${title}: no votes.</p>`;
  };
  $("votes").innerHTML = votes.a + votes.tie + votes.b
    ? bar(votes, "All prompts") + bar(category_votes, `Prompts like this one (${category})`)
    : "<p>These two models were never compared in the training data, so the estimate has no direct evidence behind it.</p>";
}

// ---------- Analytics ----------

function showAnalytics(result) {
  if (!result) return;
  const { tasks, models } = result, all = models.flatMap((m) => m.scores);
  const lo = Math.min(...all), hi = Math.max(...all), title = (t) => t[0].toUpperCase() + t.slice(1);
  const total = tasks.reduce((sum, t) => sum + t.n, 0), ties = tasks.reduce((sum, t) => sum + t.n * t.ties, 0);
  $("analytics-lead").textContent = `${number(total)} votes trained the model, and ${percent(ties / total)} of them were ties.`;
  $("heat").innerHTML = `<thead><tr><th scope="col">Chatbot</th>${tasks.map((t) =>
    `<th scope="col">${title(t.name)} <small>${number(t.n)} votes</small></th>`).join("")}</tr></thead>
    <tbody>${models.map((m, i) => `<tr><th scope="row">${m.model}</th>${m.scores.map((s, j) =>
    `<td style="--s:${((s - lo) / (hi - lo)).toFixed(3)};--d:${i + j}"><span class="${(s - lo) / (hi - lo) > 0.45 ? "dark" : ""}">${percent(s)}</span></td>`).join("")}</tr>`).join("")}</tbody>`;
}

// ---------- Evaluations ----------

function showResults(split, result) {
  for (const part of document.querySelectorAll("#evaluations > :not(.head, .error)")) part.classList.toggle("stale", !result);
  if (!result) return;
  const { policies, categories, calibration, n } = result;
  const ml = policies.find((p) => p.policy === "ml");
  $("finding").innerHTML = result.finding.split(" ").map((word) => `<span>${word}</span>`).join(" ");
  lightWords();
  $("split-note").textContent = `Over ${number(n)} comparisons, the prompt-aware model scored ${percent(ml.mean_score, 1)}. `
    + (split === "val" ? "Validation comparisons were used to choose the model, so these gains are probably optimistic."
      : "None of them were used to train or choose the model.")
    + (setup.splits.includes("test") ? "" : " The final test has not been run yet.");
  gainPlot($("policies"), Object.keys(POLICIES).map((name) => {
    const row = policies.find((p) => p.policy === name);
    return { ...row, gold: name !== "simple", label: POLICIES[name], detail: `switches ${percent(row.switch_rate, 1)}` };
  }));
  $("same-choices").hidden = result.tau !== 0;
  gainPlot($("categories"), categories.map((c) => ({ ...c, gold: true, label: c.group[0].toUpperCase() + c.group.slice(1), detail: number(c.n) })));
  $("switched").innerHTML = ml.n_switched
    ? `<p>It switched on ${number(ml.n_switched)} comparisons. On those, the two choices scored:</p>
      <dl class="scores"><div class="ml"><dt>Prompt-aware model</dt><dd>${percent(ml.switched_score, 1)}</dd><i style="width:${percent(ml.switched_score, 2)}"></i></div>
      <div><dt>Baseline</dt><dd>${percent(ml.switched_baseline_score, 1)}</dd><i style="width:${percent(ml.switched_baseline_score, 2)}"></i></div></dl>`
    : "<p>It never chose a different model from the baseline.</p>";
  $("calibration").innerHTML = Object.entries({ A: "First model won", B: "Second model won", tie: "Tie" })
    .map(([outcome, title]) => calibrationPlot(calibration.filter((c) => c.outcome === outcome), title)).join("");
}

function showVerdict(split, result) {
  if (!result) return;
  if (split === "test") finalGain = points(result.policies.find((p) => p.policy === "threshold").gain);
  const ml = result.policies.find((p) => p.policy === "ml");
  $("verdict-text").innerHTML = `<strong>${result.finding}</strong> Over ${number(result.n)} recorded votes, the gain was ${points(ml.gain)} points
    per 100 comparisons (95% range ${points(ml.gain_lo)} to ${points(ml.gain_hi)}).`;
}

// ---------- What if ----------

let finalGain = "";
const tauText = (t) => (t === 1 ? "Never switch" : percent(t, 1));

function showWhatif(split, tau, result) {
  $("outcome").hidden = !result;
  if (!result) return;
  $("outcome").innerHTML = `<h3>Historical evidence</h3>
    <p class="finding">${result.finding}</p>
    <p class="note">${split === "test"
    ? "<strong>Exploratory.</strong> Do not choose settings from test results: the test data is only a fair check if nothing was tuned on it."
    : "Validation comparisons were used to choose the model and its threshold, so these results are probably optimistic." + (finalGain ? ` On the final test the gain was ${finalGain}.` : "")}</p>
    <p>Over ${number(result.n)} comparisons the router scored ${percent(result.router, 1)} and the baseline ${percent(result.baseline, 1)}.
      It switched ${percent(result.switch_rate, 1)} of the time, for a gain of ${points(result.gain)} points
      (95% range ${points(result.gain_lo)} to ${points(result.gain_hi)}).</p>
    <h4>Gain at each switching threshold</h4>
    <p class="note">Picking the best-looking row overstates the gain. Ranges are approximate.</p>
    <div class="plot" id="thresholds"></div>
    <h4>What a tie is worth</h4>
    <div class="scroll"><table class="ties"><thead><tr><th scope="col">A tie is worth</th>${result.ties.map((t) => `<th scope="col">${t.tie}</th>`).join("")}</tr></thead>
      <tbody><tr><th scope="row">Router&rsquo;s score</th>${result.ties.map((t) => `<td>${percent(t.router, 1)}</td>`).join("")}</tr>
      <tr><th scope="row">Baseline&rsquo;s score</th>${result.ties.map((t) => `<td>${percent(t.baseline, 1)}</td>`).join("")}</tr>
      <tr><th scope="row">Gain, in points</th>${result.ties.map((t) => `<td>${points(t.router - t.baseline)}</td>`).join("")}</tr></tbody></table></div>
    <p class="note">When people call a tie, both policies get the same score whatever a tie is worth, so only the scores move.</p>`;
  gainPlot($("thresholds"), result.thresholds.map((t) => ({ ...t, gold: true, label: tauText(t.tau), current: t.tau === tau })));
}

// ---------- Scrolling ----------

const stops = [...document.querySelectorAll("[data-view]")];

// Move the 3D graph between the views of the two nearest sections, holding still while a section is centred
function moveGraph() {
  if (!relief || $("start").getBoundingClientRect().bottom < 0) return;
  const centres = stops.map((s) => { const box = s.getBoundingClientRect(); return box.top + box.height / 2 - innerHeight / 2; });
  const next = centres.findIndex((c) => c > 0), i = next < 0 ? stops.length - 1 : Math.max(0, next - 1);
  const j = Math.min(i + 1, stops.length - 1);
  const raw = i === j || centres[i] > 0 ? 0 : -centres[i] / (centres[j] - centres[i]);
  const t = Math.min(1, Math.max(0, (raw - 0.2) / 0.6));
  relief.show(stops[i].dataset.view, stops[j].dataset.view, t * t * (3 - 2 * t), stops[t < 0.5 ? i : j].dataset.view);
}

// The result lights up word by word as it crosses the screen
function lightWords() {
  const words = $("finding").children, at = 1 - ($("finding").getBoundingClientRect().top / innerHeight - 0.5) / 0.4;
  for (const [k, word] of [...words].entries()) word.classList.toggle("off", !still.matches && k / words.length > at);
}

addEventListener("scroll", () => { moveGraph(); lightWords(); }, { passive: true });
addEventListener("resize", moveGraph);

// Charts draw themselves the first time they are seen
for (const box of document.querySelectorAll(".plot, #heat, #ranking-table, #switched, #calibration")) {
  if (still.matches) break;
  box.classList.add("waiting");
  inView(box, () => box.classList.remove("waiting"), { amount: 0.1 });
}
for (const link of document.querySelectorAll("nav a")) {
  inView(link.hash, () => { link.setAttribute("aria-current", "true"); return () => link.removeAttribute("aria-current"); }, { margin: "-45% 0px -45% 0px" });
}
liquidGlass($("top"), { edge: 14, bend: 46, blur: 3 });
liquidGlass($("panel"), { edge: 26, bend: 90, blur: 7 });

// ---------- Start ----------

async function start() {
  try {
    relief = createRelief($("relief"), {
      onHover: hoverPin,
      onPick(row, column) {
        if (!latestRank) return;
        $("model-a").value = latestRank.order[row];
        $("model-b").value = latestRank.order[column];
        compare();
        $("compare").scrollIntoView({ behavior: still.matches ? "auto" : "smooth" });
      },
    });
  } catch {
    $("start").classList.add("flat");                                  // no WebGL: the page works without the relief
  }

  moveGraph();

  try {
    setup = await call("setup");
  } catch (error) {
    $("problem").textContent = error.message;
    $("problem").hidden = false;
    return;
  }
  const models = [...setup.models, ...setup.excluded], prompt = $("prompt");
  const splits = Object.keys(SPLITS).filter((s) => setup.splits.includes(s));

  for (const [k, id] of ["model-a", "model-b"].entries()) {
    $(id).innerHTML = models.map((m) => `<option>${m}</option>`).join("");
    $(id).value = setup.pair[k];
  }
  const needPrompt = () => { if (!prompt.value.trim()) throw new Error("Enter a prompt to see an estimate."); };
  const rank = latest(async () => { needPrompt(); return call("rank", { prompt: prompt.value, models: pool() }); }, showRank, $("ask-error"));
  const compare = latest(async () => {
    needPrompt();
    return call("compare", { prompt: prompt.value, a: $("model-a").value, b: $("model-b").value });
  }, showCompare, $("compare-error"));

  pool = modelPool($("rank-pool"), "Models to rank", models, rank);
  const update = () => {
    document.querySelectorAll(".typed").forEach((q) => { q.textContent = prompt.value.trim(); });
    rank();
    compare();
  };
  prompt.addEventListener("input", debounce(update, 250));
  document.querySelectorAll("[data-prompt]").forEach((b) => b.addEventListener("click", () => {
    prompt.value = b.dataset.prompt;
    update();
  }));
  $("more").addEventListener("click", () => { showAll = !showAll; drawRanking(); });
  $("model-a").addEventListener("change", compare);
  $("model-b").addEventListener("change", compare);
  update();

  latest(() => call("analytics"), showAnalytics, $("analytics-error"))();
  const split = splitSwitch($("split"), splits, splits[0], () => results());
  const results = latest(() => call("results", { split: split() }), (r) => {
    if (split() === splits[0]) showVerdict(split(), r);
    showResults(split(), r);
  }, $("results-error"));
  const ready = results();
  for (const other of splits.slice(1)) call("results", { split: other }).catch(() => {});    // so that switching is instant

  const tau = $("tau"), tie = $("tie");
  tau.max = setup.taus.length - 1;
  tau.value = setup.taus.indexOf(setup.tau);
  const chosenTau = () => setup.taus[tau.value];
  const whatifSplit = splitSwitch($("whatif-split"), splits, splits.at(-1), () => whatif());
  const whatifPool = modelPool($("whatif-pool"), "Models to include", models, () => whatif());
  const whatif = latest(() => call("sensitivity", { split: whatifSplit(), tie: +tie.value, tau: chosenTau(), models: whatifPool() }),
    (r) => showWhatif(whatifSplit(), chosenTau(), r), $("whatif-error"));
  const soon = debounce(whatif, 120);
  const moved = () => { $("tie-value").textContent = tie.value; $("tau-value").textContent = tauText(chosenTau()); tau.setAttribute("aria-valuetext", tauText(chosenTau())); };
  for (const slider of [tau, tie]) slider.addEventListener("input", () => { moved(); soon(); });
  moved();
  ready.then(whatif);

  document.addEventListener("pointermove", (e) => {
    const mark = e.target.closest?.("[data-tip]");
    if (mark) showTip(mark.dataset.tip, e); else if (e.target.id !== "relief") showTip("");
  });
  $("about").textContent = `An IEOR 242A project, trained on ${number(setup.n_votes)} Chatbot Arena votes.`;
}

start();
