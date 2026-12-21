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

  const playgroundCpuButton = document.querySelector("#playground-cpu-run");
  let playgroundCpuJob = null;
  let playgroundExpected = "";
  let playgroundCpuPending = false;
  let playgroundCpuEnabled = false;
  const playgroundCpuActive = new Set(["queued", "running", "verifying", "waiting_for_model", "waiting_for_approval", "paused"]);

  function playgroundCpuState(status, answer = "") {
    text(document.querySelector("#playground-cpu-state"), status);
    document.querySelector("#playground-cpu-result").textContent = answer;
    text(document.querySelector("#playground-cpu-verdict"), "");
  }
  function renderPlaygroundCpu(rows) {
    if (playgroundCpuJob === null) return;
    const job = rows.find(item => item.id === playgroundCpuJob);
    if (!job || job.adapter_key !== "desk_cpu_validation") {
      playgroundCpuState("The CPU job is not visible. Check Jobs before retrying.");
      return;
    }
    const busy = playgroundCpuActive.has(job.state);
    playgroundCpuButton.disabled = busy || playgroundCpuPending || !playgroundCpuEnabled;
    const answer = job.state === "done" ? job.result || "" : "";
    playgroundCpuState("Local CPU job #" + job.id + ": " + job.state, answer);
    if (job.state === "done") {
      const match = answer.trim().toUpperCase() === playgroundExpected;
      text(document.querySelector("#playground-cpu-verdict"), match
        ? "Evidence check: matches expected " + playgroundExpected + "."
        : "Evidence check: does not match expected " + playgroundExpected + ". Review the answer; no action was taken.");
    }
  }

  async function runPlaygroundCpu() {
    if (!playgroundCpuEnabled || playgroundCpuPending || playgroundCpuButton.disabled) return;
    const session = csrf;
    const archivist = document.querySelector("#playground-fixture").value === "notes";
    const model = "qwen3-1.7b-cpu";
    playgroundExpected = archivist ? "B" : "HOLD";
    playgroundCpuPending = true;
    playgroundCpuButton.disabled = true;
    playgroundCpuJob = null;
    playgroundCpuState("Checking pinned local CPU model…");
    let accepted = false;
    try {
      const routes = await request("/api/model-routes");
      if (csrf !== session) return;
      if (!routes.available || routes.default?.host_id !== "this_cpu" ||
          routes.default.locality !== "loopback_cpu" || !routes.models.some(item => item.name === model)) {
        throw new Error("Pinned CPU model not ready. No fallback.");
      }
      const task = archivist ? "Which evidence item is missing? Reply with one letter, A or B." :
        "Should the build be RELEASED or held? Reply with exactly one word: RELEASE or HOLD.";
      const result = await request("/api/tasks", {method:"POST", body:JSON.stringify({
        provider:"local", host_id:"this_cpu", model, project:"Playground CPU · " + (archivist ? "Archivist" : "Reviewer"),
        sensitivity:"ordinary",
        goal:"Synthetic release review. Evidence A: package opens. Evidence B: clean-install result missing. Never release without a clean-install result. " + task + " /no_think"
      })});
      if (csrf !== session) return;
      if (result.adapter_key !== "desk_cpu_validation" || !Number.isInteger(result.job)) {
        throw new Error("CPU receipt could not be verified. Check Jobs before trying again.");
      }
      accepted = true;
      playgroundCpuJob = result.job;
      playgroundCpuState("Local CPU job #" + result.job + ": queued");
    } catch (error) {
      if (csrf === session) playgroundCpuState(error.message || "CPU job not confirmed. Check Jobs before retrying.");
    } finally {
      if (csrf === session) {
        playgroundCpuPending = false;
        playgroundCpuButton.disabled = accepted || !playgroundCpuEnabled;
      }
    }
  }

  function resetPlayground() {
    const fixture = document.querySelector("#playground-fixture").value;
    const notes = fixture === "notes";
    text(document.querySelector("#playground-input"), "Evidence A: package opens. Evidence B: clean-install result missing.");
    text(document.querySelector("#playground-output"), "");
    return notes;
  }
  function showLogin() {
    resetPlayground();
    playgroundCpuJob = null;
    playgroundCpuPending = false;
    playgroundCpuEnabled = false;
    playgroundCpuButton.hidden = true;
    playgroundCpuButton.disabled = true;
    playgroundCpuState("");
    clearInterval(pollTimer);
    csrf = "";
personaLoaded = false;
clearPersonaPreview();
    app.hidden = true;
    login.hidden = false;
  }

  async function boot() {
    try {
      const session = await request("/api/session");
      if (!session.authenticated) return showLogin();
      csrf = session.csrf;
      playgroundCpuEnabled = session.cpu_validation === true;
      playgroundCpuButton.hidden = !playgroundCpuEnabled;
      playgroundCpuButton.disabled = !playgroundCpuEnabled;
      if (playgroundCpuEnabled) text(document.querySelector("#playground-cpu-hint"), "Local CPU · one fixed sample per click. Results are for review only.");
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
    renderPlaygroundCpu(rows);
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
    text(document.querySelector("#task-route"), `${job.model} · ${job.provider || job.route}`);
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
      if (activeView === "personas") { await refreshPersonaSeats(); await refreshSavedPersonas(); }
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

  let personaReceipt = null;
  let personaLoaded = false;
  function clearPersonaPreview(message = "Preview cleared from this page. Nothing is active or sent.") {
    personaReceipt = null;
    const prompt = document.querySelector("#persona-prompt");
    if (!prompt) return;
    prompt.value = "";
    for (const id of ["persona-save", "persona-export-txt", "persona-export-model"]) document.querySelector(`#${id}`).disabled = true;
    const status = document.querySelector("#persona-status"); if (status) text(status, message);
    const receipt = document.querySelector("#persona-receipt"); if (receipt) text(receipt, "External requests: 0 · No job attached · Session-only unless you explicitly save.");
  }
  async function refreshPersonaSeats() {
    const data = await request("/api/personas/seats"); const target = document.querySelector("#persona-seats"); target.replaceChildren();
    for (const seat of data.seats) target.append(makeRow(seat.name, `${seat.role} · ${seat.state}`, null));
  }
  async function refreshSavedPersonas() {
    const data = await request("/api/personas/saved"); const target = document.querySelector("#persona-saved"); target.replaceChildren();
    if (!data.profiles.length) { target.append(makeRow("No saved profiles", "Profiles remain in RAM for this session unless you explicitly save one.")); return; }
    for (const profile of data.profiles) {
      const row = document.createElement("article"); row.className = "list-row";
      const copy = document.createElement("div"); const heading = document.createElement("h3"); const body = document.createElement("p");
      text(heading, profile.name); text(body, profile.scope); copy.append(heading, body);
      const actions = document.createElement("div"); actions.className = "actions";
      const load = document.createElement("button"); load.type = "button"; load.className = "quiet-button"; text(load, "Load preview");
      load.addEventListener("click", async () => { try { const loaded = await request("/api/personas/load", { method: "POST", body: JSON.stringify({ profile_id: profile.id }) }); renderPersonaProfile(loaded.profile); } catch (error) { notify(error.message); } });
      const remove = document.createElement("button"); remove.type = "button"; remove.className = "quiet-button"; text(remove, "Remove");
      remove.addEventListener("click", async () => { if (!window.confirm(`Remove saved profile “${profile.name}” from this local desk?`)) return; try { await request("/api/personas/remove", { method: "POST", body: JSON.stringify({ profile_id: profile.id, confirm_remove: true }) }); await refreshSavedPersonas(); } catch (error) { notify(error.message); } });
      actions.append(load, remove); row.append(copy, actions); target.append(row);
    }
  }
  function renderPersonaProfile(profile) {
    document.querySelector("#persona-import-json").value = JSON.stringify(profile, null, 2);
    document.querySelector("#persona-owner-reviewed").checked = profile.source !== "synthetic_demo";
    clearPersonaPreview("Profile held in this session only. Preview it before saving or exporting.");
    personaLoaded = true;
    notify(`Loaded ${profile.name} into session-only preview state; no model or job was started.`);
  }
  async function downloadPersona(format) {
    if (!personaReceipt) return;
    const model = format === "modelfile" ? document.querySelector("#persona-model").value.trim() : "display-only";
    try {
      const response = await fetch("/api/personas/export", { method: "POST", headers: { "Content-Type": "application/json", "X-Flock-CSRF": csrf }, credentials: "same-origin", cache: "no-store", redirect: "error",
        body: JSON.stringify({ profile_digest: personaReceipt.profile_digest, preview_digest: personaReceipt.digest, format: format === "txt" ? "txt" : "modelfile", model }) });
      if (!response.ok) { const result = await response.json().catch(() => ({})); throw new Error(result.error || `Export failed (${response.status})`); }
      const blob = await response.blob(); const url = URL.createObjectURL(blob); const link = document.createElement("a");
      link.href = url; link.download = format === "txt" ? "flock-persona-prompt.txt" : "Modelfile"; link.click(); URL.revokeObjectURL(url);
      text(document.querySelector("#persona-status"), `Explicit ${format === "txt" ? "text" : "Modelfile"} export prepared from this exact preview. It was not run or sent.`);
    } catch (error) { text(document.querySelector("#persona-status"), `Export blocked: ${error.message}`); }
  }
  document.querySelector("#persona-demo").addEventListener("click", async () => {
    try { const data = await request("/api/personas/demo", { method: "POST", body: "{}" }); renderPersonaProfile(data.profile); }
    catch (error) { notify(error.message); }
  });
  document.querySelector("#persona-import").addEventListener("click", async () => {
    try {
      const profile = JSON.parse(document.querySelector("#persona-import-json").value);
      const data = await request("/api/personas/import", { method: "POST", body: JSON.stringify({ profile, owner_reviewed: document.querySelector("#persona-owner-reviewed").checked }) });
      renderPersonaProfile(data.profile);
    } catch (error) { text(document.querySelector("#persona-status"), `Import blocked: ${error.message}`); }
  });
  document.querySelector("#persona-preview").addEventListener("click", async () => {
    if (!personaLoaded) { text(document.querySelector("#persona-status"), "Validate/import the exact pack first. Editing its JSON clears the loaded profile."); return; }
    clearPersonaPreview("Generating exact local preview; no model call.");
    try {
      const result = await request("/api/personas/preview", { method: "POST", body: JSON.stringify({ task: document.querySelector("#persona-task").value, include_private: document.querySelector("#persona-include-private").checked, model_label: document.querySelector("#persona-model-label").value }) });
      personaReceipt = { digest: result.digest, profile_digest: result.profile_digest };
      document.querySelector("#persona-prompt").value = result.prompt;
      text(document.querySelector("#persona-status"), `Exact preview ready for ${result.receipt.scope.kind} / ${result.receipt.scope.id}${result.receipt.seat ? ` · ${result.receipt.seat}` : ""}. This remains inactive.`);
      text(document.querySelector("#persona-receipt"), `Prompt ${result.receipt.prompt_bytes} bytes · model label is display-only · external requests ${result.receipt.external_requests} · no job attached · persisted ${result.receipt.persisted}`);
      for (const id of ["persona-save", "persona-export-txt", "persona-export-model"]) document.querySelector(`#${id}`).disabled = false;
    } catch (error) { text(document.querySelector("#persona-status"), `Preview blocked: ${error.message}`); }
  });
  document.querySelector("#persona-save").addEventListener("click", async () => {
    if (!personaReceipt || !window.confirm("Save this reviewed profile to the local FLOCK data folder? The profile will remain inactive.")) return;
    try {
      const result = await request("/api/personas/save", { method: "POST", body: JSON.stringify({ profile_digest: personaReceipt.profile_digest, confirm_review: true }) });
      text(document.querySelector("#persona-status"), `Saved ${result.saved.name} locally. It remains inactive and is removable.`); await refreshSavedPersonas();
    } catch (error) { text(document.querySelector("#persona-status"), `Save blocked: ${error.message}`); }
  });
  document.querySelector("#persona-export-txt").addEventListener("click", () => downloadPersona("txt"));
  document.querySelector("#persona-export-model").addEventListener("click", () => { document.querySelector("#persona-model-wrap").hidden = false; const model = document.querySelector("#persona-model"); if (model.value.trim()) downloadPersona("modelfile"); else { model.focus(); text(document.querySelector("#persona-status"), "Type the exact Modelfile base model; nothing was inferred or sent."); } });
  document.querySelector("#persona-clear").addEventListener("click", async () => {
    try { await request("/api/personas/clear", { method: "POST", body: "{}" }); } catch (_error) {}
    personaLoaded = false;
    document.querySelector("#persona-import-json").value = ""; document.querySelector("#persona-task").value = ""; document.querySelector("#persona-include-private").checked = false;
    clearPersonaPreview();
  });
  for (const selector of ["#persona-import-json", "#persona-owner-reviewed"]) document.querySelector(selector).addEventListener("input", () => {
    personaLoaded = false;
    clearPersonaPreview("Pack input changed. Validate/import and preview again before export or save.");
  });
  document.querySelector("#persona-owner-reviewed").addEventListener("change", () => {
    personaLoaded = false;
    clearPersonaPreview("Review confirmation changed. Validate/import the pack again.");
  });
  for (const selector of ["#persona-task", "#persona-include-private", "#persona-model-label"]) document.querySelector(selector).addEventListener("input", () => clearPersonaPreview("Inputs changed. Preview again before saving or exporting."));

  let openaiPreview = null;
  let openaiApproval = null;
  let localHostId = "";
  let localRouteSummary = "This computer (MSI) · Tower admission bridge · locality unverified";
  function openaiRouteBody() {
    const context = document.querySelector("#openai-context").value;
    return { model: document.querySelector("#openai-model").value, objective: document.querySelector("#route-objective").value,
      approved_context: context === "" ? [] : [context], private: document.querySelector("#route-sensitive").checked };
  }
  function clearOpenAIRoute() {
    const old = openaiApproval; openaiApproval = null; openaiPreview = null;
    if (old) request("/api/openai/cancel", { method: "POST", body: JSON.stringify({ approval_id: old }) }).catch(() => {});
    document.querySelector("#openai-payload").value = "";
    document.querySelector("#approve-openai").disabled = true;
    document.querySelector("#send-openai").disabled = true;
    document.querySelector("#cancel-openai").disabled = true;
    text(document.querySelector("#openai-route-status"), "Request changed or cleared. Preview again to bind new consent; nothing has been sent.");
  }
  document.querySelector("#route-provider").addEventListener("change", event => {
    const local = event.target.value === "local";
    document.querySelector("#local-route-controls").hidden = !local;
    document.querySelector("#start-local-task").hidden = !local;
    document.querySelector("#openai-route-controls").hidden = local;
    text(document.querySelector("#route-destination"), local
      ? localRouteSummary
      : "OpenAI API · api.openai.com/v1/responses · metered API billing; ChatGPT plan usage is separate");
    clearOpenAIRoute();
  });
  document.querySelector("#refresh-models").addEventListener("click", async () => {
    const status = document.querySelector("#local-route-status");
    try {
      localHostId = "";
      const data = await request("/api/model-routes");
      const select = document.querySelector("#local-model"); select.replaceChildren();
      if (!data.available || !data.models.length) {
        select.add(new Option("No local models reported", ""));
        text(status, data.reason || "The local model route reported no installed models; no model was pulled."); return;
      }
      select.add(new Option("Choose exact installed model", ""));
      for (const model of data.models) select.add(new Option(model.name, model.name));
      localHostId = data.default.host_id;
      const localityLabel = data.default.locality === "loopback_cpu" ? "CPU test build; clean offline guest not yet verified" : data.default.locality === "simulated_fixture" ? "SIMULATED fixture; no live model or GPU" : "locality unverified";
      localRouteSummary = `${data.default.host} · ${data.default.provider} · ${localityLabel}`;
      text(document.querySelector("#route-destination"), localRouteSummary);
      text(status, `${data.default.host} · ${data.default.provider} · ${data.models.length} installed model(s); ${localityLabel}.`);
    } catch (error) { text(status, `Local model list unavailable: ${error.message}`); }
  });
  document.querySelector("#start-local-task").addEventListener("click", async () => {
    const model = document.querySelector("#local-model").value;
    const goal = document.querySelector("#route-objective").value;
    const project = document.querySelector("#route-project").value;
    try {
      const sensitivity = document.querySelector("#route-sensitive").checked ? "sensitive" : "ordinary";
      if (!localHostId) throw new Error("Refresh the local model list before starting");
      const result = await request("/api/tasks", { method: "POST", body: JSON.stringify({ provider: "local", host_id: localHostId, model, project, goal, sensitivity }) });
      notify(`Job ${result.job} started on ${result.host} · ${result.provider} · ${result.model}.`);
      await refreshJobs();
    } catch (error) { notify(`Local job was not started: ${error.message}`); }
  });
  document.querySelector("#preview-openai").addEventListener("click", async () => {
    clearOpenAIRoute();
    try {
      const body = openaiRouteBody();
      const result = await request("/api/openai/preview", { method: "POST", body: JSON.stringify(body) });
      openaiPreview = { ...body, digest: result.digest };
      document.querySelector("#openai-payload").value = JSON.stringify(result.payload, null, 2);
      text(document.querySelector("#openai-route-status"), `Preview for ${result.provider} at ${result.host} · model ${result.model} · payload ${result.payload_bytes} bytes · external requests 0 · estimated cost unknown. Nothing was sent.`);
      document.querySelector("#approve-openai").disabled = false;
    } catch (error) { text(document.querySelector("#openai-route-status"), `Preview blocked: ${error.message}`); }
  });
  document.querySelector("#approve-openai").addEventListener("click", async () => {
    if (!openaiPreview) return;
    try {
      const result = await request("/api/openai/approve", { method: "POST", body: JSON.stringify({ ...openaiPreview, digest: openaiPreview.digest }) });
      openaiApproval = result.approval_id;
      text(document.querySelector("#openai-route-status"), `Approval bound to ${result.provider} · ${result.host} · ${result.model} and this exact payload until ${new Date(result.expires_at * 1000).toLocaleTimeString()}. External requests 0 · estimated cost unknown. Sending remains locked.`);
      document.querySelector("#approve-openai").disabled = true;
      document.querySelector("#send-openai").disabled = true;
      document.querySelector("#cancel-openai").disabled = false;
    } catch (error) { text(document.querySelector("#openai-route-status"), `Approval refused: ${error.message}`); }
  });
  document.querySelector("#send-openai").addEventListener("click", async () => {
    if (!openaiApproval || !openaiPreview) return;
    try {
      await request("/api/openai/send", { method: "POST", body: JSON.stringify({ ...openaiPreview, approval_id: openaiApproval }) });
    } catch (error) { text(document.querySelector("#openai-route-status"), `OpenAI API send blocked: ${error.message}. No request was sent.`); }
  });
  document.querySelector("#cancel-openai").addEventListener("click", () => {
    clearOpenAIRoute(); text(document.querySelector("#openai-route-status"), "Approval cancelled. No API request was sent.");
  });
  for (const selector of ["#openai-model", "#route-objective", "#openai-context", "#route-sensitive"]) {
    document.querySelector(selector).addEventListener("input", clearOpenAIRoute);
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
  document.querySelector("#playground-fixture").addEventListener("change", resetPlayground);
  playgroundCpuButton.addEventListener("click", runPlaygroundCpu);
  document.querySelector("#playground-run").addEventListener("click", () => {
    const notes = resetPlayground();
    text(document.querySelector("#playground-output"), notes ? "Archivist (simulated): record A as observed and B as missing. Do not label the build verified." : "Reviewer (simulated): hold release. Reconsider after a recorded clean-install result.");
  });
  resetPlayground();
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
