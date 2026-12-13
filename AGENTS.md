# Contributor guide for coding agents

This file tells coding agents how to change the codebadger repository. Agents that use codebadger over MCP to analyze other code do not read it. They get the server instructions and tool descriptions, and the docs for them are `README.md` and `docs/llm-workflows.md`.

## Repository map

codebadger is a FastMCP server that answers code questions from Joern Code Property Graphs (CPGs).

| Path | Contents |
|---|---|
| `main.py` | Server entry point, MCP server instructions, HTTP Host guard |
| `src/tools/` | MCP tools by group: `core_tools.py` (CPG lifecycle), `code_browsing_tools.py`, `taint_analysis_tools.py`, `custom_tools.py` |
| `src/tools/_common.py` | Shared helpers every tool uses: `tool_error`, `tool_errors`, `run_query`, `parse_location`, `require_cpg` |
| `src/tools/queries/` | Scala (CPGQL) analysis programs, one `.scala` template per analysis, loaded by `QueryLoader` |
| `src/services/` | Query execution, Joern worker pool, Postgres catalog, Redis coordination, Git cloning |
| `src/config.py`, `src/defaults.py` | Configuration loading and shipped defaults, including the environment override map `ENV_OVERRIDES` |
| `tests/` | Unit tests, live Joern tests (`*_live.py`), and `tests/integration/` |
| `docs/` | User and operator documentation |

## Build and test

All commands run from the repository root. Run tests inside the MCP image so the Python and Joern versions match CI.

| Purpose | Command |
|---|---|
| Focused tests | `docker run --rm -v "$PWD:/workspace" -w /workspace codebadger-mcp:latest pytest -q -p no:cacheprovider <tests>` |
| Full unit suite | Same command with `tests/ --ignore=tests/integration` |
| Live Joern tests | Add `-v /var/run/docker.sock:/var/run/docker.sock -e CODEBADGER_LIVE_JOERN=1 -e CODEBADGER_JOERN_CONTAINER=<joern container>` and select `tests/*_live.py` |
| Rebuild the image | `docker compose build codebadger-mcp` |

Mount the Docker socket for the full suite as well, so tests that need Docker run instead of skipping. A skipped test is not a passing test: report skips that cover your change.

Live tests import small fixture projects into a Joern server on port 18091 inside the named container and reset its workspace after each module. Run them for any change to a `.scala` template, because the unit suite does not execute CPGQL.

Postgres and integration tests need a test database. `docs/contributing.md` gives the setup.

## Change workflow

1. Branch from `main`.
2. Make one behavior change or one tool repair per commit.
3. Write a regression test first and confirm that it fails without the change.
4. Run the focused tests, then the full unit suite, then the live tests if a template changed.
5. Run `git diff --check`.
6. Commit with a subject in the form `type(component): description`. The description has 6 to 9 words, is imperative, starts lowercase, and has no trailing period. Do not add AI co-author or "Generated with" trailers.

`python3 scripts/check_commit_msg.py --title "<subject>"` checks a subject, and `git config core.hooksPath .githooks` runs the check on every commit. The valid types and components are listed in `docs/contributing.md` and enforced by the script. Pull requests are squash-merged, so the PR title must follow the same form.

## Writing a tool or analysis

A tool is a thin Python function. The analysis lives in its Scala template.

1. Write the analysis in `src/tools/queries/<name>.scala`. Use `{{placeholder}}` for inputs and wrap the output in `<codebadger_result>` tags.
2. Load it with `QueryLoader.load("<name>", ...)`. The loader escapes string values and clamps numeric ones, so never format user input into CPGQL any other way.
3. Run it with `run_query` from `_common.py`, which handles caching, timeouts, and query errors.
4. Parse locations with `parse_location`, so every tool accepts the same `file:line` forms.
5. Add unit tests for the Python side and a `tests/test_<name>_live.py` test that runs the template on a small fixture.
6. Add the tool to `docs/available-tools.md`.

Detectors that users add without changing the core go in `custom_tools.py`, as described in `docs/custom-tools.md`.

## Output and error contract

Language models consume every reply, so the contract below matters as much as the analysis.

- Bound every result that can grow. Expose `total`, `returned`, and `truncated`, and add `page`, `page_size`, and `total_pages` when the result pages.
- Raise failures with `tool_error(code, message, hint)` or the `tool_errors` decorator. The text is one line, `CODE: message Hint: fix`, with a stable code such as `VALIDATION_ERROR`, `QUERY_ERROR`, `SERVER_UNAVAILABLE`, or `TIMEOUT`.
- Write hints that name the next call or the corrected argument. Never name a tool that the deployment disables.
- Keep caller-supplied patterns authoritative. A narrowed default needs a documented and tested opt-in broad mode.
- Never put secrets, host paths outside the playground, or other users' codebase hashes into a reply.

## CPGs and live servers

- Use the bundled fixture `playground/codebases/core` or small inline fixtures for tests. Do not build large CPGs unless the task needs one.
- A CPG can sleep while its files stay on disk, and the next query reactivates it. After a live check, release the worker with `remove_cpg(delete_files=false)`.
- `remove_cpg(delete_files=true)` deletes the CPG, the copied source, and the catalog row. Use it only when the task asks for deletion.
- Do not commit `config.yaml`, playground CPGs, logs, `pgdata/`, Redis data, or worker state. Shipped defaults belong in `config.example.yaml` and `src/defaults.py`.

## Documentation

Update the doc under `docs/` that describes any behavior you change, and `README.md` when installation or usage changes. A new environment variable needs an entry in `ENV_OVERRIDES`, a row in `docs/configuration.md`, and, if Docker users should set it in `.env`, a line in the `codebadger-mcp` environment of `docker-compose.yml`.

Write new prose plainly. Use short sentences, the active voice, no em dashes, and no semicolons. Keep each paragraph on one line.

## Handoff

Report the commit hashes, the focused and full test results with skip counts, and the live test result for template changes. If a check could not run, say which one and why.
