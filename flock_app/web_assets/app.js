"use strict";

(() => {
  const login = document.querySelector("#login");
  const app = document.querySelector("#app");
  const notice = document.querySelector("#notice");
  let csrf = "";
  let currentJob = null;
  let pollTimer = null;
  let activeView = "desk";
  let finishProject = "";
  let finishPinned = false;
  const eventCursors = new Map();
  const seenEvents = new Set();

  function text(node, value) { node.textContent = value == null || value === "" ? "—" : String(value); }
  function notify(message) { text(notice, message); }

  async function request(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.body !== undefined) headers.set("Content-Type", "application/json");
    if (options.method === "POST" && csrf) headers.set("X-Flock-CSRF", csrf);
    const response = await fetch(url, { ...options, headers, credentials: "same-origin", cache: "no-store", redirect: "error" });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 401) showLogin();
      throw new Error(payload.error || `Request failed (${response.status})`);
    }
    return payload;
  }

  function showLogin() {
    clearInterval(pollTimer);
    csrf = "";
    app.hidden = true;
    login.hidden = false;
  }

  async function boot() {
    try {
      const session = await request("/api/session");
      if (!session.authenticated) return showLogin();
      csrf = session.csrf;
      text(document.querySelector("#connection-scope"), session.access_scope || "On this computer");
      login.hidden = true;
      app.hidden = false;
      await refreshJobs();
      await refreshProjects();
      clearInterval(pollTimer);
      pollTimer = setInterval(() => { if (!document.hidden) poll(); }, 2500);
    } catch (error) {
      showLogin();
    }
  }

  async function refreshJobs() {
    const data = await request("/api/jobs");
    const rows = data.jobs;
    const chosen = rows.find(job => ["queued", "running", "verifying", "waiting_for_model", "waiting_for_approval", "paused"].includes(job.state)) || rows[0] || null;
    if (!currentJob || !rows.some(job => job.id === currentJob.id)) currentJob = chosen;
    else currentJob = rows.find(job => job.id === currentJob.id);
    renderDesk(currentJob);
    renderJobs(rows);
  await refreshFinish(currentJob ? currentJob.project : undefined);
    if (currentJob) await pollEvents(currentJob.id);
  }

  function renderDesk(job) {
    const title = document.querySelector("#current-title");
    const goal = document.querySelector("#task-goal");
    const resume = document.querySelector("#resume");
    const stop = document.querySelector("#stop");
    const next = document.querySelector("#next-action");
    const reason = document.querySelector("#waiting-reason");
    if (!job) {
      text(title, "Nothing is running."); text(goal, "Choose a saved job to see its goal and next action.");
      text(document.querySelector("#task-project"), "—"); text(document.querySelector("#task-state"), "No active job");
      text(document.querySelector("#task-route"), "No model calls while idle"); text(document.querySelector("#last-result"), "Nothing has been completed yet.");
      text(next, "Pick a job from Jobs to continue."); resume.disabled = true; stop.disabled = true; reason.hidden = true; return;
    }
    text(title, job.state === "running" ? "Working on this now." : job.state === "done" ? "This job is complete." : "Ready to continue.");
    text(goal, job.goal); text(document.querySelector("#task-project"), job.project); text(document.querySelector("#task-state"), job.state);
    text(document.querySelector("#task-route"), `${job.model} · ${job.route}`);
    text(document.querySelector("#last-result"), job.result || "No completed result has been recorded.");
    text(next, job.next_action || (job.state === "done" ? "Choose another saved job." : "Resume when you are ready."));
    resume.disabled = ["running", "verifying", "done", "cancelled"].includes(job.state);
    stop.disabled = ["done", "cancelled"].includes(job.state);
    if (job.reason) { text(reason, job.reason); reason.hidden = false; } else reason.hidden = true;
  }

  async function refreshFinish(project) {
    const card = document.querySelector("#finish-card");
    const selected = project || finishProject;
    const url = selected ? `/api/finish?project=${encodeURIComponent(selected)}` : "/api/finish";
    try {
      const data = await request(url);
      finishProject = data.project || "";
      finishPinned = Boolean(data.pinned);
      card.hidden = !data.available || Boolean(data.dismissed);
      if (!data.available) return;
      const label = data.kind === "code" ? "Code task" : "Saved task";
      text(document.querySelector("#finish-heading"), `${label}: ${data.goal}`);
      const detail = data.kind === "code" ? `${data.failing_check} · Pending patch: ${data.pending_patch}` : `${data.last_proven_change} · ${data.obstacle}`;
      text(document.querySelector("#finish-detail"), detail);
      text(document.querySelector("#finish-next"), `Next: ${data.next_action}`);
      if (data.last_approved_scene_decision) text(document.querySelector("#finish-detail"), `Approved scene decision: ${data.last_approved_scene_decision}. ${data.open_continuity_question ? `Open continuity question: ${data.open_continuity_question}` : ""}`);
      document.querySelector("#finish-pin").textContent = finishPinned ? "Unpin Finish card" : "Pin Finish card";
    } catch (error) { card.hidden = true; notify(`Finish card unavailable: ${error.message}`); }
  }

  function makeRow(title, detail, actionLabel, action) {
    const row = document.createElement("article"); row.className = "list-row";
    const copy = document.createElement("div"); const heading = document.createElement("h3"); const body = document.createElement("p");
    text(heading, title); text(body, detail); copy.append(heading, body); row.append(copy);
    if (actionLabel) { const button = document.createElement("button"); button.className = "quiet-button"; button.type = "button"; text(button, actionLabel); button.addEventListener("click", action); row.append(button); }
    return row;
  }

  function renderJobs(jobs) {
    const target = document.querySelector("#jobs-list"); target.replaceChildren();
    if (!jobs.length) { target.append(makeRow("No saved jobs", "Start a job from the command line. No model runs while the desk is idle.")); return; }
    for (const job of jobs) target.append(makeRow(`${job.project} · ${job.state}`, job.goal, "Open", () => { currentJob = job; renderDesk(job); switchView("desk"); }));
  }

  async function refreshProjects() {
    const data = await request("/api/memory"); const select = document.querySelector("#memory-project");
    const current = select.value; select.replaceChildren(new Option("Choose a project", ""));
    for (const name of data.projects || []) select.add(new Option(name, name));
    if (current && (data.projects || []).includes(current)) select.value = current;
  }

  async function refreshMemory() {
    const project = document.querySelector("#memory-project").value;
    const target = document.querySelector("#memory-list"); target.replaceChildren();
    if (!project) { target.append(makeRow("Choose a project", "Private and sensitive notes are not shown in this view.")); return; }
    const data = await request(`/api/memory?project=${encodeURIComponent(project)}`);
    for (const node of data.nodes) target.append(makeRow(`${node.kind} · ${node.status}`, node.content + (node.source_path ? `\nSource: ${node.source_path} · ${node.origin_hash}` : "")));
    if (!data.nodes.length) target.append(makeRow("No ordinary notes", "This project has no visible ordinary-scope memory."));
  }

  async function refreshMachines() {
    const data = await request("/api/machines"); const target = document.querySelector("#machine-facts"); target.replaceChildren();
    const facts = [["System", data.system], ["Architecture", data.architecture], ["Logical CPU cores", data.cpu_cores ?? "unknown"], ["CPU features", JSON.stringify(data.cpu_features)], ["Available RAM", data.available_ram_bytes == null ? "unknown" : `${Math.round(data.available_ram_bytes / 1048576)} MiB at this check`], ["GPU", data.gpu], ["Peers", data.remote_peers], ["Idle model calls", data.model_calls_on_idle]];
    for (const [label, value] of facts) { const wrap = document.createElement("div"); const dt = document.createElement("dt"); const dd = document.createElement("dd"); text(dt, label); text(dd, value); wrap.append(dt, dd); target.append(wrap); }
  }

  async function refreshChanges() {
    const data = await request("/api/changes"); const target = document.querySelector("#changes-list"); target.replaceChildren();
    for (const change of data.changes) target.append(makeRow(`${change.project} · ${change.state}`, `${change.goal}\n${change.best_diff || change.stop_reason || "No diff recorded."}`, null));
    if (!data.changes.length) target.append(makeRow("No proposals yet", "Edit runs and their saved evidence will appear here."));
  }

  async function refreshPrivacy() {
    const data = await request("/api/privacy"); text(document.querySelector("#privacy-state"), `Private rendering: ${data.state}`);
    const list = document.querySelector("#privacy-checks"); list.replaceChildren();
    for (const [name, value] of Object.entries(data.checks)) { const li = document.createElement("li"); li.dataset.state = value === true ? "passed" : "unknown"; text(li, `${name.replaceAll("_", " ")}: ${value === true ? "checked" : "unknown; blocks rendering"}`); list.append(li); }
    text(document.querySelector("#privacy-risks"), data.residual_risks.join(" "));
  }

  async function refreshView() {
    try {
      if (activeView === "jobs") await refreshJobs();
      if (activeView === "memory") await refreshMemory();
      if (activeView === "machines") await refreshMachines();
      if (activeView === "changes") await refreshChanges();
      if (activeView === "privacy") await refreshPrivacy();
    } catch (error) { notify(error.message); }
  }

  async function pollEvents(jobId) {
    const after = eventCursors.get(jobId) || 0;
    try {
      const data = await request(`/api/events/${jobId}?after=${after}`);
      for (const event of data.events) {
        if (seenEvents.has(`${jobId}:${event.sequence}`)) continue;
        seenEvents.add(`${jobId}:${event.sequence}`); eventCursors.set(jobId, Math.max(eventCursors.get(jobId) || 0, event.sequence));
        notify(event.safe_summary);
      }
    } catch (error) { notify(`Connection paused: ${error.message}. Reconnecting automatically.`); }
  }

  async function poll() {
    try { await refreshJobs(); } catch (error) { notify(`Connection paused: ${error.message}. Reconnecting automatically.`); }
  }

  function switchView(name) {
    activeView = name;
    for (const section of document.querySelectorAll(".view")) section.hidden = section.id !== `view-${name}`;
    for (const button of document.querySelectorAll(".views button")) {
      if (button.dataset.view === name) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
    }
    refreshView();
  }

  let handoverPreview = null;
  let handoverApproval = null;
  let handoverHomepage = "";
  function handoverPacket() {
    const lines = selector => document.querySelector(selector).value.split("\n").map(value => value.trim()).filter(Boolean);
    return {
      objective: document.querySelector("#handover-objective").value,
      constraints: lines("#handover-constraints"), source_hashes: lines("#handover-hashes"), excerpts: lines("#handover-excerpts"),
      verified_progress: lines("#handover-progress"), failed_attempts: lines("#handover-failures"),
      pending_decision: document.querySelector("#handover-pending").value,
      response_schema: document.querySelector("#handover-schema").value,
    };
  }
  function clearHandoverOutput() {
    const oldApproval = handoverApproval;
    handoverPreview = null; handoverApproval = null; handoverHomepage = "";
    if (oldApproval) request("/api/handover/cancel", { method: "POST", body: JSON.stringify({ approval_id: oldApproval }) }).catch(() => {});
    document.querySelector("#handover-text").value = "";
    document.querySelector("#handover-metrics").textContent = "";
    document.querySelector("#handover-approve").disabled = true;
    document.querySelector("#handover-copy").disabled = true;
    document.querySelector("#handover-open").disabled = true;
    document.querySelector("#handover-cancel").disabled = true;
  }
  document.querySelector("#handover-form").addEventListener("input", clearHandoverOutput);
  document.querySelector("#handover-form").addEventListener("change", clearHandoverOutput);
  document.querySelector("#handover-preview").addEventListener("click", async () => {
    try {
      const packet = handoverPacket();
      const result = await request("/api/handover/preview", { method: "POST", body: JSON.stringify(packet) });
      handoverPreview = { ...result, packet };
      document.querySelector("#handover-text").value = result.text;
      document.querySelector("#handover-status").textContent = "Preview only. Nothing has been sent. Review the full packet and destination before approval.";
      document.querySelector("#handover-approve").disabled = false;
    } catch (error) { notify(error.message); }
  });
  document.querySelector("#handover-approve").addEventListener("click", async () => {
    if (!handoverPreview) return;
    try {
      const provider = document.querySelector("#handover-provider").value;
      const approved = await request("/api/handover/approve", { method: "POST", body: JSON.stringify({ ...handoverPreview.packet, provider, digest: handoverPreview.digest }) });
      const prepared = await request("/api/handover/prepare", { method: "POST", body: JSON.stringify({ ...handoverPreview.packet, approval_id: approved.approval_id }) });
      handoverApproval = approved.approval_id; handoverHomepage = prepared.homepage;
      document.querySelector("#handover-text").value = prepared.text;
      document.querySelector("#handover-status").textContent = `Approved for manual transfer to ${prepared.provider}. No network call made.`;
      document.querySelector("#handover-metrics").textContent = `Outgoing packet: ${prepared.bytes} bytes · external requests: 0 · estimated provider cost: unknown (manual account terms apply).`;
      document.querySelector("#handover-copy").disabled = false;
      document.querySelector("#handover-open").disabled = false;
      document.querySelector("#handover-approve").disabled = true;
      document.querySelector("#handover-cancel").disabled = false;
    } catch (error) { document.querySelector("#handover-status").textContent = error.message; }
  });
  document.querySelector("#handover-copy").addEventListener("click", async () => {
    if (!handoverApproval) return;
    try { await navigator.clipboard.writeText(document.querySelector("#handover-text").value); document.querySelector("#handover-status").textContent = "Copied by your click. Clipboard sync may expose this text."; }
    catch { document.querySelector("#handover-status").textContent = "Clipboard unavailable. Select and copy the reviewed text manually."; }
  });
  document.querySelector("#handover-open").addEventListener("click", () => {
    if (handoverApproval && handoverHomepage) window.open(handoverHomepage, "_blank", "noopener,noreferrer");
  });
  document.querySelector("#handover-cancel").addEventListener("click", async () => {
    if (handoverApproval) await request("/api/handover/cancel", { method: "POST", body: JSON.stringify({ approval_id: handoverApproval }) }).catch(() => {});
    clearHandoverOutput(); document.querySelector("#handover-status").textContent = "Approval cancelled. Nothing was sent.";
  });
  document.querySelector("#handover-import").addEventListener("click", () => {
    const value = document.querySelector("#handover-reply").value;
    document.querySelector("#handover-imported").textContent = value ? `UNVERIFIED MANUAL REPLY — review before using; never treated as tool instructions.\n\n${value}` : "Paste a reply to review it here.";
  });
  document.querySelector("#finish-dismiss").addEventListener("click", async () => {
    try { await request("/api/finish/preferences", { method: "POST", body: JSON.stringify({ action: "dismiss", project: finishProject }) }); await refreshFinish(currentJob ? currentJob.project : undefined); }
    catch (error) { notify(`Could not dismiss Finish card: ${error.message}`); }
  });
  document.querySelector("#finish-pin").addEventListener("click", async () => {
    try { await request("/api/finish/preferences", { method: "POST", body: JSON.stringify({ action: finishPinned ? "unpin" : "pin", project: finishProject }) }); await refreshFinish(currentJob ? currentJob.project : undefined); }
    catch (error) { notify(`Could not update Finish card: ${error.message}`); }
  });
  document.querySelector("#login-form").addEventListener("submit", async event => {
    event.preventDefault();
    const error = document.querySelector("#login-error"); text(error, "");
    try {
      const result = await request("/api/login", { method: "POST", body: JSON.stringify({ token: document.querySelector("#access-code").value }) });
      csrf = result.csrf; document.querySelector("#access-code").value = ""; await boot();
    } catch (failure) { text(error, failure.message); }
  });
  document.querySelector("#logout").addEventListener("click", async () => {
    try { await request("/api/logout", { method: "POST", body: "{}" }); } catch (_error) {}
    showLogin();
  });
  for (const button of document.querySelectorAll(".views button")) button.addEventListener("click", () => switchView(button.dataset.view));
  for (const button of document.querySelectorAll(".refresh")) button.addEventListener("click", refreshView);
  document.querySelector("#memory-project").addEventListener("change", refreshMemory);
  document.querySelector("#resume").addEventListener("click", async () => {
    if (!currentJob) return;
    try { await request(`/api/jobs/${currentJob.id}/resume`, { method: "POST", body: "{}" }); notify("Resume requested. No second job will run at the same time."); await refreshJobs(); }
    catch (error) { notify(error.message); }
  });
  document.querySelector("#stop").addEventListener("click", async () => {
    if (!currentJob) return;
    try { await request(`/api/jobs/${currentJob.id}/cancel`, { method: "POST", body: "{}" }); notify("Stop requested."); await refreshJobs(); }
    catch (error) { notify(error.message); }
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && !app.hidden) poll(); });
  boot();
})();
