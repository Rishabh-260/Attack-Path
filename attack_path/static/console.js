"use strict";

const byId = (id) => document.getElementById(id);
const setup = byId("setup");
const active = byId("active-session");
const scenarioSelect = byId("scenario");
const roleSelect = byId("role");
const controlFields = byId("controls");
const actionSelect = byId("action");
const targetSelect = byId("target");
const auditPanel = byId("audit-panel");
const auditRows = byId("audit-events");
const latest = byId("latest");
const errorBox = byId("error");
const zoneNames = ["Edge", "Services", "Restricted"];
const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "medium" });

let scenarios = [];
let currentSession = null;
let token = "";
let busy = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function options(select, entries, labelKey) {
  const previous = select.value;
  select.replaceChildren(...entries.map((entry) => new Option(entry[labelKey], entry.id)));
  if (entries.some((entry) => entry.id === previous)) select.value = previous;
}

async function api(path, { bearer, body } = {}) {
  const headers = { Accept: "application/json" };
  if (bearer) headers.Authorization = `Bearer ${bearer}`;
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${response.status}).`);
  }
  return data;
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = !message;
}

async function duringRequest(callback) {
  if (busy) return;
  busy = true;
  showError("");
  const buttons = [...document.querySelectorAll("form button, #refresh, #new-session")];
  for (const button of buttons) button.disabled = true;
  try {
    await callback();
  } catch (error) {
    showError(error.message);
  } finally {
    busy = false;
    for (const button of buttons) button.disabled = false;
    byId("create").disabled = scenarios.length === 0;
  }
}

function loadControls() {
  const scenario = scenarios.find((entry) => entry.id === scenarioSelect.value);
  byId("scenario-description").textContent = scenario.description;
  for (const label of controlFields.querySelectorAll("label")) label.remove();
  for (const control of scenario.controls) {
    const label = element("label", "", "option");
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.name = control.id;
    checkbox.checked = control.enabled_by_default;
    label.append(checkbox, element("span", control.label));
    controlFields.append(label);
  }
}

function renderSession() {
  const session = currentSession;
  setup.hidden = Boolean(session);
  active.hidden = !session;
  byId("new-session").hidden = !session;
  auditPanel.hidden = !session;
  byId("progress-area").hidden = !session;
  byId("stages").hidden = !session;

  for (const zone of zoneNames) {
    const hosts = (session?.hosts ?? []).filter((host) => host.zone === zone);
    const list = byId(`zone-${zone.toLowerCase()}`);
    list.replaceChildren();
    if (!hosts.length) list.append(element("li", "No visible hosts", "empty"));
    for (const host of hosts) {
      const selected = host.id === session.context;
      const card = element("li", "", selected ? "host current" : "host");
      card.append(element("span", host.name), element("small", host.service));
      if (selected) card.append(element("span", "Current context", "context-label"));
      list.append(card);
    }
  }

  if (!session) {
    byId("stages").replaceChildren();
    byId("inventory-summary").textContent = "Discovered hosts and your current context.";
    byId("path-summary").textContent = "Start a session to see its stages.";
    return;
  }

  const count = session.hosts.length;
  const done = session.completed_stages;
  byId("inventory-summary").textContent = `${count} ${count === 1 ? "host" : "hosts"} visible in this session.`;
  byId("path-summary").textContent = `${session.name} · ${done} of ${session.stages.length} stages complete`;
  byId("progress").max = session.stages.length;
  byId("progress").value = done;
  byId("stages").replaceChildren(...session.stages.map((stage, index) => {
    const item = element("li", "", "stage");
    const completed = index < done;
    if (completed) item.classList.add("done");
    if (index === done) {
      item.classList.add("active");
      item.setAttribute("aria-current", "step");
    }
    const numeral = element("span", completed ? "✓" : String(index + 1), "stage-index");
    numeral.setAttribute("aria-hidden", "true");
    const content = element("div", stage.label);
    if (completed) content.append(element("span", " (complete)", "sr-only"));
    if (stage.clue) content.append(element("p", stage.clue));
    item.append(numeral, content);
    return item;
  }));
  byId("active-role").textContent = session.role === "observer" ? "Observer" : "Participant";
  byId("identity").textContent = session.identity;
  byId("context").textContent = session.hosts.find((host) => host.id === session.context).name;
  options(actionSelect, session.actions, "label");
  options(targetSelect, session.hosts, "name");
  byId("token-value").value = token;
}

function humanize(value) {
  return value[0].toUpperCase() + value.slice(1).replaceAll("_", " ");
}

function auditRow(event) {
  const row = element("tr");
  row.setAttribute("role", "row");
  const action = currentSession.actions.find((entry) => entry.id === event.action);
  const host = currentSession.hosts.find((entry) => entry.id === event.target);
  const evidence = element("td", event.message);
  if (event.profile) evidence.append(element("small", event.profile, "evidence-profile"));
  row.append(
    element("td", timeFormat.format(new Date(event.created_at))),
    element("td", action?.label ?? (event.action ? humanize(event.action) : "Session")),
    element("td", host?.name ?? (event.target ? humanize(event.target) : "—")),
    element("td", humanize(event.outcome), `outcome ${event.outcome}`),
    evidence,
  );
  for (const cell of row.cells) cell.setAttribute("role", "cell");
  return row;
}

async function refreshAudit() {
  const events = await api("/api/audit", { bearer: token });
  auditRows.replaceChildren(...events.map(auditRow));
}

async function openSession(session, bearer) {
  currentSession = session;
  token = bearer;
  byId("key").value = "";
  byId("resume-token").value = "";
  latest.hidden = true;
  latest.replaceChildren();
  byId("copy-status").textContent = "";
  byId("token-value").type = "password";
  auditRows.replaceChildren();
  renderSession();
  actionSelect.focus();
  await refreshAudit();
}

scenarioSelect.addEventListener("change", loadControls);
roleSelect.addEventListener("change", () => {
  byId("role-description").textContent = roleSelect.value === "observer"
    ? "Observers can discover and inspect visible services."
    : "Participants can advance the scenario.";
});

byId("session-form").addEventListener("submit", (event) => {
  event.preventDefault();
  duringRequest(async () => {
    const controls = Object.fromEntries(
      Array.from(controlFields.querySelectorAll("input"), (input) => [input.name, input.checked]),
    );
    const data = await api("/api/session", {
      bearer: byId("key").value.trim(),
      body: { scenario: scenarioSelect.value, role: roleSelect.value, controls },
    });
    await openSession(data.session, data.token);
  });
});

byId("resume-form").addEventListener("submit", (event) => {
  event.preventDefault();
  duringRequest(async () => {
    const bearer = byId("resume-token").value.trim();
    const session = await api("/api/session", { bearer });
    await openSession(session, bearer);
  });
});

byId("action-form").addEventListener("submit", (event) => {
  event.preventDefault();
  duringRequest(async () => {
    const data = await api("/api/actions", {
      bearer: token,
      body: { action: actionSelect.value, target: targetSelect.value },
    });
    currentSession = data.session;
    renderSession();
    const result = data.event;
    latest.replaceChildren(element("strong", humanize(result.outcome), `outcome ${result.outcome}`));
    latest.append(element("p", result.message));
    if (result.profile) latest.append(element("p", result.profile));
    latest.hidden = false;
    await refreshAudit();
  });
});

byId("refresh").addEventListener("click", () => duringRequest(async () => {
  currentSession = await api("/api/session", { bearer: token });
  renderSession();
  await refreshAudit();
}));

byId("new-session").addEventListener("click", () => {
  currentSession = null;
  token = "";
  byId("token-value").value = "";
  byId("token-value").closest("details").open = false;
  actionSelect.replaceChildren();
  targetSelect.replaceChildren();
  latest.replaceChildren();
  auditRows.replaceChildren();
  showError("");
  renderSession();
  scenarioSelect.focus();
});

byId("copy-token").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(token);
    byId("copy-status").textContent = "Token copied.";
  } catch {
    const field = byId("token-value");
    field.type = "text";
    field.select();
    byId("copy-status").textContent = "Copy the selected token.";
  }
});

duringRequest(async () => {
  scenarios = await api("/api/scenarios");
  options(scenarioSelect, scenarios, "name");
  scenarioSelect.disabled = false;
  loadControls();
});
