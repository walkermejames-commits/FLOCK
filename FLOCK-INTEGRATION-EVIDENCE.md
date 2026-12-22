# FLOCK integration review — 2026-12-22

Base: public main 061c45d; integration spine 657f1d0, 94deaae, 4dbe0c0, 56ae167, 4840e56, 6c56558 and ab80ffb. The diverged phone commit 0020ddb was applied as 4124fec without a textual conflict; its original parent is already part of the spine. Eight remote refs including main and four relevant existing Dazzle worktrees were inspected. No unresolved source merge conflict was found; other machines' uncommitted work was not imported.

| Feature | Source | Preserved implementation | Evidence / scope |
|---|---|---|---|
| Desk and local-route baseline | 657f1d0 | Authenticated Desk, model selection and job handling | Reproduced on Dazzle Windows Python 3.12 in the integration suite. Simulated fixtures are not inference. |
| Offline source kit | 94deaae, 4dbe0c0 | Source-only packaging; pinned input validation | Historical source kit; an archive or hash does not establish an isolated OS run. |
| Windows CPU route | 56ae167, 4840e56 | Approved runtime preflight, explicit launcher option and isolated Desk route | Integration suite on Dazzle; previously recorded physical CPU work is separate. No new clean Windows or real model run in this integration. |
| Playground simulation | 6c56558 | Clearly labelled fixed fixtures in browser | Reproduced Dazzle HTTP and Node renderer fixture results; no browser automation or physical device evidence. CRLF normalisation preserves strict simulation/API separation assertions. |
| Playground pinned CPU exercises | ab80ffb | Alternate explicit CPU route, disabled by default | Dazzle integration suite checks controls and routing markers; live replies and browser/device review remain separate. |
| Phone transport review | 0020ddb → 4124fec | Closed in-process review, no provider configured | Dazzle tests and CLI review reproduced: interruption cleared; real_call=false, voice_rendered=false. Not a carrier or voice integration. |

## Reproduce the integration gates

From the review checkout: run the full suite with Python 3.12 on Windows and keep every earlier assertion in place.

    py -3.12 -B -m unittest -q
    node --check flock_app/web_assets/app.js
    node test_playground_renderer.cjs
    py -3.12 -B -m flock_app phone review

Fresh run: 108 Python tests passed; JavaScript syntax and synthetic renderer behavior passed; the closed phone CLI ran. No real credentials, phone calls, provider, live Tower bridge, GPU or Lake jobs were used. Follow FLOCK-Desk-CPU-QA-v0.2.md for the real disposable Windows test with approved separately staged inputs.

## Release gates left open

- The pinned-runtime clean Windows guest and authenticated Desk API passed at exact predecessor 37ae0bd (see below). The full authenticated browser job flow and restart/recovery of a real job remain open. This guest run does not certify later commits.
- Verify the actual Playground UI and native device/assistive interaction. A Node DOM double is not a browser/device test.
- Keep the live Tower/global GPU-admission and any provider/carrier/voice adapters off. Prove the real admission path separately.
- Keep Lake's physical remote worker and exactly-once settlement evidence separate. FLOCK integration commits do not change Lake or verify settlement.

Historical transfer provenance: Frankl's 19 December manifest listed a source archive at 061c45d8, Windows llama.cpp b13397 CPU runtime and Qwen3 1.7B model, but no offline Python installer at that point. That older transfer proves staging only, and Dazzle physical-host inference does not prove isolated guest inference. The command py -3.12 -B -m unittest -q completed with exit 0, status OK, and 108 tests on the integration tree; 108 is the expected count before future test additions.

## Standalone rehearsal and baseline guest evidence

Frankl's 29c9605d5fc1f6cd317022e89291c4c356f56849 contributes four files under playground/. This static, offline Edge rehearsal is a separate interface from the Desk's simulated and pinned-CPU Playground routes. It is not a model, verified identity or consent mechanism, or production adjudication tool. Use only synthetic inputs in an isolated browser profile. No Frankl histories, collected artifacts, screenshots, or browser data are in this patch.

| Feature | Source | Implementation | Evidence and scope |
|---|---|---|---|
| Separate Playground rehearsal | Frankl 29c9605 | Static local page and synthetic offline browser journey | Original Frankl offline Edge run: ten drafts, invention/audition, promotion, seats, rejected bids, dissent, Stop, evidence removal and third-incident quarantine. Dazzle run is separate. No real inference. |
| Earlier exact clean Windows guest | 4840e56b651cbcf8b5ce102db91978aa8f375081 | Signed x64 Microsoft VC prerequisite inside the isolated Dazzle guest; pinned CPU Desk route | 102/102 tests; missing prerequisite refused before signed guest-only install; networking and vGPU disabled; authenticated Desk API returned actual Qwen answer 4; five negative controls passed. No browser or restart in this run. This earlier commit does not certify any successor. |

To repeat the rehearsal test, point NODE_PATH to a verified existing Playwright installation and run node playground/test.cjs with Edge installed. The test creates a fresh offline browser context.

Dazzle re-ran the standalone offline Edge Playwright journey: PASS. The existing Desk Node renderer regression passed. The complete Python 3.12 suite then passed 108/108 (exit 0). No inference or provider was called by the standalone rehearsal.

## Fresh Windows guest acceptance: integrated predecessor 37ae0bd

**PASS for clean guest and authenticated Desk API.** Exact source commit: 37ae0bdf50f1e16c80d7ed44299536217b7e36a1. Dazzle Windows Sandbox, Windows build 22621 and Python 3.11.9, ran 22 December 2026 from 02:08:28.032390 to 02:09:34.344617 UTC. Networking and vGPU were disabled; there was no default route. The missing VC prerequisite was refused before the signed Microsoft x64 Visual C++ prerequisite was installed inside the guest only (exit 0).

- 108/108 Python tests passed; authenticated Desk HTTP generated the actual answer **4** using the pinned Qwen3-1.7B CPU route.
- Five refusal controls passed, including wrong model and stopped local runtime (HTTP 503), without assuming or enabling another route.
- Built-in guest Edge rendered the genuine initial access screen. A screenshot of that blank code field was visually inspected; it is not a screenshot of a completed job. The authenticated browser job journey and full restart/recovery remain untested in this guest run.
- The standalone rehearsal added at b136f46 was independently exercised in offline Edge on the Dazzle host. It and these evidence notes were absent from the guest's tested 37ae0bd source. The first 4840e56 guest result above remains separate.

Input SHA-256:

| Input | SHA-256 |
|---|---|
| Source ZIP at 37ae0bd | 85459e7ec43c2279f2a74819ee2626140081b316a55d4f781e1182cb561ff479 |
| Pinned model | d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5 |
| Pinned runtime archive | cf5598ee5e3a2fcd4af29771c1c87f5ecb9f7f1ea46f8dfcb5a67cf2478eb507 |
| Signed VC installer | 7aca0477c32519e54d888102ecf02495c8c05f83d61858a73bf75958ddc29835 |
