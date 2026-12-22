"use strict";

const reports = JSON.parse(document.getElementById("reports").textContent);
const el = (id) => document.getElementById(id);
const projectLinks = el("projects");
const picker = el("scenario");
const taxonomy = {
  fraud: { name: "Fraud detection", kicker: "Review operations" },
  credit: { name: "Credit risk", kicker: "Model evaluation" },
  ledger: { name: "Payments ledger", kicker: "Reconciliation and API" },
};
const order = ["fraud", "credit", "ledger"];

function make(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function readHash() {
  const [key, id] = location.hash.slice(1).split("/");
  const project = order.includes(key) ? key : order[0];
  const report = reports[project];
  const view = report.views.find((item) => item.id === id) ??
    report.views.find((item) => item.id === report.control.default);
  return { project, report, view };
}

function show() {
  const { project, report, view } = readHash();
  for (const a of projectLinks.children) {
    if (a.dataset.project === project) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.title = report.title + " | Fintech analytics";
  el("project-kicker").textContent = taxonomy[project].kicker;
  el("title").textContent = report.title;
  el("description").textContent = report.description;
  el("question").textContent = report.question;
  el("headline").textContent = view.headline;
  el("summary").textContent = view.summary;
  el("control-label").textContent = report.control.label;
  if (picker.dataset.project !== project) {
    picker.replaceChildren(...report.views.map((item) => new Option(item.label, item.id)));
    picker.dataset.project = project;
  }
  picker.value = view.id;
  const metrics = el("metrics");
  metrics.style.setProperty("--cards", view.metrics.length);
  metrics.replaceChildren(...view.metrics.map(({ label, value, detail }) => {
    const card = make("div", undefined, "metric");
    card.append(make("dt", label), make("dd", value, "value"), make("dd", detail, "detail-copy"));
    return card;
  }));
  el("chart-title").textContent = view.chart.title;
  el("chart-caption").textContent = view.chart.caption;
  el("chart-axis").textContent = view.chart.axis;
  el("bars").replaceChildren(...view.chart.rows.map(({ label, value, display, detail }) => {
    const row = make("li", undefined, "bar");
    const name = make("span", label, "bar-label");
    if (detail) name.append(make("small", detail));
    const track = make("div", undefined, "bar-track");
    const fill = make("div", undefined, "bar-fill");
    fill.style.width = Math.min(100, 100 * value / view.chart.max) + "%";
    track.setAttribute("aria-hidden", "true");
    track.append(fill);
    row.append(name, track, make("strong", display, "bar-value"));
    return row;
  }));
  el("table-title").textContent = view.table.title;
  const head = make("tr");
  for (const column of view.table.columns) {
    const cell = make("th", column);
    cell.scope = "col";
    head.append(cell);
  }
  el("table-head").replaceChildren(head);
  el("table-body").replaceChildren(...view.table.rows.map((values) => {
    const row = make("tr");
    values.forEach((value, i) => {
      const cell = make(i ? "td" : "th", value);
      if (!i) cell.scope = "row";
      row.append(cell);
    });
    return row;
  }));
  el("methods").replaceChildren(...report.methods.flatMap(({ label, text }) => [make("dt", label), make("dd", text)]));
  const path = project + "/README.md";
  const sourceBase = location.hostname === "sirisuw.github.io"
    ? "https://github.com/sirisuw/fintech-analytics-portfolio/blob/main/"
    : "";
  el("source-link").href = sourceBase + path;
  el("status").textContent = report.title + ", " + view.label + ". " + view.headline;
}

for (const project of order) {
  const link = make("a", taxonomy[project].name);
  link.dataset.project = project;
  link.href = "#" + project;
  projectLinks.append(link);
}
picker.addEventListener("change", () => {
  location.hash = picker.dataset.project + "/" + picker.value;
});
window.addEventListener("hashchange", show);
show();
