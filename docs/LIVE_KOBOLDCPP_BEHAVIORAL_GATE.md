# Live KoboldCPP behavioral gate

Purpose: run the 12 Core v2.2.4 scenarios against the user's local KoboldCPP OpenAI-compatible Chat Completions endpoint. This is deliberately not part of hosted CI because CI has no access to the user's local model.

## Preconditions

- Start KoboldCPP with the Gemma 4 26B-A4B model loaded.
- Enable its OpenAI-compatible API at the address configured below (default http://127.0.0.1:5001/v1).
- Keep the NovelForge repository at the branch being tested; use the matching Core, full Registry and scenario file from that same branch.
- Ensure no other process is using the test database/report paths.

## Recommended run

From the NovelForge repository root:

```powershell
python run_behavioral_tests.py `
  --profile stable `
  --api-server http://127.0.0.1:5001/v1 `
  --model "koboldcpp/Gemma4-26B-A4B-Uncensored-HauhauCS-Balanced-IQ4_XS" `
  --runs 3 `
  --output behavioral_report.txt `
  --json-output behavioral_report.json
```

On shells that do not use PowerShell backticks, run the same arguments on one line.

The runner uses 12 scenarios × 3 runs (36 requests by default), a 2-of-3 pass threshold per scenario, and requires all 12 scenarios to pass for the final production gate. An unavailable endpoint or empty response is BLOCKED, not PASS.

## What is measured

- Narrative criteria from the scenario assertions.
- Raw response Output Contract validation against Core, Schema and the full field Registry.
- Registry and schema/semantic diagnostics separated from syntax and harness failures.
- Exact raw response and per-case diagnostics retained in the JSON report.

The behavioral runner does not prove the SillyTavern extension's stream interception or UI lifecycle. Those require a separate runtime test inside ST 1.19.1. Likewise, CI unit tests do not establish prose quality.

## Required report review

Do not summarize only the overall 0/12 or 12/12 count. Inspect each scenario's response, validation status, diagnostic codes, contract failure class, narrative verdict and notes. Classify failures as syntax, schema/semantic, Registry, harness or model behavior before changing Core or Adapter.

Keep behavioral_report.txt and behavioral_report.json outside the repository unless the user explicitly wants them committed. Do not merge the isolated branch based only on this gate; E8 and explicit user approval remain required.