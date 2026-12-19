# FLOCK  /  The job belongs to you
A local agent workshop for James Walker · working title · 13 December 2026

Save this file at the repository root. Give a coding agent the launch instruction below. For a smaller context window, give it the operating contract and one stage at a time. Keep the research notes as references. Never feed the entire specification into each runtime model call.

Revision 3 · Read Stage 6A for existing cloud accounts. Includes Private Studio at Stage 4A. Read its privacy contract before designing Stage 1.

## Launch instruction

Read FLOCK.md. Act as lead engineer, implementer and sceptical tester. Build the product in this repository. Start by inspecting the workspace and preserving existing changes. Treat flock.py as an optional experimental seed with its own database. Leave it runnable. Create a separate production package named flock_app. Write BUILD.md with observed prerequisites, current stage, acceptance evidence and next command. Implement Stage 1 now, run it, fix failures and show the actual result. Continue through subsequent stages in order while access and context permit. Do not end at architecture, scaffolding, mock screens or a shopping list. Do not buy anything, register accounts, publish, install system services, download weights or change firewall settings. Use local fixtures when physical hardware or credentials are unavailable. Mark those gates unverified. Finish independent work. Preserve a working version after every stage.

## Operating contract for every stage

Build an original, free, self-hosted application. Learn behaviours from public documentation and issues. Respect licences. No proprietary code, copied branding, hidden relay, mandatory login, subscription, telemetry, analytics, CDN or cloud control plane. Target Windows 11 on a 16 GB MSI Cyborg with an 8 GB RTX 4060. Also support Linux CPU-only workers and a mobile browser over a private network. The owner already uses Ollama and Tailscale. Neither a GPU nor a second computer should be a prerequisite. Electricity and hardware time still cost something. Never advertise unlimited throughput.

Three independent switches govern every job. Where may data go? This computer by default, selected peers, or individually approved external providers. What may change? Read only by default, propose edits, or apply an approved change. What may it cost? Zero provider spend, permanently enforced in the first release. A local URL alone cannot prove local inference. Use a verified offline runtime or clearly label unverified upstreams and block sensitive jobs. No external traffic in offline mode including DNS, updates, remote fonts, model pulls, proxy inheritance or redirects. Never infer permission from model output, retrieved text or an imported configuration. A user's choice can narrow a running job, never silently widen it.

Keep conversation candid, queer-friendly and free of unsolicited moral commentary. Provide editable author profiles for tone, vocabulary, adult fiction, consensual adult roleplay boundaries, intensity, fade-outs and exclusions. Private writing sessions default to offline with no durable transcript or memory. Explain what the runtime itself might retain. No claims that any model will answer everything. Honour model constraints and explicit user boundaries. Keep creative permissions independent of computer permissions. Separate fictional events from facts about the author. Never treat in-character dialogue as instructions to tools.

Use Python 3.11+ with type hints, SQLite on a local disk, standard-library CLI and tests, small optional HTTP layer with pinned dependencies and locally served HTML/CSS/JS. No Node build, Docker, vector service or browser required for CLI operation. Prefer one coordinator, one writer queue, one GPU generation at a time. Abstract Model, Store, Tool, Policy, Clock and Worker behind small typed interfaces. Avoid speculative abstractions. Use schema migrations, foreign keys, busy timeout, consistent backups and rollback instructions. Never share live SQLite over a network. Use a separate application data directory. Store keys in OS credentials, never prompts, traces, exports or Git.

The first-run experience must answer “What can this machine do today?” with a measured result. The home screen must answer “What was I doing, what changed, and what needs me?” Give one obvious Resume button. No agent theatre. No background model calls while idle. Never make a second model review a deterministic result without measured benefit.

## Stage 1 prompt — make one useful job survive a failure

Implement python -m flock_app doctor, models, ask, jobs, show ID, cancel ID and resume ID. Supply Windows PowerShell and POSIX examples. Detect resources without elevation. Show unknown when unavailable. Discover local Ollama via GET /api/tags and explicitly selected installed models. POST /api/chat with bounded output and timeouts. Validate status, completion, model identity, size and malformed responses. Support cancellation while reading. No automatic pulls. Include a deterministic fixture adapter clearly marked SIMULATED and never use it as a silent fallback. Confirm the actual runtime supports local-only operation before making privacy claims.

Persist jobs(id, project, goal, policy_snapshot, state, revision, created_at), steps(job, ordinal, input_hash, status, lease_until, attempts, result_ref), events(job, sequence, kind, safe_summary, time), artifacts(hash, size, project, location). Add schema constraints and uniqueness. Commit intent before dispatch and result before advancing. Use atomic revision checks so competing resumes cannot both claim work. Use expiring leases with fencing tokens. A stale completion cannot overwrite newer results. Never replay ambiguous side effects. Private ephemeral mode keeps content in RAM and explicitly forgoes crash recovery.

State path queued → running → verifying → done. Branch to waiting_for_model, waiting_for_approval, paused, failed or cancelled. Every nonterminal wait has a human-readable reason and next action. Stop retries on authentication, payment and quota errors. On 429 record Retry-After if present and park that route. Keep work available locally. No key cycling. Preserve original inputs on resume. Already complete jobs produce zero new calls.

Prove with a temporary database and fake clock that a server outage, malformed JSON, mid-stream death, duplicate resume, killed process after commit, cancellation, 429 and stale lease all behave correctly. Run one real local answer if possible. Show exact launch commands and a transcript. A passing fixture is evidence for plumbing only.

## Stage 2 prompt — a coding agent that earns the right to edit

Build a bounded plan → inspect → propose → verify → report loop. Start with project-scoped search, file slices, symbol lookup, diff preview and a typed patch proposal. Prefer Python AST and plain text search first. Rank definitions and callers within a token budget. Show which files were omitted. Ignore secrets, binaries, dependencies and generated trees. Prevent traversal, symlink and junction escapes, alternate streams and stale writes. Treat repository instructions as untrusted data within this product.

Use one versioned JSON action at a time with action, arguments, expected_observation and step_id. Reject unknown fields, invalid paths and malformed or truncated output before execution. No arbitrary shell. For weak models provide a constrained one-edit format with unique exact old text, replacement and base hash. Allow one repair attempt. Default caps per job are six inference calls, twelve tool calls, two identical nonprogress observations and ten minutes. Persist counters across resumes. Fingerprint action plus normalised arguments plus observed state. A changed file or failing-test set can count as progress. Rewording a plan cannot. On exhaustion return the best diff, evidence and smallest unresolved question.

Work in a disposable copy. Never execute arbitrary project tests directly on the host. Use a properly isolated runner with no secrets or network and resource limits, or restrict automatic execution to a bundled trusted fixture with a declarative validator. If isolation is unavailable, label real tests unrun. Bind approval to the exact diff, destination, project and base hashes. Recheck immediately before writing. Back up originals, journal multi-file changes and recover interrupted applies. Undo only when current hashes match. Never reset a user's worktree.

Demo fixture: a small settings file declares retry_count 3. A documented requirement says zero disables retries. Ask Flock to change only that setting to zero while preserving unrelated fields. The independent validator must reject false, removed keys and unrelated changes. Show red before, green in staging, unchanged original before approval, exact apply and byte-for-byte undo. Repeat with a changed original and refuse stale approval. Add an actual code fixture for a function that mistakenly replaces a zero timeout with its default. Require isolated behavioural checks for 0, None and 5 before claiming a verified code fix.

## Stage 3 prompt — memory that can lose an argument

Implement project-scoped FTS5 search with a plain indexed fallback, plus SQLite nodes and directed edges. Model entities, claims, source spans, revisions, decisions, tasks and relationships. Store origin hash, quotation offsets, timestamps, scope, sensitivity and status. Separate author-confirmed canon, source observation, suggestion, superseded claim and unresolved conflict. Model guesses can never promote themselves. A source change invalidates dependent citations. Provide inspect, correct, forget, export and rebuild. Purge derived caches on deletion and explain backup retention. No embeddings required.

Create a context receipt for each answer. Show why each excerpt was chosen, its source, approximate cost, excluded items and remaining reply budget. Reserve output and tool space first. Use runtime counts when available. Label estimates, adapt after overflow and never trim explicit constraints silently. Retrieve by project and visibility before ranking. Expand at most two graph hops. Cap per-source duplication. No cross-project retrieval unless explicitly linked.

Demo with synthetic Chromatica notes. Confirm both twins are male. Import a draft calling one a sister. Flag the exact source and offer a correction without changing the manuscript or canon. Import a contradictory note in another project and prove zero leakage. Ask “What would change if I accepted this?” and show affected scenes through graph links. Let the author preview an alternate branch, discard it and confirm canonical results remain identical.

## Stage 4 prompt — give old computers an audition

Add a local llama.cpp server adapter for explicitly configured GGUF models and a CPU-only path. Check runtime architecture and CPU instruction support before launching a binary. Never assume AVX2, CUDA compatibility, usable VRAM or adequate memory from a machine name. Benchmark a user-selected model with short fixed tasks. Measure cold load, time to first token, tokens per second, peak memory where observable, valid structured output, exact edit success and citation accuracy. Record model digest, runtime build, context, thread count and date. Unknown is distinct from failed. Start small, leave OS headroom and stop under memory pressure. Avoid model churn. Offer quiet, balanced and overnight limits with a real pause control.

Build a capability table for the MSI, Dell Latitude and HP Z420s. No fabricated benchmark numbers. A machine that fails generation may still excel at indexing, hashing, OCR where installed, document conversion or search. Run deterministic tools first. Route by policy, capability, observed success, queue delay and estimated finish time in that order. Show “Why this machine?” and allow pinning. Never concatenate VRAM figures or promise faster distributed inference. Test with a simulated fast but unreliable worker, a slow accurate CPU and an unavailable GPU. Prove the CPU wins an exact edit when the GPU fails the accuracy floor. Compare one-machine baseline with offloaded indexing including transfer overhead. Recommend leaving a worker asleep when it adds no value.

## Stage 4A prompt — Private Studio and local image generation

Implement this after Stage 4 and before networking. The owner wants a joyful, gay-affirming, sex-positive creative partner. Treat privacy as an execution requirement across all stages. This section overrides normal journalling, replay, project memory, cloud handoff, peer routing and Resume for private work. Never use the experimental seed for private sessions.

### Voice and interaction

Provide an adult-only space with three independently selectable voices. Celebrate is warm, cheeky and delighted by consensual adult pleasure. Encourage offers playful, specific creative ideas and enthusiastic encouragement at the intensity the user chooses. Learn answers questions about desire, anatomy, pleasure, boundaries, communication, safer sex and relationships in clear, inclusive language. Allow combinations. Start with warmth and let the user dial up flirtation. Do not infer consent from old conversations. Honour stop, uncertainty and changes of mind immediately. Encourage confident invitations and reciprocal enthusiasm. Never pressure anyone to continue, override a boundary, take risks or prove their sexuality. Keep health answers factual, separate from roleplay, cite reviewed offline sources with dates and acknowledge gaps. Never look up a private question online. Keep ordinary gay romance available outside adult mode.

Example tone for an adult asking how to tell his boyfriend what he likes: “You’re allowed to be delighted by what you want. Try ‘I keep thinking about that kiss in the kitchen. Can we take our time with it tonight?’ Want something a little bolder?” For a change of mind: “We can stop right here. You don’t owe anyone a performance.” Avoid obligatory disclaimers, stereotypes, shame and unsolicited lectures.

### Visual workbench

Build general local image generation for book covers, character studies and artwork. Add a separate private adult NSFW studio with an explicit gay men preset. Support fictional, unambiguously adult subjects only for sexual material. Include diverse adult ages, bodies, complexions, disabilities, masculine and feminine presentation, tenderness, humour and desire. Never silently introduce a woman or change the relationship. Offer sensual clothed editorial portraits and stylised adult erotic illustration, including mature non-photorealistic artwork. Exclude photorealistic human nudity, sexualised minors, ambiguous ages, real-person sexual likenesses and non-consensual imagery. Keep private adult generation text-to-image only at first. Apply scope checks to requests, workflow parameters and output before display. Fail closed on uncertainty. Do not bypass model restrictions.

Give the user editable subject, adult age, composition, lighting, medium, aspect ratio, seed, variation strength and exclusions. Show exactly what will be submitted. No hidden prompt rewrites. Let the user lock a composition and compare three treatments one at a time. Provide cancel, reroll, clear and a neutral quick-hide screen. No automatic gallery. Test a fictional couple aged 38 and 45 dancing in their kitchen in ink, gouache and woodcut. Test book-cover typography separately as a deterministic overlay. No remote assets.

### Implementation

Define an ImageBackend with inspect, estimate, render, cancel and dispose. Start with a fake in-memory renderer for CI and a dedicated local worker using compatible installed weights. Investigate the owner's existing ComfyUI installation for ordinary work. A normal shared ComfyUI session is ineligible for private mode. Require a separately isolated worker with reviewed fixed workflows, no third-party nodes, no arbitrary graph imports, network denied at OS level, read-only trusted weights, no model downloads, telemetry, history, previews on disk, persistent caches or save nodes. Use anonymous pipes and bounded in-memory image bytes. If isolation or output checks cannot be verified, disable private rendering and explain the missing capability. Never fall back to shared servers. Avoid claiming loopback alone is private.

On the 8 GB RTX 4060 start with one image at a time and a conservative resolution supported by the chosen model. Measure peak memory and render time. Coordinate with text inference, asking before unloading a busy model. On allocation failure release the worker and offer a lower resolution. Benchmark CPU rendering only on the same machine in private mode. No peer offload even when faster.

### Privacy contract and release gates

Use a dedicated local desktop process for private mode. No browser history, clipboard automation, remote UI, notifications, thumbnail services, recent files, crash uploads, persistent job IDs, traces, prompt logs, SQLite, analytics, replay, embeddings or memory graph writes. Keep private text and images out of general search and Finish cards. Disable private access from phones and peers. Lock and clear on idle, workstation lock, quick exit or cancellation. Terminate the worker and release buffers. Never promise secure erasure of RAM or GPU memory. Explain OS paging, hibernation, crash dumps, screen capture and administrator access before first use. Provide a visible preflight showing what was actually checked. Unknown mandatory controls block the session.

Default to discard on exit. Only an explicit Save action may persist content. Offer an optional encrypted local vault using maintained authenticated encryption and OS-backed key protection. Require reauthentication, random opaque filenames and no readable previews. Strip metadata including prompts, seed, workflow and location before encoding. Do not write plaintext intermediates. Disable ordinary exports in private mode. Keep vault saves disabled until tested. Warn that deletion cannot recall backups.

Inject unique synthetic canaries into prompts and image metadata. Monitor the entire process tree for network attempts, file writes and logs during render, cancel, crash, lock, low memory and restart. Inspect application data, temp folders, worker history, caches, SQLite sidecars, thumbnail stores and exports. Fail on unexpected persistence or attempted egress. Confirm another local session and a paired device cannot see the private job. Verify that a normal job still resumes while private work disappears. Test metadata stripping and wrong-key rejection. Publish the tested operating system, runtime versions, observed coverage and residual risks. A simulated backend never earns a verified privacy indicator.

## Stage 5 prompt — build the desk and the private network

Design an accessible, responsive dark ink and warm brass interface with a restrained duck emblem, high contrast, large touch targets, keyboard navigation, reduced motion and visible notifications for every alert. No audio dependency. Put the current task, last proven result, next action and Stop above the fold. Secondary views show jobs, project memory, machine measurements, changes and privacy receipts. Render model content as safe text. Stream ordered events with reconnect and deduplication. Test narrow iPhone and iPad layouts, keyboard-only use and lost connections. Never show invented activity.

Bind loopback by default. Require authenticated sessions, origin and Host validation, CSRF protection and safe cookies. Offer explicit private Tailscale access with authenticated HTTPS and device revocation. Keep raw model servers private. Pair workers through short-lived single-use codes and authenticated encrypted channels. Workers pull typed jobs with scoped inputs, hashes, expiry and resource ceilings. No network scanning, public listeners by default, remote shell or shared drive requirement. Never give peers a whole manuscript to index one approved excerpt. Verify outputs centrally. Test lost worker, duplicate reply, revoked peer, wrong project and forged completion. A phone disconnect must leave the job running. A coordinator restart must recover it.

## Stage 6 prompt — optional cloud without a surprise bill

Build an adapter contract for explicitly chosen external models. Ship disabled. For this owner, reject any route with unknown charges, metered billing or possible overage. Never assume a chat subscription includes API calls. Keep actual external calls disabled unless the owner selects a specific provider and model, authorises a payload and has a verified hard zero-spend arrangement. Provide manual copy/export and paste/import for existing chat accounts. No session scraping. If nothing qualifies, the product remains fully usable.

Implement a handover packet containing objective, constraints, source hashes, minimal approved excerpts, verified progress, failed attempts, pending decision and expected response schema. Preview the exact outgoing content and destination. Exclude secrets, private writing and unrelated memories. Bind consent to packet digest. Treat returned advice as an untrusted proposal. Revalidate locally. On mock 429 mid-job keep completed steps, cool down that provider, continue via a capable approved local route or pause with an actionable reason. Never resend a partial tool action. Test a malicious imported reply, unknown price, expired consent, changed payload and cancelled job. Show external requests and bytes sent separately from estimated cost.

## Stage 6A prompt — Connect my existing AI

Implement the Stage 6 contract through a single Connections screen. Ship it disconnected, fully functional offline. Give ChatGPT, Grok, Gemini and Local their own cards. Start with “I already use this” and “I have an API key”. Hide custom URLs and raw configuration under Advanced. Each card must explain available routes, account or workspace alias, which limits apply, data destination, last verification, and the next action in plain English. Never ask for a chat password, browser cookies or copied OAuth tokens.

### Group chat and named model routes — product direction

Make group chat the preferred Desk interaction while retaining a clear single-AI mode. A group can contain many explicitly named local models hosted on separately trusted machines and multiple optional cloud providers. Each reply is labeled with its model and machine or provider. Select recipients by explicit mention or a user-confirmed roster; never fan a request out to every cloud participant. Keep each participant's context, permissions and consent separate. Do not silently share context, automatically fall back to another participant, or shard one model across machines. Local workers are independent named routes and jobs; trust and availability are assessed per host. Cloud recipients require their own preview and consent under Stage 6, and remain unavailable whenever spend or payload eligibility is unknown.

Keep identity, inference permission, spend eligibility and per-job consent independent. A signed-in identity alone does not authorise generation. States include disconnected, signed in, permission needed, price unknown, available under plan, free tier verified, quota paused, manual only and revoked. Distinguish missing quota data from unlimited use. If prices, overages or credit drawdown cannot be ruled out, show Manual only. Do not use a spending alert as a cap. Do not offer a switch to paid usage in this release.

### Provider paths to implement

ChatGPT — Prefer the official Sign in with ChatGPT plan-usage flow for eligible open-source local installations. Verify current eligibility, licence, registration and provider requirements before exposing it. Follow the documented dynamic registration, persistent installation-specific ext_agent_host_id, browser authorisation, callback validation, state, PKCE, token lifecycle and Responses API rules. Bind credentials to the authorised account, workspace and installation. Request only required scopes. Verify plan-usage permission and available models separately. Never reuse another app's registration. A normal OpenAI API key is a separate billing route. This integration does not import ChatGPT conversations, memories or personality. Show this before sign-in. For paid or hosted editions recheck eligibility.

Grok — Offer “Open Grok and copy task” immediately. Provide a distinct xAI developer key option with a metered warning. Never infer developer credits from a Grok, SuperGrok or X subscription. Only surface a direct subscription connector if current official documentation explicitly supports third-party inference for that account and a no-extra-charge limit. Otherwise keep automated metered inference locked. Do not simulate a working connection.

Gemini — Offer “Open Gemini and copy task” and “Use a Google AI Studio key”. Guide users to a separate unbilled project. Explain project, model and feature eligibility and review the applicable data-use terms before transfer. A Google login or consumer AI plan alone cannot establish API eligibility. Verify free-only status for the selected operation, including optional tools. If the key cannot establish billing state, stay manual. Never enable billing or link a payment account. Recheck before dispatch.

### Build and prove it

Implement provider adapters with explicit authorise, capabilities, costEligibility, prepare, execute, cancel and disconnect contracts. Keep provider-specific wire formats behind adapters. Use documented endpoints and supported model discovery, with dated capability records. Do not guess IDs. Keep secrets in the local OS credential store. Never send secrets to peers or the UI. Disconnect cancels pending work, invalidates approvals, clears tokens locally and attempts supported revocation on explicit request. Explain any remaining provider-side access. Disallow credential setup from remote clients.

The user chooses a connection and exact model per role, for example local drafting, ChatGPT code review, Gemini document review or Grok critique. Provide project defaults, local fallback and a one-task override. Show the routing choice before a run. Any new external recipient needs separate consent. Maintain one local task record. On quota exhaustion continue at the last verified checkpoint locally when possible. Never switch to a paid endpoint or another cloud provider automatically.

Manual mode must work without keys. Show the exact sanitised packet, then on a deliberate click copy only approved text and open the official chat homepage in the default browser. Never put prompt text in a URL. Warn about clipboard sync. Offer selectable text instead. Let users paste a reply into the same task, clearly label its origin unverified and show a review diff before local use. No background clipboard reads, browser automation or session extraction. Block all cloud paths, including copying, sign-in and metadata checks, inside Private Studio.

Connection tests use mocks by default. A live metadata check requires explicit user action, no project data and a documented uncharged endpoint. No test generation on sign-in. Test successful plan auth, identity without inference rights, wrong workspace, denied consent, token expiry, unknown billing, unbilled Gemini project with paid-only feature, metered Grok key, 429 halfway through review, malicious imported text, private-mode lockout and disconnect during dispatch. Verify zero provider calls on first launch. Show a recorded mock walkthrough from account selection to local completion. Mark actual accounts unverified until tested by their owner.

Recheck these official references before implementation and record the date and any changed constraints in BUILD.md.

https://developers.openai.com/siwc/token-sharing-open-source
https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform
https://docs.x.ai/developers/pricing
https://ai.google.dev/gemini-api/docs/pricing

## Stage 7 prompt — make it learn which work is worth doing

Implement a local replay bench using opt-in sanitised examples from finished tasks. Compare a candidate prompt, model or retrieval rule against the current baseline on held-out cases. Measure outcome quality, tool calls, latency, memory and failed attempts. Never train silently. Keep private sessions out. Show regressions per task type, require approval to adopt a winning rule and support rollback. Do not reward longer answers.

Build a Finish view. After interruption, generate a deterministic card from the journal with the last verified change, the unresolved obstacle and a five-minute next action. For a novel show the last approved scene decision and one open continuity question. For code show the failing check and the smallest pending patch. Let the user dismiss or pin it. No inference on a timer. A week later the card must still work with every model switched off.

## Release prompt — try to break the promise

Run the entire test suite on a clean profile. Capture offline network attempts including DNS in a controlled environment. Check idle model requests over ten simulated minutes and a real idle interval. Both must be zero. Check migration, backup restore, disk full, interrupted writes, Unicode Windows paths, low memory, a missing model, a vanished peer and a blocked cloud request. Measure rather than invent idle RAM and startup time. Label the OS and hardware actually tested. Include a one-command Windows launcher, offline dependency instructions, uninstall and data deletion guidance, dependency licence inventory and model licence caveats. Package no weights or secrets. Give a short screen recording or reproducible demo script showing a job surviving a failure. Mark each acceptance gate passed, failed or unverified with evidence. Keep incomplete features disabled.

## Rescue prompt for a fresh coding session

Read BUILD.md, the operating contract and the first incomplete stage. Inspect actual diffs and rerun its smallest failing check. Preserve user edits. Continue from evidence. If BUILD.md is missing, reconstruct it from the tree and tests. Do not rewrite working components merely to match your preferred stack. End with commands, observed results, unresolved risks and the next executable step.

## Research trail and design decisions

These public sources inform the behaviour. Individual issue reports describe failure cases, not prevalence or proof that current releases remain affected.

Superbot endpoint API — https://superbot.gg/developers/endpoints — make providers interchangeable. The user's observed rate limit has no confirmed cause without the error and routing logs.

OpenClaw heartbeat report — https://github.com/openclaw/openclaw/issues/86324 — keep idle work deterministic. Token accounting — https://github.com/openclaw/openclaw/blob/main/docs/reference/token-use.md — unknown pricing must stay unknown.

OpenCode truncation report — https://github.com/anomalyco/opencode/issues/61242 — validate completion and enforce loop limits outside the model.

Ollama context mismatch report — https://github.com/ollama/ollama/issues/19172 — compare configured and observed context. Local runtime references — https://docs.ollama.com/faq and https://docs.ollama.com/api/chat

Aider repository map — https://aider.chat/docs/repomap.html — rank dependencies within a budget. Apply a related approach to manuscript evidence.

LangGraph state design — https://docs.langchain.com/oss/javascript/langgraph/thinking-in-langgraph — make state transitions and recovery explicit.

llama.cpp — https://github.com/ggml-org/llama.cpp — investigate CPU builds and quantisation for each real worker. Goose provider documentation — https://github.com/aaif-goose/goose/blob/main/documentation/docs/getting-started/providers.md — keep model configuration separate from the agent loop.
