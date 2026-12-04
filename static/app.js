"use strict";

const $ = (id) => document.getElementById(id);
const dateFormatter = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const numberFormatter = new Intl.NumberFormat();
const state = {
  category: "engineering",
  showHidden: false,
  sort: "rank_desc",
  roles: [],
  counts: {},
  pollTimer: null,
  settingsTimer: null,
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: options.body ? { "Content-Type": "application/json" } : {},
    ...options,
  });
  let payload = null;
  try {
    payload = await response.json();
  } catch (_) {
    payload = null;
  }
  if (!response.ok) {
    throw new Error(payload?.detail || `Request failed (${response.status})`);
  }
  return payload;
}

let toastTimer = null;
function toast(message) {
  const element = $("toast");
  element.textContent = message;
  element.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.classList.remove("visible"), 4200);
}

function setStatus(message, type = "") {
  const element = $("search-status");
  element.textContent = message;
  element.className = `status-box ${type}`.trim();
}

function formatTimestamp(iso) {
  if (!iso) return "unknown";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : dateFormatter.format(date);
}

function readUrlState() {
  const params = new URLSearchParams(window.location.search);
  state.category = params.get("category") === "non_engineering" ? "non_engineering" : "engineering";
  state.showHidden = params.get("hidden") === "1";
  state.sort = params.get("sort") === "posted_desc" ? "posted_desc" : "rank_desc";
}

function syncUrlState() {
  const params = new URLSearchParams();
  params.set("category", state.category);
  if (state.showHidden) params.set("hidden", "1");
  params.set("sort", state.sort);
  window.history.replaceState(null, "", `${window.location.pathname}?${params.toString()}`);
}

function setLoading(loading) {
  const button = $("run-search");
  button.disabled = loading;
  button.classList.toggle("is-loading", loading);
  button.setAttribute("aria-busy", String(loading));
}

function renderCv(info) {
  const status = $("cv-status");
  const pill = $("cv-state");
  $("cv-button-label").textContent = info.has_cv ? "Replace CV" : "Upload CV";
  if (info.has_cv) {
    status.textContent = `Active CV: ${info.filename} · Last updated ${formatTimestamp(info.updated_at)} · ${numberFormatter.format(info.char_count)} characters extracted`;
    pill.textContent = "CV active";
    pill.classList.add("active");
  } else {
    status.textContent = "Upload a PDF or DOCX to begin.";
    pill.textContent = "No CV";
    pill.classList.remove("active");
  }
}

function renderCounts() {
  const counts = state.counts || {};
  const engineering = counts.engineering || 0;
  const nonEngineering = counts.non_engineering || 0;
  $("count-engineering").textContent = String(
    engineering + (state.showHidden ? counts.engineering_hidden || 0 : 0)
  );
  $("count-non-engineering").textContent = String(
    nonEngineering + (state.showHidden ? counts.non_engineering_hidden || 0 : 0)
  );
}

function rankClass(rank) {
  if (rank >= 8) return "rank";
  if (rank >= 5) return "rank mid";
  return "rank low";
}

function locationDisplay(role) {
  const location = String(role.location || "").trim();
  const region = String(role.region_label || "").trim();
  const lower = location.toLowerCase();
  const alreadyNamed =
    !region ||
    region === "Other" ||
    lower.includes(region.toLowerCase()) ||
    (region === "USA" && /\b(usa|u\.s\.a\.?|united states)\b/i.test(location)) ||
    (region === "Singapore" && /\bsingapore\b/i.test(location));
  if (alreadyNamed) return escapeHtml(location);
  return `${escapeHtml(location)} <span class="region-pill">${escapeHtml(region)}</span>`;
}

function roleCard(role) {
  const safeUrl = escapeHtml(role.url);
  return `
    <article class="role-card ${role.is_relevant ? "" : "archived"}" data-id="${role.id}">
      <div class="card-top">
        <div class="${rankClass(role.match_rank)}">${role.match_rank}</div>
        <div>
          <h3>Name of the Role: ${escapeHtml(role.role_name)}</h3>
          <div class="company">Name of the Company: ${escapeHtml(role.company)}</div>
        </div>
      </div>
      <dl class="fields">
        <div>
          <dt>When It Was Posted</dt>
          <dd>${escapeHtml(role.posted_text)}</dd>
        </div>
        <div>
          <dt>Location</dt>
          <dd>${locationDisplay(role)}</dd>
        </div>
        <div class="wide">
          <dt>URL to the Posting</dt>
          <dd><a class="posting-url" href="${safeUrl}" title="${safeUrl}" target="_blank" rel="noopener noreferrer">${safeUrl}</a></dd>
        </div>
        <div class="wide">
          <dt>Matching Rank (1-10)</dt>
          <dd><strong>${role.match_rank} / 10</strong></dd>
        </div>
        <div class="wide">
          <dt>Why It Was Considered a Close Match</dt>
          <dd>${escapeHtml(role.match_reason)}</dd>
        </div>
      </dl>
      <div class="card-actions">
        <label class="switch">
          <input class="relevant-toggle" type="checkbox" ${role.is_relevant ? "checked" : ""} />
          <span>${role.is_relevant ? "Relevant" : "Not Relevant"}</span>
        </label>
        <a class="external" href="${safeUrl}" target="_blank" rel="noopener noreferrer">Open posting ↗</a>
      </div>
      <div class="notes">
        <label for="note-${role.id}">User Notes/Comments</label>
        <textarea id="note-${role.id}" data-original="${escapeHtml(role.notes)}">${escapeHtml(role.notes)}</textarea>
        <div class="notes-footer">
          <span class="note-saved">Saved</span>
          <button class="button button-small save-note" type="button">Save note</button>
        </div>
      </div>
    </article>`;
}

function renderRoles() {
  const visible = state.roles.filter((role) => role.category === state.category);
  const grid = $("roles-grid");
  grid.setAttribute(
    "aria-labelledby",
    state.category === "engineering" ? "tab-engineering" : "tab-non_engineering"
  );
  grid.innerHTML = visible.map(roleCard).join("");
  $("empty-state").style.display = visible.length ? "none" : "block";
  const total = (state.counts.engineering || 0) + (state.counts.non_engineering || 0);
  $("results-summary").textContent = total
    ? `${total} relevant USA/Singapore role${total === 1 ? "" : "s"} tracked · showing ${visible.length} here`
    : "No searches yet.";
  renderCounts();
}

async function loadRoles() {
  const params = new URLSearchParams({
    category: "all",
    show_hidden: String(state.showHidden),
    sort: state.sort,
  });
  const payload = await api(`/api/roles?${params}`);
  state.roles = payload.roles;
  state.counts = payload.counts;
  renderRoles();
}

function currentSettings() {
  return {
    lookback_days: Number($("lookback-number").value),
    keywords: $("keywords").value,
  };
}

async function saveSettings() {
  clearTimeout(state.settingsTimer);
  const payload = await api("/api/settings", {
    method: "PUT",
    body: JSON.stringify(currentSettings()),
  });
  $("lookback-range").value = payload.lookback_days;
  $("lookback-number").value = payload.lookback_days;
  return payload;
}

function scheduleSettingsSave() {
  clearTimeout(state.settingsTimer);
  state.settingsTimer = setTimeout(() => {
    saveSettings().catch((error) => toast(error.message));
  }, 350);
}

function syncLookback(source, value) {
  const clamped = Math.min(30, Math.max(1, Number(value) || 1));
  $("lookback-range").value = clamped;
  $("lookback-number").value = clamped;
  if (source === "number") scheduleSettingsSave();
}

async function pollJob(jobId) {
  clearInterval(state.pollTimer);
  let finished = false;
  const tick = async () => {
    if (finished) return;
    try {
      const job = await api(`/api/search/jobs/${jobId}`);
      if (job.status === "failed") {
        finished = true;
        clearInterval(state.pollTimer);
        setLoading(false);
        setStatus(`Search failed: ${job.error || "unknown error"}`, "error");
        toast(job.error || "Search failed.");
        return;
      }
      if (job.status === "completed") {
        finished = true;
        clearInterval(state.pollTimer);
        setLoading(false);
        setStatus(
          `Finished: ${job.found_count} live postings found, ${job.added_count} new roles saved, ${job.skipped_count} skipped.`,
          "success"
        );
        await loadRoles();
        toast(job.added_count ? `${job.added_count} new roles saved.` : "Search complete. No new roles.");
        return;
      }
      setStatus(`Search #${jobId} is running… ${job.found_count} postings found so far.`, "running");
    } catch (error) {
      finished = true;
      clearInterval(state.pollTimer);
      setLoading(false);
      setStatus(error.message, "error");
    }
  };
  state.pollTimer = setInterval(tick, 1500);
  await tick();
}

async function runSearch() {
  setLoading(true);
  try {
    const cv = await api("/api/cv");
    if (!cv.has_cv) {
      toast("Upload your CV first.");
      button.disabled = false;
      return;
    }
    await saveSettings();
    setStatus("Starting search…", "running");
    const started = await api("/api/search", { method: "POST" });
    setStatus(`Search #${started.job_id} queued.`, "running");
    await pollJob(started.job_id);
  } catch (error) {
    button.disabled = false;
    setStatus(error.message, "error");
    toast(error.message);
  }
}

async function saveNote(card) {
  if (card.dataset.saving === "1") return;
  const textarea = card.querySelector("textarea");
  const value = textarea.value;
  if (value === card.dataset.original) return;
  card.dataset.saving = "1";
  try {
    const updated = await api(`/api/roles/${card.dataset.id}`, {
      method: "PATCH",
      body: JSON.stringify({ notes: value }),
    });
    card.dataset.original = updated.notes;
    const saved = card.querySelector(".note-saved");
    saved.classList.add("visible");
    setTimeout(() => saved.classList.remove("visible"), 1200);
  } catch (error) {
    toast(error.message);
  } finally {
    delete card.dataset.saving;
  }
}

function bindEvents() {
  $("cv-file").addEventListener("change", async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const response = await fetch("/api/cv", { method: "POST", body: form });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "CV upload failed.");
      renderCv(payload);
      toast("CV uploaded and parsed.");
    } catch (error) {
      toast(error.message);
    }
    event.target.value = "";
  });

  $("lookback-range").addEventListener("input", (event) => syncLookback("range", event.target.value));
  $("lookback-number").addEventListener("change", (event) => syncLookback("number", event.target.value));
  $("keywords").addEventListener("input", scheduleSettingsSave);
  $("run-search").addEventListener("click", runSearch);

  const tabs = [...document.querySelectorAll(".tab")];
  const selectTab = (tab) => {
    tabs.forEach((item) => {
      const active = item === tab;
      item.classList.toggle("active", active);
      item.setAttribute("aria-selected", String(active));
    });
    state.category = tab.dataset.category;
    syncUrlState();
    renderRoles();
  };
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      let next = index;
      if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
      if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
      if (event.key === "Home") next = 0;
      if (event.key === "End") next = tabs.length - 1;
      tabs[next].focus();
      selectTab(tabs[next]);
    });
  });

  $("show-hidden").addEventListener("change", async (event) => {
    state.showHidden = event.target.checked;
    syncUrlState();
    await loadRoles();
  });
  $("sort-select").addEventListener("change", async (event) => {
    state.sort = event.target.value;
    syncUrlState();
    await loadRoles();
  });

  $("roles-grid").addEventListener("change", async (event) => {
    const card = event.target.closest(".role-card");
    if (!card || !event.target.matches(".relevant-toggle")) return;
    const relevant = event.target.checked;
    try {
      await saveNote(card);
      await api(`/api/roles/${card.dataset.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_relevant: relevant }),
      });
      event.target.nextElementSibling.textContent = relevant ? "Relevant" : "Not Relevant";
      card.classList.toggle("archived", !relevant);
      await loadRoles();
    } catch (error) {
      event.target.checked = !relevant;
      toast(error.message);
    }
  });

  $("roles-grid").addEventListener("click", (event) => {
    const button = event.target.closest(".save-note");
    if (!button) return;
    saveNote(button.closest(".role-card"));
  });

  $("roles-grid").addEventListener("focusout", (event) => {
    if (!event.target.matches("textarea")) return;
    const card = event.target.closest(".role-card");
    if (card) saveNote(card);
  });
}

async function initialise() {
  bindEvents();
  readUrlState();
  document.querySelectorAll(".tab").forEach((tab) => {
    const active = tab.dataset.category === state.category;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  $("show-hidden").checked = state.showHidden;
  $("sort-select").value = state.sort;
  syncUrlState();
  try {
    const [cvInfo, settings, health] = await Promise.all([
      api("/api/cv"),
      api("/api/settings"),
      api("/api/health"),
    ]);
    renderCv(cvInfo);
    syncLookback("init", settings.lookback_days);
    $("keywords").value = settings.keywords;
    const badge = $("health-badge");
    if (health.providers.length === 0) {
      badge.textContent = "No live job source configured — check .env";
      badge.className = "badge badge-warn";
    } else {
      badge.textContent = `Live source: ${health.providers.join(", ")} · ${health.llm_model}`;
      badge.className = "badge badge-ok";
    }
    await loadRoles();
    const latest = await api("/api/search/status");
    if (latest && (latest.status === "queued" || latest.status === "running")) {
      setLoading(true);
      await pollJob(latest.id);
    }
  } catch (error) {
    setStatus(error.message, "error");
    toast(error.message);
  }
}

initialise();
