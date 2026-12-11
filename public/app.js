const el = (id) => document.getElementById(id);
const weights = {"Buyer pain":25, "Usability":25, "Differentiation":20, "Demand evidence":20, "Repeatability":10};
const example = "Timing Backtesting Lab\nBuyer: Independent strategy consultants\nBuyer task: Test whether a market signal arrived in time to act\nUsage rights: Original\n\nThis backtesting calculator measures whether a signal became available early enough to change a business decision. A workflow records first public availability, the deadline, and the outcome against a baseline. Use the evidence log template and decision brief to show which signals were actionable.";
const storageKey = "ip-rater-briefs-v1";
let assets = [];
let current = null;
let pasteTimer;
let autoCostShare = null;
const ratingFields = {};

async function request(path, payload, kind) {
  const headers = {"Content-Type": kind ? "application/octet-stream" : "application/json"};
  if (kind) headers["X-File-Kind"] = kind;
  const response = await fetch(path, {method:"POST", headers, body:kind ? payload : JSON.stringify(payload)});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed.");
  return result;
}

async function whileBusy(button, status, action) {
  button.disabled = true;
  status.textContent = "Working…";
  try {
    status.textContent = await action() || "";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function documentChanged() {
  el("valuation").hidden = true;
  el("results").hidden = true;
  current = null;
}

el("text").addEventListener("input", () => {
  documentChanged();
  clearTimeout(pasteTimer);
  const text = el("text").value.trim();
  if (text.length >= 30) pasteTimer = setTimeout(analyzeDocument, 500);
});
el("sample").onclick = () => {
  documentChanged();
  el("text").value = example;
  el("status").textContent = "";
  analyzeDocument();
};

el("file").onchange = async () => {
  const file = el("file").files[0];
  if (!file) return;
  const kind = file.name.split(".").pop().toLowerCase();
  el("file").value = "";
  clearTimeout(pasteTimer);
  await whileBusy(el("discover"), el("status"), async () => {
    const result = await request("/extract", file, kind);
    documentChanged();
    el("text").value = result.text;
    await fillDocument();
    return result.warnings.join(" ");
  });
};

function formatMoney(value, currency) {
  return new Intl.NumberFormat(undefined, {style:"currency", currency, maximumFractionDigits:2}).format(value);
}

function benchmarkText(benchmark) {
  if (!benchmark) return "No clear catalogue match.";
  const match = benchmark.match === "title" ? "Title match" : "Related purpose";
  return "Blue Ocean Tool #" + benchmark.number + " · " + benchmark.group + " · " + match;
}

function applySuggestion() {
  const item = assets.find((asset) => asset.type === el("asset").value);
  const draft = item.suggested;
  el("excerpt").textContent = item.location + " · " + item.excerpt;
  for (const key of ["buyer","job","rights","currency","testPrice","sales","cost"]) {
    el(key).value = draft[key] ?? "";
  }
  autoCostShare = draft.assumptions.cost_share;
  el("sales-basis").textContent = draft.assumptions.sales;
  el("cost-basis").textContent = draft.assumptions.cost;
  for (const [name, value] of Object.entries(draft.ratings)) ratingFields[name].value = value;
  el("evidence").replaceChildren();
  draft.evidence.forEach(addEvidence);
  const {basis, range} = draft.pricing;
  const band = range ? " · " + range.map((amount) => formatMoney(amount, draft.currency)).join("–") : "";
  el("autofill-note").textContent = basis + band + ". " + benchmarkText(draft.benchmark) + " Review usage rights and currency before using the offer price.";

  el("results").hidden = true;
  current = null;
}

el("asset").onchange = applySuggestion;
el("sales").addEventListener("input", () => {
  el("sales-basis").textContent = el("sales").value ? "User-entered quantity" : "";
});
el("cost").addEventListener("input", () => {
  autoCostShare = null;
  el("cost-basis").textContent = el("cost").value ? "User-entered cost" : "";
});
el("testPrice").addEventListener("input", () => {
  if (autoCostShare === null) return;
  const price = el("testPrice").valueAsNumber;
  el("cost").value = Number.isFinite(price) && price >= 0 ? (price * autoCostShare).toFixed(2) : "";
});
async function fillDocument() {
  const text = el("text").value;
  const candidates = await request("/discover", {text});
  if (el("text").value !== text) return;
  assets = candidates;
  el("asset").replaceChildren(...assets.map((item) => new Option(item.type + " · " + item.offer + " · " + formatMoney(item.suggested.testPrice, item.suggested.currency), item.type)));
  applySuggestion();
  el("valuation").hidden = false;
}
function analyzeDocument() {
  clearTimeout(pasteTimer);
  return whileBusy(el("discover"), el("status"), fillDocument);
}
el("discover").onclick = analyzeDocument;

for (const [name, weight] of Object.entries(weights)) {
  const label = document.createElement("label");
  label.textContent = name + " (" + weight + "%)";
  const select = document.createElement("select");
  for (let i = 0; i <= 5; i++) select.add(new Option(i, i));
  ratingFields[name] = select;
  label.append(select);
  el("ratings").append(label);
}

function addEvidence(entry) {
  if (el("evidence").children.length >= 30) return;
  const row = el("evidence-row").content.firstElementChild.cloneNode(true);
  row.querySelector(".remove").onclick = () => row.remove();
  el("evidence").append(row);
  if (entry) {
    row.querySelector(".kind").value = entry.kind;
    row.querySelector(".amount").value = entry.amount;
    row.querySelector(".source").value = entry.source;
  } else {
    row.querySelector("select").focus();
  }
}
el("add").onclick = () => addEvidence();

function briefText(result) {
  const money = (value) => new Intl.NumberFormat(undefined, {style:"currency",currency:result.currency}).format(value);
  const {asset, scenario} = result;
  const basis = result.paid_count ? "paid sales or pilots" : "comparable asking prices";
  let price = "No paid or comparable prices supplied.";
  if (result.anchor !== null) {
    price = result.bounds ? money(result.bounds[0]) + "–" + money(result.bounds[1]) : money(result.anchor);
    price += " observed from " + basis + ". Median " + money(result.anchor) + ".";
  }
  const lines = [
    asset.type + " — " + asset.offer,
    "Deliverable — " + asset.deliverable,
    "Buyer — " + (result.buyer || "To specify"),
    "Buyer’s task — " + (result.job || "To specify"),
    asset.location + " — “" + asset.excerpt + "”",
    "",
    "Commercial readiness — " + result.score + "/100 (your ratings)",
    ...Object.entries(result.ratings).map(([name, value]) => name + " — " + value + "/5"),
    "Usage rights — " + result.rights + " (self-reported)",
    "",
    benchmarkText(result.benchmark),
    "Observed pricing — " + price,
    "Confidence — " + result.confidence,
    "Evidence — " + result.paid_count + " paid, " + result.comparable_count + " comparable asking",
    ...result.evidence.map((row) => row.kind + " · " + money(row.amount) + " · " + row.source),
  ];
  const {pricing} = result;
  lines.push("Suggested offer price — " + money(pricing.amount) + " · " + pricing.basis);
  if (pricing.range) lines.push("Price range — " + pricing.range.map(money).join("–"));
  if (scenario) {
    lines.push("Scenario — " + scenario.sales + " sales at " + money(scenario.unit_price) + " · " + scenario.sales_basis);
    if (scenario.cost !== null) lines.push("Variable cost per sale — " + money(scenario.cost) + " · " + scenario.cost_basis);
    lines.push("Revenue — " + money(scenario.revenue));
    lines.push("Contribution before fixed costs — " + (scenario.contribution === null ? "Enter variable cost to calculate" : money(scenario.contribution)));
  }
  lines.push("", "Next step — " + result.action);
  return lines.join("\n");
}

el("valuation").onsubmit = (event) => {
  event.preventDefault();
  whileBusy(event.submitter, el("form-status"), async () => {
    const form = Object.fromEntries(["text","buyer","job","rights","currency","asset"].map((key) => [key, el(key).value]));
    form.ratings = Object.fromEntries(Object.entries(ratingFields).map(([name, node]) => [name, Number(node.value)]));
    for (const key of ["testPrice","sales","cost"]) form[key] = el(key).value === "" ? null : Number(el(key).value);
    form.evidence = [...el("evidence").children].map((row) => ({
      kind:row.querySelector(".kind").value,
      amount:Number(row.querySelector(".amount").value),
      source:row.querySelector(".source").value,
    }));
    const result = await request("/rate", form);
    if (el("valuation").hidden) return "The document changed. Find assets again.";
    current = {title:result.asset.type + " · " + (result.buyer || result.asset.offer), text:briefText(result)};
    showBrief(current);
  });
};

function showBrief(brief) {
  current = brief;
  el("brief").textContent = brief.text;
  el("saved-status").textContent = "";
  el("results").hidden = false;
  el("results").scrollIntoView({block:"start", behavior:"smooth"});
}

function savedBriefs() {
  try { return JSON.parse(localStorage.getItem(storageKey) || "[]"); }
  catch { return []; }
}

function renderSaved() {
  const items = savedBriefs();
  el("saved").replaceChildren();
  if (!items.length) el("saved").textContent = "No briefs saved on this device.";
  items.forEach((item, index) => {
    const row = document.createElement("div");
    row.className = "saved-row";
    const open = document.createElement("button");
    open.className = "secondary";
    open.textContent = item.title;
    open.onclick = () => showBrief(item);
    const remove = document.createElement("button");
    remove.className = "secondary";
    remove.textContent = "Remove";
    remove.onclick = () => {
      const records = savedBriefs();
      records.splice(index, 1);
      localStorage.setItem(storageKey, JSON.stringify(records));
      renderSaved();
    };
    row.append(open, remove);
    el("saved").append(row);
  });
}

el("save").onclick = () => {
  if (!current) return;
  const records = savedBriefs().filter((item) => item.text !== current.text);
  try {
    localStorage.setItem(storageKey, JSON.stringify([current, ...records]));
    el("saved-status").textContent = "Saved on this device.";
    renderSaved();
  } catch {
    el("saved-status").textContent = "This browser could not save the brief. Download a copy.";
  }
};
el("download").onclick = () => {
  if (!current) return;
  const url = URL.createObjectURL(new Blob([current.text], {type:"text/plain;charset=utf-8"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "ip-rater-decision-brief.txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
renderSaved();
