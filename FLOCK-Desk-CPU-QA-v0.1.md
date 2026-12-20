# FLOCK Desk CPU clean-Windows QA kit v0.1

Review-only. This kit does not install or activate the live Desk; no API tokens, binaries, model, redistributable files, customer data, local paths or generated logs are distributed. Reuse the separately approved, SHA-256 pinned llama.cpp archive and Qwen3 1.7B GGUF. Verify the download source, terms and fingerprint before using any other artifact.

The Microsoft Visual C++ v14 x64 runtime must be at least as recent as the MSVC build used to compile the native application. Use the [official, currently supported Microsoft x64 redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170) when preparing a supported installation; follow Microsoft’s [redistribution requirements](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170) and product licence before distributing anything. Do not copy unrelated DLLs, commit Microsoft runtime files, or ship this private app-local bundle. Dazzle's isolated test uses three Microsoft-signed, explicitly hash-pinned DLLs from the already-approved local runtime (file version 14.51.36247.0), which the test copies beside its temporary program only. This test path is not an installer or general redistribution recommendation.

Run from the extracted source on Windows with Python 3.11:

    py -3.11 -B -m unittest discover
    py -3.11 -B validate_desk_cpu.py <approved-kit-directory>

For the Dazzle acceptance run, use a fresh Windows Sandbox, networking and vGPU disabled, a read-only input folder and only a dedicated writable evidence folder. Provide the approved runtime archive and model separately. Copy source into guest scratch. Verify the guest:

    python.exe -B validate_desk_cpu.py <approved-kit-directory> --verify-sandbox --test-missing-runtime --app-local-vc <private-verified-vc-directory>

This checks the clean guest has no default IP route, verifies an unprovisioned runtime fails with 0xC0000135 before Desk opens, then verifies the supplied prerequisites, tests an authenticated CPU reply (expected 4), blocks wrong device, missing model, sensitive input and cloud preview, and terminates its own runtime to prove GET /api/model-routes marks it unavailable and POST /api/tasks returns 503 without adding a job. This option intentionally fails the negative control if the new guest already has the dependencies. No changes to host settings or live data.
