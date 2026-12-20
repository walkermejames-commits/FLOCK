# Dazzle Desk CPU validation, 20 December 2026

Run in this review checkout with the pinned, separately staged kit:

    py -3.11 -B validate_desk_cpu.py C:\Z420-Setup-Kit-20261219

This starts an authenticated Desk server and a child llama.cpp runtime, both loopback-only, with a temporary data directory and one-use runtime key. It validates the pinned archive and model, uses two CPU threads and zero GPU layers, and submits one synthetic task over Desk's authenticated job API. The result must be 4. It also checks rejection of the wrong host, a missing model, a sensitive job and the cloud route. Both servers shut down after the test.

Verified on Dazzle's Windows host: result 4 from Qwen3-1.7B, 4 negative checks, 102 existing unit tests, JavaScript syntax, and diff whitespace rules. No production Desk, BIOS, guest, live data or network settings changed. This proves the loopback Desk job path on the host only. It does not prove clean Windows, network isolation, a rendered-browser interaction, or pilot readiness. Windows Sandbox is disabled and the current Windows session cannot enumerate Hyper-V guests. Do not ship or use the validation adapter with sensitive data until the separate release requirements are met.
