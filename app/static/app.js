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
function gainPlot(box, rows, axisTitle = "Gain over the baseline, in points per 100 comparisons") {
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
    ticks.map((t) => `<span style="left:${at(t)}">${tickText(t)}</span>`).join("")}</span><span></span></div>
    <p class="axis-title">${axisTitle}</p>`;
}

// Horizontal bars from zero. Rows: { label, detail, value, lo, hi, kind }. Ticks every `step` up to `max`.
function barPlot(box, rows, { max, step, format, tick = format, axisTitle, reference }) {
  const at = (x) => `${(100 * Math.min(x, max)) / max}%`;
  const ticks = Array.from({ length: Math.floor(max / step + 1e-9) + 1 }, (_, i) => i * step);
  box.innerHTML = rows.map((r) => `<div class="row bars ${r.kind ?? ""}">
      <span class="name">${r.label}${r.detail ? ` <small>${r.detail}</small>` : ""}</span>
      <span class="track" aria-hidden="true">${ticks.map((t) => `<i style="left:${at(t)}"></i>`).join("")}
        ${reference != null ? `<i class="zero" style="left:${at(reference)}"></i>` : ""}
        <u style="width:${at(r.value)}"></u>${r.lo != null ? `<b style="left:${at(r.lo)};right:calc(100% - ${at(r.hi)})"></b>` : ""}</span>
      <span class="value">${format(r.value)}${r.lo != null ? ` <small>${format(r.lo)} to ${format(r.hi)}</small>` : ""}</span>
    </div>`).join("") + `<div class="row axis" aria-hidden="true"><span></span><span class="track">${
    ticks.map((t) => `<span style="left:${at(t)}">${tick(t)}</span>`).join("")}</span><span></span></div>
    <p class="axis-title">${axisTitle}</p>`;
}

// An SVG frame with titled axes. x and y are { lo, hi, ticks, format, title }. Returns the inner drawing helpers.
function frame(x, y, width = 520, height = 300) {
  const left = 64, right = 16, top = 14, bottom = 58;
  const px = (v) => left + ((v - x.lo) / (x.hi - x.lo)) * (width - left - right);
  const py = (v) => height - bottom - ((v - y.lo) / (y.hi - y.lo)) * (height - top - bottom);
  const axes = `${x.ticks.map((t) => `<path class="grid" d="M${px(t)} ${top}V${height - bottom}"/>
      <text x="${px(t)}" y="${height - bottom + 18}" text-anchor="middle">${x.format(t)}</text>`).join("")}
    ${y.ticks.map((t) => `<path class="grid" d="M${left} ${py(t)}H${width - right}"/>
      <text x="${left - 8}" y="${py(t) + 4}" text-anchor="end">${y.format(t)}</text>`).join("")}
    <text class="title" x="${(left + width - right) / 2}" y="${height - 12}" text-anchor="middle">${x.title}</text>
    ${y.title ? `<text class="title" transform="translate(16 ${(top + height - bottom) / 2}) rotate(-90)" text-anchor="middle">${y.title}</text>` : ""}`;
  return { px, py, axes, width, height, left, right, top, bottom };
}

const narrow = () => innerWidth < 620;

function powerPlot(box, curve, { mde, observed }) {
  const f = frame({ lo: 0, hi: 2, ticks: [0, 0.5, 1, 1.5, 2], format: (t) => `+${t}`, title: "True gain, in points per 100 comparisons" },
    { lo: 0, hi: 1, ticks: [0, 0.2, 0.4, 0.6, 0.8, 1], format: (t) => percent(t), title: "Power (chance to detect the gain)" },
    narrow() ? 360 : 520, narrow() ? 320 : 300);
  const line = curve.map((c, i) => `${i ? "L" : "M"}${f.px(100 * c.delta).toFixed(1)} ${f.py(c.power).toFixed(1)}`).join("");
  box.innerHTML = `<svg viewBox="0 0 ${f.width} ${f.height}" role="img" aria-label="Power against the true gain. Power reaches 80% at a gain of ${(100 * mde).toFixed(2)} points.">
    ${f.axes}
    <path class="target" d="M${f.left} ${f.py(0.8)}H${f.width - f.right}"/>
    <text class="label" x="${f.width - f.right - 4}" y="${f.py(0.8) - 6}" text-anchor="end">80% power</text>
    <path class="curve" d="${line}"/>
    <path class="mark" d="M${f.px(100 * mde)} ${f.py(0)}V${f.py(0.8)}"/>
    <circle class="point" cx="${f.px(100 * mde)}" cy="${f.py(0.8)}" r="5"/>
    <text class="label" x="${f.px(100 * mde) + 8}" y="${f.py(0.8) + 18}">Smallest detectable${narrow() ? "" : " gain"}: +${(100 * mde).toFixed(2)}</text>
    <circle class="point gold" cx="${f.px(Math.max(0, 100 * observed))}" cy="${f.py(0.05)}" r="5"/>
    <path class="mark" d="M${f.px(Math.max(0, 100 * observed))} ${f.py(0.05) - 6}V${f.py(0.3)}"/>
    <text class="label" x="${f.px(Math.max(0, 100 * observed)) + 8}" y="${f.py(0.3) + 4}">Measured gain: ${points(observed)}</text>
  </svg>`;
}

// One row per margin: the margin as a band, the 90% range as a bar, and the verdict
function equivalencePlot(box, gain, margins) {
  const width = narrow() ? 360 : 520, left = narrow() ? 92 : 120, right = narrow() ? 82 : 120, rowH = 44, top = 10, n = margins.length, bottom = 58;
  const height = top + n * rowH + bottom, span = 1.25;
  const px = (v) => left + ((100 * v + span) / (2 * span)) * (width - left - right);
  const ticks = [-1, -0.5, 0, 0.5, 1];
  box.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Equivalence test for each margin">
    ${ticks.map((t) => `<path class="${t ? "grid" : "zero-line"}" d="M${px(t / 100)} ${top}V${top + n * rowH}"/>
      <text x="${px(t / 100)}" y="${top + n * rowH + 18}" text-anchor="middle">${t === 0 ? "0" : (t < 0 ? "−" : "+") + Math.abs(t)}</text>`).join("")}
    ${margins.map((m, i) => {
      const y = top + i * rowH + rowH / 2, inside = m.p < 0.05;
      return `<rect class="band${inside ? " ok" : ""}" x="${px(-m.margin)}" y="${y - 14}" width="${px(m.margin) - px(-m.margin)}" height="28" rx="4"/>
        <text x="${left - 10}" y="${y + 4}" text-anchor="end">Margin ±${(100 * m.margin).toFixed(2)}</text>
        <path class="range" d="M${px(gain.lo90)} ${y}H${px(gain.hi90)}"/><circle class="point" cx="${px(gain.mean)}" cy="${y}" r="4.5"/>
        <text x="${width - right + 12}" y="${y - 2}">${inside ? "Equivalent" : "Not shown"}</text>
        <text class="small" x="${width - right + 12}" y="${y + 13}">${m.p < 0.001 ? "p < 0.001" : `p = ${m.p.toFixed(3)}`}</text>`;
    }).join("")}
    <text class="title" x="${(left + width - right) / 2}" y="${height - 12}" text-anchor="middle">Gain, in points per 100 comparisons</text>
  </svg>
  <p class="legend"><span class="key-band"></span>Margin <span class="key-range"></span>90% range of the measured gain</p>`;
}

// Three panels, one per outcome, each with precision, recall and F1 for the baseline and the prompt-aware model
function classPlot(box, fit) {
  const models = [fit.find((f) => f.name === "global"), fit.find((f) => f.name === "ml")];
  const metrics = ["precision", "recall", "f1"], names = { precision: "Precision", recall: "Recall", f1: "F1" };
  const outcomes = { A: "A wins", B: "B wins", tie: "Tie" };
  box.innerHTML = Object.entries(outcomes).map(([key, title]) => {
    const f = frame({ lo: 0, hi: 3, ticks: [], format: String, title: "" }, { lo: 0, hi: 0.8, ticks: [0, 0.2, 0.4, 0.6, 0.8], format: (t) => t.toFixed(1), title: "Value (0 to 1)" }, 300, 250);
    const groupW = (f.width - f.left - f.right) / 3;
    const bars = metrics.map((metric, g) => models.map((m, k) => {
      const v = m.per_class[key][metric], x = f.left + g * groupW + groupW * (0.18 + 0.33 * k), w = groupW * 0.3;
      return `<rect class="${m.name === "ml" ? "gold" : "steel"}" x="${x}" y="${f.py(v)}" width="${w}" height="${f.py(0) - f.py(v)}"
        data-tip="${m.label}<br>${title}, ${names[metric]}: ${v.toFixed(3)}"/>
        <text class="small" x="${x + w / 2}" y="${f.py(v) - 5}" text-anchor="middle">${v.toFixed(2)}</text>`;
    }).join("") + `<text x="${f.left + (g + 0.5) * groupW}" y="${f.height - f.bottom + 18}" text-anchor="middle">${names[metric]}</text>`).join("");
    return `<figure><figcaption>${title} <small>${number(models[0].per_class[key].n)} votes</small></figcaption>
      <svg viewBox="0 0 ${f.width} ${f.height}" role="img" aria-label="Precision, recall and F1 for ${title}">${f.axes}${bars}
      <text class="title" x="${(f.left + f.width - f.right) / 2}" y="${f.height - 12}" text-anchor="middle">Metric</text></svg></figure>`;
  }).join("") + `<p class="legend"><span class="key steel"></span>Baseline: model strength only <span class="key gold"></span>Prompt-aware model</p>`;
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
    <text x="100" y="221" text-anchor="middle">Predicted chance</text><text transform="translate(-31 100) rotate(-90)" text-anchor="middle">Share that occurred</text>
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
    <p class="chain">Fallback plan: ask <b>${ranking[0].model}</b> first. If the answer is not good enough, ask <b>${ranking[1]?.model ?? "the next model"}</b>${ranking[2] ? `, then <b>${ranking[2].model}</b>` : ""}. <a href="#fallback">What does a fallback buy?</a></p>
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

// ---------- Method, fit, power ----------

const FIT_ROWS = [
  ["log_loss", "Log loss", "lower", (x) => x.toFixed(4)],
  ["brier", "Brier score", "lower", (x) => x.toFixed(4)],
  ["ece", "Calibration error", "lower", (x) => x.toFixed(3)],
  ["accuracy", "Accuracy (A, B or tie)", "higher", (x) => percent(x, 1)],
  ["balanced_accuracy", "Balanced accuracy", "higher", (x) => percent(x, 1)],
  ["macro_f1", "Macro F1", "higher", (x) => x.toFixed(3)],
  ["decided_accuracy", "Correct winner, decided votes", "higher", (x) => percent(x, 1)],
];
const KIND = { guess: "faint", frequency: "faint", global: "steel", ml: "gold" };

function showEvaluation(e) {
  if (!e) return;
  const splitName = e.split === "test" ? "test" : "validation";
  document.querySelectorAll(".split-name").forEach((n) => { n.textContent = splitName; });
  const total = e.sizes.reduce((sum, s) => sum + s.n, 0);
  $("kept").textContent = `${number(total)} votes remain.`;
  const SIZE_NAMES = { train: "Training", val: "Validation", test: "Test" };
  barPlot($("sizes"), e.sizes.map((s) => ({ label: SIZE_NAMES[s.split], detail: `${number(s.prompts)} prompt groups`, value: s.n, kind: "steel" })),
    { max: 40000, step: 10000, format: (x) => `${number(x)} (${percent(x / total)})`, tick: (t) => number(t), axisTitle: "Number of votes" });

  const ex = e.example, outcome = ["A won", "B won", "It was a tie"][ex.y];
  const names = { a: `A: ${ex.model_a}`, tie: "Tie", b: `B: ${ex.model_b}` };
  $("example").innerHTML = shareBar({ a: ex.global[0], tie: ex.global[2], b: ex.global[1] }, names, "Baseline: model strength only")
    + shareBar({ a: ex.ml[0], tie: ex.ml[2], b: ex.ml[1] }, names, "Prompt-aware model")
    + `<p class="note">This is the first test comparison. ${outcome}. The log loss for this comparison is &minus;log(${percent(ex.ml[ex.y], 1)}) = ${(-Math.log(ex.ml[ex.y])).toFixed(2)} for the prompt-aware model.</p>`;

  // Fit
  const by = Object.fromEntries(e.fit.map((f) => [f.name, f])), ml = by.ml, base = by.global;
  $("fit-lead").textContent = `The prompt-aware model fits the ${splitName} votes a little better than the baseline. `
    + `Its log loss is ${ml.log_loss.toFixed(4)}, against ${base.log_loss.toFixed(4)}. Most of the improvement comes from the prediction of ties.`;
  $("fit-table").innerHTML = `<thead><tr><th scope="col">Metric</th><th scope="col">Better</th>${e.fit.map((f) =>
    `<th scope="col" class="${KIND[f.name]}">${f.label}</th>`).join("")}</tr></thead><tbody>${FIT_ROWS.map(([key, label, better, format]) => {
    const values = e.fit.map((f) => f[key]).filter((v) => v != null);
    const best = better === "lower" ? Math.min(...values) : Math.max(...values);
    return `<tr><th scope="row">${label}</th><td class="dir">${better === "lower" ? "↓ lower" : "↑ higher"}</td>${e.fit.map((f) =>
      `<td class="${f[key] === best ? "best" : ""}">${f[key] == null ? "<small>Not applicable</small>" : format(f[key])}</td>`).join("")}</tr>`;
  }).join("")}</tbody>`;
  const guess = by.guess.log_loss;
  barPlot($("loss-plot"), ["frequency", "global", "ml"].map((k) => ({ label: by[k].label, value: guess - by[k].log_loss, kind: KIND[k] })),
    { max: 0.06, step: 0.02, format: (x) => x.toFixed(4), tick: (t) => t.toFixed(2), axisTitle: "Decrease in log loss from 1.0986 (larger is better)" });
  const lg = e.loss_gain;
  $("loss-note").innerHTML = `The prompt-aware model decreases the log loss by a further ${lg.mean.toFixed(4)} (95% range ${lg.lo.toFixed(4)} to ${lg.hi.toFixed(4)}). `
    + "The range does not include 0, so this better fit is real. But it is small.";
  classPlot($("class-plot"), e.fit);
  const bd = e.baseline_decided, sw = e.switched;
  barPlot($("decided-plot"), [
    { label: "Random choice", value: 0.5, kind: "faint" },
    { label: "Baseline: stronger chatbot", value: bd.rate, lo: bd.lo, hi: bd.hi, kind: "steel" },
    { label: "Prompt-aware choice", value: (bd.wins + sw.wins - sw.losses) / bd.n, kind: "gold" },
  ], { max: 0.8, step: 0.2, format: (x) => percent(x, 1), tick: (t) => percent(t), axisTitle: `Share of ${number(bd.n)} decided ${splitName} votes won`, reference: 0.5 });
  const shown = [...e.models.slice(0, 8), ...e.models.slice(-4)];
  barPlot($("strength-plot"), shown.map((m) => ({ label: `${m.rank}. ${m.model}`, detail: `${number(m.decided)} decided votes`, value: m.win_rate, kind: m.rank <= 8 ? "steel" : "faint" })),
    { max: 0.8, step: 0.2, format: (x) => percent(x, 1), tick: (t) => percent(t), axisTitle: "Share of decided training votes won", reference: 0.5 });

  // Power
  $("power-lead").textContent = `The test has ${number(e.n)} votes. But only the ${number(sw.n)} votes where the router selected a different chatbot can show a difference. `
    + `With this test, a gain must be approximately +${(100 * e.mde).toFixed(2)} points per 100 or more for a good chance to see it. The measured gain is ${points(e.gain.mean)}.`;
  const decided = sw.wins + sw.losses;
  $("switch-plot").innerHTML = `<figure class="share counts"><figcaption>${number(sw.n)} votes where the two choices were different</figcaption>
    <div class="bar" aria-hidden="true"><i class="win" style="flex-grow:${sw.wins}"></i><i class="tie" style="flex-grow:${sw.ties}"></i><i class="loss" style="flex-grow:${sw.losses}"></i></div>
    <dl><div class="win"><dt>Prompt-aware choice won</dt><dd>${number(sw.wins)}</dd></div><div class="tie"><dt>Tie</dt><dd>${number(sw.ties)}</dd></div>
    <div class="loss"><dt>Baseline choice won</dt><dd>${number(sw.losses)}</dd></div></dl></figure>
    <p>Of the ${number(decided)} decided votes, the prompt-aware choice won ${percent(sw.rate, 1)} (95% range ${percent(sw.rate_lo, 1)} to ${percent(sw.rate_hi, 1)}).
      A sign test gives p = ${sw.p.toFixed(2)}. This is the same as chance.</p>
    <p class="note">A tie gives the same score to the two choices, so ties do not change the gain.</p>`;
  powerPlot($("power-plot"), e.power_curve, { mde: e.mde, observed: e.gain.mean });
  $("sizes-table").innerHTML = `<thead><tr><th scope="col">Gain to detect (points per 100)</th><th scope="col">Votes necessary</th><th scope="col">Power with this test</th></tr></thead>
    <tbody>${e.sample_sizes.map((r) => `<tr><td>+${(100 * r.delta).toFixed(2)}</td><td>${number(r.n)}</td><td>${percent(r.power_now)}</td></tr>`).join("")}
    <tr><td>${points(e.gain.mean)} (measured)</td><td>${number(Math.round(e.n * (e.mde / Math.max(Math.abs(e.gain.mean), 1e-6)) ** 2))}</td><td>${percent(0.05, 0)} or less</td></tr></tbody>`;
  equivalencePlot($("equivalence-plot"), e.gain, e.equivalence);

  $("can-say").innerHTML = [
    `Chatbot strength predicts the vote well. The stronger chatbot wins ${percent(bd.rate, 1)} of decided votes. A random choice wins 50%.`,
    `Reading the prompt did not make the routing choice better. The gain was ${points(e.gain.mean)} points per 100 (95% range ${points(e.gain.lo)} to ${points(e.gain.hi)}).`,
    `The prompt makes the predicted chances a little better (log loss ${base.log_loss.toFixed(4)} to ${ml.log_loss.toFixed(4)}). This is mostly because the model predicts ties better. Ties do not change a routing choice.`,
    `The gain is between ${points(-0.005)} and ${points(0.005)} points per 100 (equivalence test, p = ${e.equivalence[1].p.toFixed(3)}).`,
    "This agrees with most router studies. Clear gains need much more data, more chatbots to choose from, or the answers themselves.",
  ].map((t) => `<li>${t}</li>`).join("");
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
for (const box of document.querySelectorAll(".plot, #heat, #ranking-table, #switched, #calibration, .chart, .class-plot")) {
  if (still.matches) break;
  box.classList.add("waiting");
  inView(box, () => box.classList.remove("waiting"), { amount: 0.1 });
}
for (const link of document.querySelectorAll("nav a")) {
  inView(link.hash, () => { link.setAttribute("aria-current", "true"); return () => link.removeAttribute("aria-current"); }, { margin: "-45% 0px -45% 0px" });
}
liquidGlass($("top"), { edge: 14, bend: 46, blur: 3 });
liquidGlass($("panel"), { edge: 26, bend: 90, blur: 7 });

// ---------- Data, model choice and cost (extensions/presentation_numbers.py) ----------

const FAMILIES = { davidson: "Davidson (one strength per chatbot)", logistic: "Logistic regression", boosting: "Gradient boosting", forest: "Random forest" };
const INPUTS = { ids: "Chatbots only", eng: "+ 18 prompt values", eng_text: "+ prompt text" };
const MARKS = ["●", "▲", "■"];

function showExtras(x) {
  if (!x) return;
  const c = x.cleaning;
  $("cleaning").innerHTML = `<tbody>
    <tr><th scope="row">Votes in the release</th><td class="num">${number(c.raw)}</td></tr>
    <tr><th scope="row">Removed: more than one turn</th><td class="num">−${number(c.multi_turn)}</td></tr>
    <tr><th scope="row">Votes with one turn</th><td class="num">${number(c.single_turn)}</td></tr>
    <tr><th scope="row">Removed: a chatbot with too few training votes <small>(${c.excluded_models.join(", ")})</small></th><td class="num">−${number(c.ineligible)}</td></tr>
    <tr class="chosen"><th scope="row">Votes used</th><td class="num">${number(c.eligible)}</td></tr></tbody>`;
  $("cutoffs").innerHTML = `<thead><tr><th scope="col">Similarity cutoff</th><th scope="col" class="num">Prompt groups</th></tr></thead><tbody>${
    x.cutoffs.map((r) => `<tr class="${r.official ? "chosen" : ""}"><th scope="row">${r.cutoff}${r.official ? " (used)" : ""}</th><td class="num">${number(r.groups)}</td></tr>`).join("")}</tbody>`;
  const iv = x.intervals, width = (r) => 100 * (r.hi - r.lo);
  $("intervals").innerHTML = `<thead><tr><th scope="col">Resample</th><th scope="col" class="num">95% range of the test gain</th><th scope="col" class="num">Width</th></tr></thead><tbody>${
    [["Single votes", iv.rows, false], ["Whole prompt groups (used)", iv.prompts, true]].map(([label, r, used]) =>
      `<tr class="${used ? "chosen" : ""}"><th scope="row">${label}</th><td class="num">${points(r.lo)} to ${points(r.hi)}</td><td class="num">${width(r).toFixed(3)}</td></tr>`).join("")}</tbody>`;
  const change = 1 - width(iv.prompts) / width(iv.rows);
  $("interval-note").textContent = `Keeping copies together made the range ${percent(Math.abs(change), 1)} ${change > 0 ? "narrower" : "wider"}. `
    + "It stops a test prompt from also being a training prompt. It does not have to widen every range.";

  // Model choice
  const m = x.models, cell = (f, s) => m.table.find((r) => r.family === f && r.feature_set === s);
  $("model-table").innerHTML = `<thead><tr><th scope="col">Model</th>${Object.values(INPUTS).map((t) => `<th scope="col" class="num">${t}</th>`).join("")}</tr></thead><tbody>${
    Object.entries(FAMILIES).map(([f, name]) => `<tr><th scope="row">${name}</th>${Object.keys(INPUTS).map((s) => {
      const r = cell(f, s), mark = m.rules.map((rule, k) => (rule.family === f && rule.feature_set === s ? MARKS[k] : "")).join("");
      const base = f === "davidson" && s === "ids";
      return `<td class="num${mark ? " best" : ""}">${r.log_loss.toFixed(4)}${base ? " <small>(baseline)</small>" : ""}${mark ? ` ${mark}` : ""}</td>`;
    }).join("")}</tr>`).join("")}</tbody>`;
  $("model-note").textContent = `Lower is better. The baseline, global strength only, has ${m.global_log_loss.toFixed(4)}. `
    + "The rule compared only models that read the prompt, and set aside those that fit worse than the baseline (both random forests). "
    + "Settings were tuned on 3 parts of the training votes in turn.";
  gainPlot($("rule-plot"), m.rules.map((r, k) => ({ label: `${MARKS[k]} ${r.rule}`, detail: `${FAMILIES[r.family].split(" (")[0]}, ${INPUTS[r.feature_set]}`,
    gain: r.gain, gain_lo: r.gain_lo, gain_hi: r.gain_hi, gold: r.official })));

  // Cost
  const k = x.cost;
  $("cost-lead").textContent = `An offline scenario on ${number(k.n)} test comparisons between a higher-tier chatbot (GPT-4 and the full Claude models) and a lower-tier one. `
    + `We suppose that a higher-tier answer costs ${k.ratio} units and a lower-tier answer costs 1. A cost-aware policy chooses the higher tier only if its chance to win, minus its chance to lose, `
    + `is more than ${k.lam} × the extra cost (${k.margin.toFixed(2)} here). Nothing is retrained, and the costs are assumptions.`;
  const curve = (name) => k.curves[name].slice().sort((a, b) => a.cost - b.cost || a.score - b.score);
  const f = frame({ lo: 1, hi: k.ratio, ticks: Array.from({ length: k.ratio }, (_, i) => i + 1), format: String, title: "Cost per answer (assumed units)" },
    { lo: 0.3, hi: 0.7, ticks: [0.3, 0.4, 0.5, 0.6, 0.7], format: (t) => Math.round(100 * t), title: "Score per 100 comparisons" },
    narrow() ? 360 : 520, narrow() ? 320 : 300);
  const path = (pts) => pts.map((p, i) => `${i ? "L" : "M"}${f.px(p.cost).toFixed(1)} ${f.py(p.score).toFixed(1)}`).join("");
  const dots = k.policies.map((p) => `<circle class="point${p.policy.startsWith("Prompt") ? " gold" : ""}" cx="${f.px(p.cost)}" cy="${f.py(p.score)}" r="4.5"
    data-tip="${p.policy}<br>Cost ${p.cost.toFixed(3)}, score ${(100 * p.score).toFixed(2)}"/>`).join("");
  $("cost-plot").innerHTML = `<svg viewBox="0 0 ${f.width} ${f.height}" role="img" aria-label="Score against cost for the prompt-aware and global-strength policies. The two curves almost overlap.">
    ${f.axes}<path class="curve steel" d="${path(curve("global"))}"/><path class="curve gold" d="${path(curve("prompt"))}"/>${dots}</svg>`;
  $("cost-policies-title").textContent = `At a margin of ${k.margin.toFixed(2)} (costs 1 and ${k.ratio})`;
  $("cost-policies").innerHTML = `<thead><tr><th scope="col">Policy</th><th scope="col" class="num">Cost per answer</th><th scope="col" class="num">Score per 100</th></tr></thead><tbody>${
    k.policies.map((p) => `<tr><th scope="row">${p.policy}</th><td class="num">${p.cost.toFixed(3)}</td><td class="num">${(100 * p.score).toFixed(2)}</td></tr>`).join("")}</tbody>`;
  $("cost-ratios").innerHTML = `<thead><tr><th scope="col">Cost ratio</th><th scope="col" class="num">Margin</th><th scope="col" class="num">Saving</th><th scope="col" class="num">Score change (95% range)</th></tr></thead><tbody>${
    k.sensitivity.map((r) => `<tr class="${r.ratio === k.ratio ? "chosen" : ""}"><th scope="row">${r.ratio}×</th><td class="num">${r.margin.toFixed(3)}</td><td class="num">${percent(r.saving, 1)}</td>
      <td class="num">${points(r.score_change)} <small>${points(r.lo)} to ${points(r.hi)}</small></td></tr>`).join("")}</tbody>`;
  $("cost-note").textContent = "Saving and score change compare the cost-aware prompt-aware policy with the quality-first one on the same comparisons. "
    + "The margin is an illustration, not chosen on the test votes. The costs leave out tokens, latency and the router itself. "
    + "The global-strength policy makes a similar trade, so this does not show an advantage from reading the prompt.";
}

// ---------- Fallback (extensions/fallback_numbers.py) ----------

const PLAN_STYLE = {
  "Always higher tier, no fallback": "steel",
  "Lower tier first, escalate on a detected loss": "blue",
  "Global-strength pick, fall back to the other": "steel dashed",
  "Prompt-aware pick, fall back to the other": "gold",
};

function showFallback(x, detect, ratio) {
  if (!x) return;
  const plans = x.cascade.filter((r) => r.ratio === ratio && r.detect === detect && !r.plan.includes(" minus "));
  const base = plans.find((r) => r.plan.startsWith("Always"));
  const cheap = plans.find((r) => r.plan.startsWith("Lower"));
  const saving = 1 - cheap.cost / base.cost, diff = cheap.score - base.score;
  $("fallback-finding").textContent = `Starting with the cheaper chatbot and escalating only when the answer is noticed as bad costs ${percent(saving)} less than always paying for the higher tier, `
    + `and scores ${Math.abs(100 * diff).toFixed(1)} points per 100 ${diff >= 0 ? "more" : "less"}.`;
  $("fallback-title").textContent = `${number(x.n_cross)} test comparisons between a higher-tier and a lower-tier chatbot (costs 1 and ${ratio})`;

  const all = x.cascade.filter((r) => r.ratio === ratio && !r.plan.includes(" minus "));
  const f = frame({ lo: 1, hi: ratio + 0.5, ticks: Array.from({ length: ratio }, (_, i) => i + 1), format: String, title: "Expected cost per request (assumed units)" },
    { lo: 0.45, hi: 0.9, ticks: [0.5, 0.6, 0.7, 0.8, 0.9], format: (t) => Math.round(100 * t), title: "Score per 100 requests" },
    narrow() ? 360 : 520, narrow() ? 320 : 300);
  const lines = Object.entries(PLAN_STYLE).map(([plan, cls]) => {
    const pts = all.filter((r) => r.plan === plan).sort((a, b) => a.detect - b.detect);
    const d = pts.map((p, i) => `${i ? "L" : "M"}${f.px(p.cost).toFixed(1)} ${f.py(p.score).toFixed(1)}`).join("");
    const dots = pts.map((p) => `<circle class="point ${cls}${p.detect === detect ? " on" : ""}" cx="${f.px(p.cost)}" cy="${f.py(p.score)}" r="${p.detect === detect ? 6 : 3.5}"
      data-tip="${plan}<br>Notices ${percent(p.detect)} of bad answers<br>Cost ${p.cost.toFixed(2)}, score ${(100 * p.score).toFixed(1)}"/>`).join("");
    return `<path class="curve ${cls}" d="${d}"/>${dots}`;
  }).join("");
  $("fallback-plot").innerHTML = `<svg viewBox="0 0 ${f.width} ${f.height}" role="img" aria-label="Score against cost for four fallback plans">${f.axes}${lines}</svg>`;
  $("fallback-table").innerHTML = `<thead><tr><th scope="col">Plan</th><th scope="col" class="num">Score per 100</th><th scope="col" class="num">Cost per request</th><th scope="col" class="num">Calls per request</th></tr></thead><tbody>${
    plans.map((r) => `<tr class="${r.plan.startsWith("Lower") ? "chosen" : ""}"><th scope="row"><span class="key ${PLAN_STYLE[r.plan]}"></span> ${r.plan}</th><td class="num">${(100 * r.score).toFixed(1)}</td>
      <td class="num">${r.cost.toFixed(2)}</td><td class="num">${r.calls.toFixed(2)}</td></tr>`).join("")}</tbody>`;

  $("fallback-reactive").innerHTML = `<thead><tr><th scope="col">Bad answers noticed</th><th scope="col" class="num">Start with the stronger chatbot</th><th scope="col" class="num">Start with the router's pick</th><th scope="col" class="num">Difference (95% range)</th><th scope="col" class="num">Second calls</th></tr></thead><tbody>${
    x.detect.map((d) => {
      const g = x.reactive.find((r) => r.detect === d && r.first_choice === "global");
      const p = x.reactive.find((r) => r.detect === d && r.first_choice === "prompt");
      const m = x.reactive.find((r) => r.detect === d && r.first_choice === "prompt minus global");
      return `<tr class="${d === detect ? "chosen" : ""}"><th scope="row">${percent(d)}</th><td class="num">${(100 * g.score).toFixed(2)}</td><td class="num">${(100 * p.score).toFixed(2)}</td>
        <td class="num">${points(m.score)} <small>${points(m.score_lo)} to ${points(m.score_hi)}</small></td><td class="num">${percent(g.fallback_rate, 1)}</td></tr>`;
    }).join("")}</tbody>`;

  $("baselines-extra").innerHTML = `<thead><tr><th scope="col">Policy</th><th scope="col" class="num">Score per 100</th><th scope="col" class="num">Picks the loser</th><th scope="col" class="num">Gain over the baseline (95% range)</th></tr></thead><tbody>${
    x.baselines.map((r) => `<tr class="${r.policy.includes("main") ? "chosen" : ""}"><th scope="row">${r.policy}</th><td class="num">${(100 * r.score).toFixed(2)}</td><td class="num">${percent(r.loss_rate, 1)}</td>
      <td class="num">${r.policy.includes("baseline") ? "–" : `${r.gain >= 0 ? "+" : "−"}${Math.abs(r.gain).toFixed(2)} <small>${r.lo.toFixed(2)} to ${r.hi.toFixed(2)}</small>`}</td></tr>`).join("")}</tbody>`;
  $("fallback-note").textContent = `All ${number(x.n_test)} test comparisons for the last two tables. A fallback recovers most of a wrong first pick, so the first pick matters less: `
    + "the router and the stronger chatbot stay within a fraction of a point of each other at every detection rate. The costs, the detection rate and the second answer's quality are assumptions; "
    + "the data has one vote per prompt, so this is an offline scenario, not a measured deployment.";
}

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
  latest(() => call("evaluation"), showEvaluation, $("method-error"))();
  latest(() => call("extras"), showExtras, $("extras-error"))();
  const DETECT = [0.25, 0.5, 0.75, 1], RATIOS = [2, 5, 10];
  const detect = $("detect"), ratio = $("ratio");
  let fallbackData = null;
  const drawFallback = () => {
    $("detect-value").textContent = percent(DETECT[detect.value]);
    $("ratio-value").textContent = `${RATIOS[ratio.value]}×`;
    showFallback(fallbackData, DETECT[detect.value], RATIOS[ratio.value]);
  };
  for (const slider of [detect, ratio]) slider.addEventListener("input", drawFallback);
  latest(() => call("fallback"), (x) => { fallbackData = x; drawFallback(); }, $("fallback-error"))();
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
