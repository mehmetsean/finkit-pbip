"use strict";

const MAX_FILE_BYTES = 20 * 1000 * 1000;
const LOAD_TIMEOUT_MS = 180000;
const app = document.getElementById("local-app");
const status = document.getElementById("status");
const loadButton = document.getElementById("load-runtime");
const runButton = document.getElementById("run-check");
const form = document.getElementById("local-form");
const result = document.getElementById("result");
const useDefault = document.getElementById("use-default");
const ownMap = document.getElementById("own-map");

const state = { bundle: null, python: null, texts: {}, headers: {}, own: {} };

function say(text) {
  status.textContent = text;
}

function withTimeout(promise, ms, what) {
  let timer = null;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(what + " took longer than " + ms / 1000 + " seconds")), ms);
  });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

function addScript(url, integrity) {
  return new Promise((resolve, reject) => {
    const tag = document.createElement("script");
    tag.src = url;
    tag.integrity = integrity;
    tag.crossOrigin = "anonymous";
    tag.onload = resolve;
    tag.onerror = () => reject(new Error("could not load the Python runtime script"));
    document.head.appendChild(tag);
  });
}

async function fetchBundle() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetch("finkit_bundle.json", { signal: controller.signal });
    if (!response.ok) throw new Error("could not load finkit_bundle.json");
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

async function startRuntime() {
  loadButton.disabled = true;
  say("Loading the Python runtime. This can take a minute.");
  try {
    state.bundle = await fetchBundle();
    for (const [table, headers] of Object.entries(state.headers)) showMapper(table, headers);
    await withTimeout(addScript(app.dataset.pyodideUrl, app.dataset.pyodideSri), LOAD_TIMEOUT_MS, "The script download");
    const base = app.dataset.pyodideUrl.replace(/pyodide\.js$/, "");
    const pyodide = await withTimeout(globalThis.loadPyodide({ indexURL: base }), LOAD_TIMEOUT_MS, "The runtime start");
    pyodide.FS.mkdirTree("/finkit_pkg/finkit");
    for (const [path, text] of Object.entries(state.bundle.modules)) {
      pyodide.FS.writeFile("/finkit_pkg/" + path, text);
    }
    pyodide.runPython("import sys\nsys.path.insert(0, '/finkit_pkg')\nfrom finkit.localcheck import run_json");
    state.python = pyodide;
    say("The Python runtime is ready (Pyodide " + app.dataset.pyodideVersion + ").");
    refresh();
  } catch (error) {
    say("The runtime did not load: " + error.message + ". The other pages still work.");
    loadButton.disabled = false;
  }
}

function splitHeader(line) {
  const cells = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else if (ch === '"') {
        quoted = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      quoted = true;
    } else if (ch === ",") {
      cells.push(cell);
      cell = "";
    } else {
      cell += ch;
    }
  }
  cells.push(cell);
  return cells;
}

function firstLine(text) {
  const clean = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
  const end = clean.search(/\r|\n/);
  return end === -1 ? clean : clean.slice(0, end);
}

function readFile(file) {
  if (file.size > MAX_FILE_BYTES) {
    return Promise.reject(new Error(file.name + " is larger than 20 MB"));
  }
  return file.text();
}

function showMapper(table, headers) {
  const box = document.getElementById("mapper-" + table);
  box.replaceChildren();
  for (const column of state.bundle.tables[table].columns) {
    const id = "map-" + table + "-" + column;
    const wrap = document.createElement("div");
    const label = document.createElement("label");
    label.htmlFor = id;
    label.textContent = column + " is in my column";
    const select = document.createElement("select");
    select.id = id;
    select.dataset.table = table;
    select.dataset.column = column;
    const none = document.createElement("option");
    none.value = "";
    none.textContent = "(not in my file)";
    select.appendChild(none);
    for (const header of headers) {
      const option = document.createElement("option");
      option.value = header;
      option.textContent = header;
      select.appendChild(option);
    }
    select.value = headers.includes(column) ? column : "";
    wrap.append(label, select);
    box.appendChild(wrap);
  }
  box.hidden = false;
}

async function onTableFile(input) {
  const table = input.dataset.table;
  const box = document.getElementById("mapper-" + table);
  const file = input.files[0];
  delete state.texts[table];
  box.hidden = true;
  box.replaceChildren();
  if (file) {
    try {
      const text = await readFile(file);
      state.texts[table] = text;
      state.headers[table] = splitHeader(firstLine(text));
      if (state.bundle) showMapper(table, state.headers[table]);
    } catch (error) {
      say(error.message);
      input.value = "";
    }
  }
  refresh();
}

async function onOwnFile(input) {
  const key = input.id.replace("file-", "");
  delete state.own[key];
  if (input.files[0]) {
    try {
      state.own[key] = await readFile(input.files[0]);
    } catch (error) {
      say(error.message);
      input.value = "";
    }
  }
  refresh();
}

function ready() {
  const needed = state.python && state.texts.chart_of_accounts !== undefined && state.texts.journal_lines !== undefined;
  const mapped = useDefault.checked || ["map", "layout", "bridge"].every((k) => state.own[k] !== undefined);
  return Boolean(needed && mapped);
}

function refresh() {
  runButton.disabled = !ready();
  ownMap.hidden = useDefault.checked;
}

function columnMap() {
  const out = {};
  for (const select of document.querySelectorAll("#local-form select[data-table]")) {
    const table = select.dataset.table;
    if (select.value !== "" && select.value !== select.dataset.column && state.texts[table] !== undefined) {
      out[table] = out[table] || {};
      out[table][select.dataset.column] = select.value;
    }
  }
  return JSON.stringify(out);
}

function cents(text) {
  const value = BigInt(text);
  const sign = value < 0n ? "-" : "";
  const abs = value < 0n ? -value : value;
  const whole = (abs / 100n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return sign + whole + "." + (abs % 100n).toString().padStart(2, "0");
}

function cell(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function buildTable(caption, heads, rows, numeric) {
  const wrap = document.createElement("div");
  wrap.className = "wrap";
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", caption);
  wrap.tabIndex = 0;
  const table = document.createElement("table");
  table.appendChild(cell("caption", caption));
  const head = document.createElement("tr");
  for (const h of heads) {
    const th = cell("th", h);
    th.scope = "col";
    head.appendChild(th);
  }
  const thead = document.createElement("thead");
  thead.appendChild(head);
  table.appendChild(thead);
  const body = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    row.forEach((text, i) => {
      if (i === 0) {
        const th = cell("th", text);
        th.scope = "row";
        tr.appendChild(th);
      } else {
        tr.appendChild(cell("td", text, numeric && i >= numeric ? "num" : ""));
      }
    });
    body.appendChild(tr);
  }
  table.appendChild(body);
  wrap.appendChild(table);
  return wrap;
}

function showResult(data) {
  result.replaceChildren();
  const title = document.createElement("h2");
  title.textContent = "Result";
  result.appendChild(title);
  if (!data.ok) {
    result.appendChild(cell("p", "Error: " + data.error, "fail"));
    return;
  }
  const total = data.identities.length;
  const text = total - data.failed + " of " + total + " identity checks passed or were skipped; " + data.failed + " failed. As of " + data.as_of + ".";
  result.appendChild(cell("p", text, data.failed === 0 ? "pass" : "fail"));
  result.appendChild(buildTable("Accounting identities", ["Check", "Status", "Detail"], data.identities, 0));
  const periods = [...new Set(data.statements.map((r) => r[3]))].sort();
  const lines = [];
  const seen = new Map();
  for (const [statement, id, label, period, amount] of data.statements) {
    if (!seen.has(id)) {
      seen.set(id, [statement + " " + label]);
      lines.push(seen.get(id));
    }
    seen.get(id)[periods.indexOf(period) + 1] = cents(amount);
  }
  result.appendChild(buildTable("Statement lines by period", ["Line", ...periods], lines, 1));
  const flow = data.cash_flow.map(([period, net]) => [period, cents(net)]);
  result.appendChild(buildTable("Net change in cash", ["Period", "Net change"], flow, 1));
  result.appendChild(cell("p", "Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance or that the statements are correct for your business. Statements are an analysis of your ledger, not audited, reviewed or compiled financial statements."));
}

function onRun(event) {
  event.preventDefault();
  if (!ready()) return;
  const defaults = state.bundle.defaults;
  const own = state.own;
  const payload = {
    files: state.texts,
    column_map: columnMap(),
    map: useDefault.checked ? defaults.map : own.map,
    layout: useDefault.checked ? defaults.layout : own.layout,
    bridge: useDefault.checked ? defaults.bridge : own.bridge,
  };
  say("Running the check in this tab.");
  runButton.disabled = true;
  setTimeout(() => {
    try {
      state.python.globals.set("payload", JSON.stringify(payload));
      showResult(JSON.parse(state.python.runPython("run_json(payload)")));
      say("Done. The result is below the form.");
    } catch (error) {
      say("The check stopped: " + error.message);
    }
    refresh();
  }, 50);
}

loadButton.addEventListener("click", startRuntime);
useDefault.addEventListener("change", refresh);
form.addEventListener("submit", onRun);
for (const input of form.querySelectorAll("input[data-table]")) {
  input.addEventListener("change", () => onTableFile(input));
}
for (const id of ["file-map", "file-layout", "file-bridge"]) {
  const input = document.getElementById(id);
  input.addEventListener("change", () => onOwnFile(input));
}
