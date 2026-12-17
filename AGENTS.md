# T3 Agents Stack

Instructions for work in this repository. Every agent session also loads `rules/AGENTS.md`. Do not copy those rules here.

- Run `tests/run.sh` before pushing. CI runs that same harness.
- Version pins are the defaults in `compose.yml` and `Dockerfile`. Do not set them in `instances/*.env`.
- Do not commit `instances/*.env`, `reviewer/reviewer.env`, tokens, or keys.
- The image is amd64 only.
- Regenerate the seccomp profiles with the commands in the docstring of `seccomp/make-agents-profile.py`: download Docker's default profile, then run `python3 seccomp/make-agents-profile.py /tmp/default.json <commit> > seccomp/agents.json`, and the same with `reviewer` as the third argument for `seccomp/reviewer.json`.
