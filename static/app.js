/* ============================================================
   TalentFlow candidate board.
   Rows = candidates, columns fill in as each screening returns
   (the enrichment-grid pattern), click a row for the evidence.
   ============================================================ */

// The server runs one model call at a time (see screening.py), so more than
// one in flight would only make rows say "Reading…" while they wait in line.
const CONCURRENCY = 1;
const board = {
  rows: [],
  nextId: 1,
  filter: "all",
  sort: "score",
  selectedId: null,
  running: false,
  limitHit: false,
};

const $ = (id) => document.getElementById(id);

function wordCount(str) {
  const trimmed = (str || "").trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
}

function labelFromText(text) {
  const first = (text || "").split("\n").map((l) => l.trim()).find(Boolean) || "";
  return first.length > 0 && first.length <= 40 ? first : "Pasted resume";
}

function addRow(row) {
  board.rows.push({ id: board.nextId++, status: "queued", result: null, decision: null, ...row });
  render();
}

/* ---------- derived values ---------- */
function rowStats(row) {
  const r = row.result;
  if (!r || r.verdict === "error") return null;
  const matched = (r.matched || []).length;
  const missing = (r.missing || []).length;
  // The model sometimes emits a pseudo-requirement like "AMBIGUOUS NOTE" in the
  // gaps list; it is commentary, not a gap, so never headline it.
  const realGaps = (r.missing || []).filter((m) => !/^\s*(ambiguous\s+)?note\b/i.test(m.requirement || ""));
  const requiredGap = realGaps.find((m) => m.priority !== "nice-to-have") || realGaps[0];
  return { matched, missing, total: matched + missing, gap: requiredGap ? requiredGap.requirement : "" };
}

function visibleRows() {
  let rows = board.rows.filter((row) => {
    if (board.filter === "all") return true;
    return row.status === "done" && row.result && row.result.verdict === board.filter;
  });
  if (board.sort === "score") {
    const rank = (row) => (row.status === "done" && typeof row.result.score === "number" ? row.result.score : -1);
    rows = rows.map((row, i) => [row, i]).sort((a, b) => rank(b[0]) - rank(a[0]) || a[1] - b[1]).map((x) => x[0]);
  }
  return rows;
}

const VERDICT_LABEL = { advance: "Advance", reject: "Reject", ambiguous: "Take a look" };

/* ---------- table rendering ---------- */
function cellsFor(row) {
  const shimmer = '<span class="shimmer"></span>';
  if (row.status === "queued") {
    return [
      '<span class="chip-status">Queued</span>', "", "", "", "", "", "",
    ];
  }
  if (row.status === "running") {
    return [`<span class="chip-status running"><i></i>Reading…</span>`, shimmer, shimmer, shimmer, shimmer, shimmer, ""];
  }
  if (row.status === "error" || !row.result || row.result.verdict === "error") {
    const reason = row.result && row.result.reason ? row.result.reason : "Couldn't screen this one.";
    return [`<span class="verdict v-error">Couldn't screen</span>`, `<span class="err-text" title="${escapeHtml(reason)}">${escapeHtml(reason)}</span>`, "", "", "", "", ""];
  }
  const r = row.result;
  const st = rowStats(row);
  const score = typeof r.score === "number" ? r.score : null;
  const tone = score === null ? "" : score >= 75 ? "hi" : score >= 50 ? "mid" : "lo";
  const meta = r.meta ? `${r.meta.latency_seconds.toFixed(1)}s · $${r.meta.cost_usd.toFixed(3)}` : "";
  const segs = st && st.total
    ? Array.from({ length: Math.min(st.total, 10) }, (_, i) => `<i class="${i < Math.round((st.matched / st.total) * Math.min(st.total, 10)) ? "on" : ""}"></i>`).join("")
    : "";
  return [
    `<span class="verdict v-${r.verdict}">${VERDICT_LABEL[r.verdict] || escapeHtml(r.verdict)}</span>`,
    score === null ? "—" : `<span class="fit"><span class="fit-bar"><b class="${tone}" style="width:${score}%"></b></span><span class="fit-num">${score}</span></span>`,
    st ? `<span class="evidence"><span class="segs">${segs}</span>${st.matched}/${st.total} met</span>` : "—",
    st && st.gap ? `<span class="gap-text" title="${escapeHtml(st.gap)}">${escapeHtml(st.gap)}</span>` : '<span class="muted">None found</span>',
    `<span class="conf">${escapeHtml(r.confidence || "—")}</span>`,
    `<span class="mono">${escapeHtml(meta)}</span>`,
  ];
}

function callCell(row) {
  if (row.status !== "done") return "";
  const on = (d) => (row.decision === d ? " is-on" : "");
  return `<span class="call">
    <button type="button" class="call-btn call-yes${on("advance")}" data-call="advance" aria-label="Advance this candidate" title="Advance (a)">✓</button>
    <button type="button" class="call-btn call-no${on("reject")}" data-call="reject" aria-label="Not a fit" title="Reject (r)">✕</button>
  </span>`;
}

function render() {
  const rows = visibleRows();
  const tbody = $("rows");
  tbody.innerHTML = rows.map((row) => {
    const c = cellsFor(row);
    const fresh = row.fresh ? " fresh" : "";
    const sel = row.id === board.selectedId ? " selected" : "";
    const sub = row.kind === "file" ? "file" : "pasted";
    return `<tr class="row s-${row.status}${fresh}${sel}" data-id="${row.id}" tabindex="0">
      <td class="c-name"><span class="cand-name">${escapeHtml(row.label)}</span><span class="cand-sub">${sub}</span></td>
      <td class="c-verdict" style="--d:0">${c[0]}</td>
      <td class="c-fit" style="--d:1">${c[1]}</td>
      <td class="c-evidence" style="--d:2">${c[2]}</td>
      <td class="c-gap" style="--d:3">${c[3]}</td>
      <td class="c-conf" style="--d:4">${c[4]}</td>
      <td class="c-cost" style="--d:5">${c[5]}</td>
      <td class="c-call">${callCell(row)}</td>
    </tr>`;
  }).join("");
  board.rows.forEach((row) => { row.fresh = false; });

  $("empty-state").hidden = board.rows.length > 0;
  $("grid").hidden = board.rows.length === 0;

  const done = board.rows.filter((r) => r.status === "done" && r.result && r.result.verdict !== "error");
  const count = (v) => done.filter((r) => r.result.verdict === v).length;
  $("stat-total").textContent = board.rows.length;
  $("stat-advance").textContent = count("advance");
  $("stat-ambiguous").textContent = count("ambiguous");
  $("stat-reject").textContent = count("reject");
  const cost = done.reduce((sum, r) => sum + ((r.result.meta && r.result.meta.cost_usd) || 0), 0);
  $("stat-cost").textContent = `$${cost.toFixed(cost < 1 ? 3 : 2)}`;
  $("export-btn").disabled = done.length === 0;
  updateRunControls();
}

function updateRunControls() {
  const jd = $("jd").value.trim();
  const queued = board.rows.filter((r) => r.status === "queued").length;
  const btn = $("run-btn");
  const hint = $("run-hint");
  btn.disabled = board.running || !jd || queued === 0;
  btn.textContent = board.running ? "Screening…" : queued > 1 ? `Screen ${queued} candidates` : "Screen candidate";
  if (board.running) hint.textContent = "Each row fills in as soon as its result lands.";
  else if (board.limitHit) hint.textContent = "Daily demo limit reached. Come back tomorrow, or run it yourself (the repo has a Docker setup).";
  else if (!jd) hint.textContent = "Add the job description to screen against.";
  else if (queued === 0) hint.textContent = board.rows.length ? "Everyone on the board has been screened." : "Add at least one resume.";
  else hint.textContent = `${queued} waiting. About 5 seconds each.`;
}

/* ---------- walking robot ---------- */
const BOT_LINES = { reading: "reading…", cheer: "all screened!", paused: "daily limit hit" };
let botTimer = null;
function setBot(state, ms) {
  const bot = $("bot");
  if (!bot) return;
  clearTimeout(botTimer);
  bot.dataset.state = state;
  $("bot-bubble").textContent = BOT_LINES[state] || "";
  if (ms) botTimer = setTimeout(() => setBot("idle"), ms);
}

/* ---------- screening ---------- */
async function screenRow(row, jobDescription) {
  row.status = "running";
  render();
  const form = new FormData();
  form.append("job_description", jobDescription);
  if (row.kind === "file") form.append("resume_file", row.file);
  else form.append("resume_text", row.text);
  try {
    const response = await fetch("/api/screen", { method: "POST", body: form });
    const result = await response.json();
    if (response.status === 429) {
      // Over the demo's daily limit: put the row back in the queue rather than
      // marking it failed, so nothing is lost and the hint explains why.
      board.limitHit = true;
      row.status = "queued";
      row.result = null;
      render();
      return;
    }
    row.result = result;
    row.status = result.verdict === "error" ? "error" : "done";
    row.fresh = true;
  } catch (err) {
    row.result = { verdict: "error", reason: "Couldn't reach the server. Try again." };
    row.status = "error";
  }
  render();
  if (board.selectedId === row.id) openDrawer(row);
}

async function runAll() {
  const jobDescription = $("jd").value.trim();
  if (board.running || !jobDescription) return;
  board.running = true;
  board.limitHit = false;
  setBot("reading");
  updateRunControls();
  const workers = Array.from({ length: CONCURRENCY }, async () => {
    for (;;) {
      if (board.limitHit) return;
      const next = board.rows.find((r) => r.status === "queued");
      if (!next) return;
      await screenRow(next, jobDescription);
    }
  });
  await Promise.all(workers);
  board.running = false;
  if (board.limitHit) setBot("paused", 6000);
  else setBot("cheer", 2400);
  render();
}

/* ---------- your call ---------- */
async function recordDecision(row, decision) {
  if (row.status !== "done") return;
  row.decision = decision;
  render();
  try {
    await fetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        job_description: row.result.job_description,
        resume_text: row.result.resume_text,
        decision,
      }),
    });
  } catch (err) { /* the on-screen call still stands; calibration is best effort */ }
}

/* ---------- drawer ---------- */
function openDrawer(row) {
  board.selectedId = row.id;
  $("drawer-title").textContent = row.label;
  const body = $("drawer-body");
  body.innerHTML = "";
  if (row.status === "done" || (row.result && row.result.verdict === "error")) {
    const card = renderResultCard(row.result, (decision) => { row.decision = decision; render(); });
    if (row.result.meta) {
      const meta = document.createElement("p");
      meta.className = "result-meta";
      meta.textContent = `Screened in ${row.result.meta.latency_seconds.toFixed(1)}s · about $${row.result.meta.cost_usd.toFixed(3)} · ${row.result.meta.model}`;
      card.appendChild(meta);
    }
    body.appendChild(card);
  } else {
    body.innerHTML = `<p class="drawer-wait">${row.status === "running" ? "Reading this resume against the job description…" : "Queued. Press “Screen candidates” to start."}</p>`;
  }
  $("drawer").classList.add("open");
  $("drawer").setAttribute("aria-hidden", "false");
  $("scrim").hidden = false;
  $("drawer").focus({ preventScroll: true });
  render();
}

function closeDrawer() {
  board.selectedId = null;
  $("drawer").classList.remove("open");
  $("drawer").setAttribute("aria-hidden", "true");
  $("scrim").hidden = true;
  render();
}

/* ---------- export ---------- */
function csvCell(value) {
  let s = value == null ? "" : String(value);
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; // neutralise spreadsheet formulas
  return `"${s.replace(/"/g, '""')}"`;
}

function exportCsv() {
  const header = ["candidate", "verdict", "score", "confidence", "requirements_met", "requirements_total", "biggest_gap", "your_call"];
  const lines = [header.map(csvCell).join(",")];
  visibleRows().filter((r) => r.status === "done" && r.result.verdict !== "error").forEach((row) => {
    const st = rowStats(row);
    lines.push([
      row.label, row.result.verdict, row.result.score, row.result.confidence,
      st ? st.matched : "", st ? st.total : "", st ? st.gap : "", row.decision || "",
    ].map(csvCell).join(","));
  });
  const blob = new Blob([lines.join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "talentflow-shortlist.csv";
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ---------- boot ---------- */
async function loadSampleSet() {
  const kinds = ["strong", "borderline", "weak"];
  const bodies = await Promise.all(kinds.map((k) => fetch(`/api/sample/${k}`).then((r) => r.json()).catch(() => null)));
  bodies.forEach((body) => {
    if (!body || body.status !== "ok") return;
    if (!$("jd").value.trim()) {
      $("jd").value = body.job_description;
      $("jd").dispatchEvent(new Event("input"));
    }
    addRow({ label: labelFromText(body.resume_text), kind: "text", text: body.resume_text });
  });
}

function addFiles(fileList) {
  Array.from(fileList).forEach((file) => {
    addRow({ label: file.name.replace(/\.[^.]+$/, ""), kind: "file", file });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const jd = $("jd");
  jd.addEventListener("input", () => {
    $("jd-count").textContent = `${wordCount(jd.value).toLocaleString()} words`;
    updateRunControls();
  });

  /* dropzone */
  const dz = $("dropzone");
  const input = $("resume-file");
  dz.addEventListener("click", () => input.click());
  dz.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); }
  });
  input.addEventListener("change", () => { addFiles(input.files); input.value = ""; });
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("is-dragging"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("is-dragging"); }));
  dz.addEventListener("drop", (e) => { if (e.dataTransfer && e.dataTransfer.files.length) addFiles(e.dataTransfer.files); });

  /* paste */
  $("paste-btn").addEventListener("click", () => { $("paste-box").hidden = false; $("paste-text").focus(); });
  $("paste-cancel").addEventListener("click", () => { $("paste-box").hidden = true; $("paste-text").value = ""; });
  $("paste-add").addEventListener("click", () => {
    const text = $("paste-text").value.trim();
    if (!text) return;
    addRow({ label: labelFromText(text), kind: "text", text });
    $("paste-text").value = "";
    $("paste-box").hidden = true;
  });

  $("sample-btn").addEventListener("click", loadSampleSet);
  $("empty-sample").addEventListener("click", loadSampleSet);
  $("run-btn").addEventListener("click", runAll);
  $("export-btn").addEventListener("click", exportCsv);

  /* filters + sort */
  $("filters").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    board.filter = chip.dataset.filter;
    document.querySelectorAll("#filters .chip").forEach((c) => c.classList.toggle("is-on", c === chip));
    render();
  });
  $("sort").addEventListener("change", (e) => { board.sort = e.target.value; render(); });

  /* rows */
  $("rows").addEventListener("click", (e) => {
    const tr = e.target.closest("tr.row");
    if (!tr) return;
    const row = board.rows.find((r) => r.id === Number(tr.dataset.id));
    if (!row) return;
    const call = e.target.closest(".call-btn");
    if (call) { e.stopPropagation(); recordDecision(row, call.dataset.call); return; }
    openDrawer(row);
  });

  $("drawer-close").addEventListener("click", closeDrawer);
  $("scrim").addEventListener("click", closeDrawer);

  /* keyboard */
  document.addEventListener("keydown", (e) => {
    const tag = (e.target.tagName || "").toLowerCase();
    if (["input", "textarea", "select"].includes(tag) || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "Escape") { closeDrawer(); return; }
    const rows = visibleRows();
    if (!rows.length) return;
    const idx = rows.findIndex((r) => r.id === board.selectedId);
    if (e.key === "j" || e.key === "k") {
      const next = rows[Math.min(rows.length - 1, Math.max(0, idx + (e.key === "j" ? 1 : -1)))];
      if (idx === -1 && e.key === "k") return;
      openDrawer(idx === -1 ? rows[0] : next);
    } else if (e.key === "Enter" && e.target.closest && e.target.closest("tr.row")) {
      openDrawer(board.rows.find((r) => r.id === Number(e.target.closest("tr.row").dataset.id)));
    } else if ((e.key === "a" || e.key === "r") && idx !== -1) {
      recordDecision(rows[idx], e.key === "a" ? "advance" : "reject");
    }
  });

  render();
});

/* ============ result detail (evidence card) ============ */
const RING_CIRC = 2 * Math.PI * 20; // r = 20 in the 48x48 viewBox

function scoreRing(score) {
  if (typeof score !== "number") return "";
  const cls = score >= 75 ? "score-high" : score >= 50 ? "score-mid" : "score-low";
  const offset = RING_CIRC - RING_CIRC * (score / 100);
  return `
    <div class="ring-wrap" role="img" aria-label="Match score ${score} of 100">
      <svg viewBox="0 0 48 48" aria-hidden="true">
        <circle class="ring-track" cx="24" cy="24" r="20"></circle>
        <circle class="ring-value ${cls}" cx="24" cy="24" r="20"
          style="stroke-dasharray:${RING_CIRC.toFixed(2)};stroke-dashoffset:${offset.toFixed(2)}"></circle>
      </svg>
      <span class="ring-num">${score}</span>
    </div>`;
}

function buildSummary(result) {
  const matched = (result.matched || []).length;
  const missing = (result.missing || []).length;
  const total = matched + missing;
  if (!total) return "";
  const gaps = `${missing} gap${missing === 1 ? "" : "s"}`;
  switch (result.verdict) {
    case "advance":
      return `Strong alignment — ${matched} of ${total} requirements evidenced` +
        (missing ? `, ${gaps} left to probe in the interview.` : ".");
    case "reject":
      return `Key requirements unmet — ${gaps} against ${total} tracked, ${matched} aligned.`;
    case "ambiguous":
      return `Mixed signal — ${matched} aligned, ${gaps}. Worth a human read before deciding.`;
    default:
      return "";
  }
}

function renderResultCard(result, onDecision) {
  const card = document.createElement("div");
  card.className = "result-card";

  if (result.verdict === "error") {
    card.innerHTML = `
      <div class="verdict-row">
        <div class="verdict-headline">
          <div class="verdict-word error">Couldn't screen</div>
          <div class="verdict-meta">no verdict produced</div>
        </div>
      </div>
      <div class="error-reason">${escapeHtml(result.reason || "Unknown error")}</div>
    `;
    return card;
  }

  const GENERIC_MISSING = "no evidence found in resume";

  const requirementItems = (items, annotationKey, emptyNote) =>
    items.length
      ? items.map((item) => {
          const showDetail = item.detail && item.detail.toLowerCase() !== GENERIC_MISSING;
          const priorityTag = item.priority === "nice-to-have" ? "nice-to-have" : "required";
          const annotation = item[annotationKey];
          return `
          <li>
            <span class="req-name">${escapeHtml(item.requirement)}</span>
            <span class="priority-tag priority-${priorityTag}">${priorityTag}</span>
            ${showDetail ? `<span class="req-detail">${escapeHtml(item.detail)}</span>` : ""}
            ${annotation ? `<span class="req-annotation">${escapeHtml(annotation)}</span>` : ""}
          </li>
        `;
        }).join("")
      : `<li class="empty-note">${emptyNote}</li>`;

  const highlightItems = (items) =>
    items.length
      ? items.map((item) => `
          <li>
            <span class="req-name">${escapeHtml(item.detail)}</span>
            ${item.current_mention ? `<span class="req-detail">"${escapeHtml(item.current_mention)}"</span>` : ""}
            ${item.requirement ? `<span class="req-annotation">Addresses: ${escapeHtml(item.requirement)}</span>` : ""}
            ${item.suggestion ? `<span class="req-annotation">${escapeHtml(item.suggestion)}</span>` : ""}
          </li>
        `).join("")
      : '<li class="empty-note">Nothing to highlight — the resume already presents this clearly.</li>';

  const score = typeof result.score === "number" ? result.score : null;
  const matchedCount = (result.matched || []).length;
  const highlightCount = (result.highlights || []).length;
  const missingCount = (result.missing || []).length;
  const summary = buildSummary(result);

  card.innerHTML = `
    <div class="verdict-row">
      ${scoreRing(score)}
      <div class="verdict-headline">
        <div class="verdict-word ${result.verdict}">${escapeHtml(result.verdict)}</div>
        <div class="verdict-meta">AI screening<span class="dot">·</span>confidence: ${escapeHtml(result.confidence || "—")}</div>
      </div>
    </div>
    ${summary ? `<p class="verdict-summary">${escapeHtml(summary)}</p>` : ""}
    <div class="tab-buttons">
      <button type="button" class="tab-btn active" data-tab="aligned">Aligned skills<span class="tab-count">${matchedCount}</span></button>
      <button type="button" class="tab-btn" data-tab="highlight">Highlight more<span class="tab-count">${highlightCount}</span></button>
      <button type="button" class="tab-btn" data-tab="gaps">Gaps<span class="tab-count">${missingCount}</span></button>
    </div>
    <div class="tab-panel" data-panel="aligned">
      <ul class="req-list">${requirementItems(result.matched || [], "relevance", "No aligned skills found.")}</ul>
    </div>
    <div class="tab-panel" data-panel="highlight" hidden>
      <ul class="req-list">${highlightItems(result.highlights || [])}</ul>
    </div>
    <div class="tab-panel" data-panel="gaps" hidden>
      <ul class="req-list">${requirementItems(result.missing || [], "importance", "No gaps found.")}</ul>
    </div>
    <div class="feedback-row">
      <span class="feedback-label">Your actual call on this candidate:</span>
      <button type="button" class="feedback-btn feedback-advance" data-decision="advance">Advance them</button>
      <button type="button" class="feedback-btn feedback-reject" data-decision="reject">Not a fit</button>
      <span class="feedback-note"></span>
    </div>
    <div class="schedule-row" ${result.verdict === "advance" ? "" : "hidden"}>
      <span class="schedule-label">Schedule a real interview</span>
      <div class="schedule-inputs">
        <input type="text" class="schedule-name" placeholder="Candidate name" />
        <input type="email" class="schedule-email" placeholder="Candidate email" />
        <input type="text" class="schedule-title" placeholder="Job title" value="${escapeHtml(guessJobTitle(result.job_description))}" />
        <button type="button" class="schedule-check-btn">Check available times</button>
      </div>
      <div class="schedule-slots" hidden>
        <p class="schedule-slots-label">Pick a day/time — nothing is created until you confirm one below:</p>
        <div class="schedule-slots-list"></div>
        <button type="button" class="schedule-confirm-btn" disabled>Confirm &amp; schedule interview</button>
      </div>
      <div class="schedule-note"></div>
    </div>
  `;

  card.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      card.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      card.querySelectorAll(".tab-panel").forEach((p) => { p.hidden = true; });
      btn.classList.add("active");
      card.querySelector(`.tab-panel[data-panel="${btn.dataset.tab}"]`).hidden = false;
    });
  });

  const feedbackNote = card.querySelector(".feedback-note");
  card.querySelectorAll(".feedback-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      card.querySelectorAll(".feedback-btn").forEach((b) => { b.disabled = true; });
      try {
        const response = await fetch("/api/feedback", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            job_description: result.job_description,
            resume_text: result.resume_text,
            decision: btn.dataset.decision,
          }),
        });
        const body = await response.json();
        feedbackNote.textContent = body.status === "ok"
          ? (body.stored === false
              ? "Thanks. This demo doesn't store anything, so it won't be remembered."
              : "Saved — I'll factor this in for future candidates against this same job description.")
          : "Couldn't save that — try again.";
        // Your actual call overrides the AI's verdict for what you can act
        // on — an AI reject you overturn to "advance them" should still let
        // you schedule them, not just an AI-confirmed advance.
        if (body.status === "ok" && onDecision) onDecision(btn.dataset.decision);
        if (body.status === "ok" && btn.dataset.decision === "advance") {
          card.querySelector(".schedule-row").hidden = false;
        }
      } catch (err) {
        feedbackNote.textContent = "Couldn't save that — try again.";
        card.querySelectorAll(".feedback-btn").forEach((b) => { b.disabled = false; });
      }
    });
  });

  const checkBtn = card.querySelector(".schedule-check-btn");
  if (checkBtn) {
    const nameInput = card.querySelector(".schedule-name");
    const emailInput = card.querySelector(".schedule-email");
    const titleInput = card.querySelector(".schedule-title");
    const scheduleNote = card.querySelector(".schedule-note");
    const slotsSection = card.querySelector(".schedule-slots");
    const slotsList = card.querySelector(".schedule-slots-list");
    const confirmBtn = card.querySelector(".schedule-confirm-btn");
    let selectedSlot = null;

    const formatSlot = (slot) => {
      const start = new Date(slot.start);
      return start.toLocaleString(undefined, {
        weekday: "short", month: "short", day: "numeric",
        hour: "numeric", minute: "2-digit",
      });
    };

    checkBtn.addEventListener("click", async () => {
      const candidateName = nameInput.value.trim();
      const candidateEmail = emailInput.value.trim();
      const jobTitle = titleInput.value.trim();
      if (!candidateName || !candidateEmail || !jobTitle) {
        scheduleNote.textContent = "Candidate name, email, and job title are all required.";
        return;
      }

      checkBtn.disabled = true;
      checkBtn.textContent = "Checking your calendar…";
      scheduleNote.textContent = "";

      try {
        const response = await fetch("/api/available-slots");
        const body = await response.json();
        if (body.status !== "ok" || !body.free_blocks?.length) {
          scheduleNote.textContent = body.reason || "No available slots found on your calendar.";
          return;
        }

        slotsList.innerHTML = body.free_blocks.map((slot, i) => `
          <label class="schedule-slot-option">
            <input type="radio" name="schedule-slot-${card.dataset.cardId || Math.random()}" value="${i}" />
            ${escapeHtml(formatSlot(slot))}
          </label>
        `).join("");
        slotsSection.hidden = false;
        checkBtn.hidden = true;

        slotsList.querySelectorAll("input[type=radio]").forEach((radio) => {
          radio.addEventListener("change", () => {
            selectedSlot = body.free_blocks[Number(radio.value)];
            confirmBtn.disabled = false;
          });
        });
      } catch (err) {
        scheduleNote.textContent = "Couldn't reach the server — try again.";
      } finally {
        checkBtn.disabled = false;
        checkBtn.textContent = "Check available times";
      }
    });

    confirmBtn.addEventListener("click", async () => {
      if (!selectedSlot) return;
      const candidateName = nameInput.value.trim();
      const candidateEmail = emailInput.value.trim();
      const jobTitle = titleInput.value.trim();

      const confirmed = window.confirm(
        `This creates a real Calendar event for ${formatSlot(selectedSlot)}, plus a real Gmail draft ` +
        `(and a Slack post, if enabled) — using your connected accounts. Continue?`
      );
      if (!confirmed) return;

      confirmBtn.disabled = true;
      confirmBtn.textContent = "Scheduling…";
      scheduleNote.textContent = "";

      try {
        const response = await fetch("/api/schedule", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            candidate_name: candidateName,
            candidate_email: candidateEmail,
            job_title: jobTitle,
            slot: selectedSlot,
          }),
        });
        const body = await response.json();

        if (body.status !== "ok") {
          scheduleNote.innerHTML = `<span class="schedule-badge schedule-badge--error">Failed: ${escapeHtml(body.reason || "unknown error")}</span>`;
          return;
        }

        const badge = (label, entry) => {
          if (!entry) return "";
          return entry.created
            ? `<span class="schedule-badge schedule-badge--success">${label} created</span>`
            : `<span class="schedule-badge schedule-badge--error">${label} failed: ${escapeHtml(entry.error || "unknown error")}</span>`;
        };
        const badges = [
          badge("Calendar event", body.calendar_event),
          badge("Gmail draft", body.gmail_draft),
          badge("Slack notification", body.slack_notification),
        ].filter(Boolean).join(" ");

        scheduleNote.innerHTML = badges || "No real integrations are enabled (USE_REAL_* flags are off) — nothing was created.";
        slotsSection.hidden = true;
      } catch (err) {
        scheduleNote.textContent = "Couldn't reach the server — try again.";
      } finally {
        confirmBtn.disabled = false;
        confirmBtn.textContent = "Confirm & schedule interview";
      }
    });
  }

  return card;
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}

function guessJobTitle(jobDescription) {
  // Just a starting guess — real job descriptions often open with a company
  // blurb rather than a clean title line. Always shown in an editable field so
  // a human confirms or fixes it before anything real is created.
  const firstLine = (jobDescription || "").split("\n")[0].trim();
  if (!firstLine) return "";
  return firstLine.length > 70 ? firstLine.slice(0, 70) + "…" : firstLine;
}
