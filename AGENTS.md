# Rules for agents working in this repo

## No secrets, no personal data
This repository is PUBLIC. Never commit or put in a PR, issue or comment:
- API keys, tokens or passwords (use environment variables; `.env` is gitignored, `.env.example` holds names only)
- personal data such as phone numbers, emails or addresses

CI runs gitleaks on every PR. A failing secret scan blocks merge.

## How changes merge (Catena way, owner-approved 2026-11-30)
The owner has authorised Claude to merge its own PRs, hands-free but watched, when ALL of these hold on the exact head commit:
1. The author has read the whole diff (self check).
2. A fresh reviewer agent that never saw the build gives `VERDICT: ready`.
3. A security reviewer gives `SECURITY: no new findings`. This repo touches AI, input handling and routes, so it is always required.
4. CI (tests + secret scan) is green on that exact head sha.
5. The PR merges cleanly, and every comment has been read and handled.

The PR body's "Review record" carries only the canonical VERDICT and SECURITY lines. Anything short of all five stays DRAFT. Merge with a merge commit, and post a merge note in the project thread. Watch the PR until it merges; never fire and forget.

## Results honesty
Benchmark numbers in README come only from real runs saved under `results/`. Never write a number that was not measured.
