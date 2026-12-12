# Available Tools

codebadger exposes its analysis capabilities as **MCP tools** that an LLM client
(Copilot, Claude, or any MCP agent) can call directly. Every tool takes a
`codebase_hash` (returned by `generate_cpg`) unless noted, runs a CPGQL query
against that codebase's Code Property Graph, and returns a structured JSON result.

The tools fall into five groups:

| Group | Purpose |
|-------|---------|
| [CPG lifecycle](#cpg-lifecycle) | Build, check, and free CPGs. |
| [Code browsing](#code-browsing) | Navigate methods, calls, and parameters. |
| [Semantic analysis](#semantic-analysis) | Control flow, types, raw CPGQL. |
| [Taint analysis & slicing](#taint-analysis--slicing) | Track untrusted data and data dependencies. |
| [Vulnerability detectors](#vulnerability-detectors) | Memory-safety and CWE-specific scanners. |
| [Extensibility](#extensibility) | Add your own CPGQL-backed detectors. |

> **CPG-only:** codebadger analyzes the Code Property Graph, not files on disk.
> Source is used only while the CPG is built and is then discarded, so there are
> no file-reading tools — use your own checkout for grep / reading source, and
> `run_cpgql_query` for graph-level code access (node `.code`).

> **Languages:** C, C++, Java, JavaScript, Python, Go, Kotlin, C#, PHP, Ruby,
> Swift, Rust, Ghidra, and Jimple by default; `cpg.supported_languages` narrows
> the list, and the `codebadger://supported-languages` resource reports the
> deployment's effective set. The memory-safety detectors are C/C++-focused;
> taint, browsing, and semantic tools work across all supported languages.

---

## CPG lifecycle

These manage the analysis artifact itself — the CPG is generated once and reused.

| Tool | What it does |
|------|--------------|
| `generate_cpg` | Build a CPG for a codebase. Accepts a **GitHub URL** (cloned first), a **local path**, or a pasted **code snippet** (`source_type="snippet"` with the code in `code`); a sub-path keeps large repos small. Returns immediately with a `codebase_hash` and builds in the background. The source is staged only for the build and then **discarded** (the CPG is the persisted artifact); a later regenerate re-fetches it. CPGs are cached on disk by content hash, so re-runs are instant. |
| `get_cpg_status` | Check whether a CPG is `generating`, `ready`, `sleeping`, or `failed`, and get the Joern server port if running. **Poll this** after `generate_cpg` until `ready`. |
| `get_backend_status` | Read-only capacity and catalog view: build queue depth, live Joern servers, memory budget, and a paged list of tracked CPGs with their full `codebase_hash`, filterable by `language` or `project`. Use it to resume work on an existing CPG and to pace concurrent builds. |
| `list_cpg_jobs` | Paged build-job history (durable queue): job id, codebase, status (`queued`, `running`, `done`, `failed`, `cancelled`), attempts, and timestamps. `generate_cpg` returns the `job_id` of the build it submitted. |
| `cancel_cpg_job` | Cancel a build that is still queued. If a worker claimed it first, the claim wins and the reply reports the job's actual status; existing CPGs are never touched. |
| `remove_cpg` | Free resources for a codebase. By default it terminates the Joern process and releases the port but **keeps the CPG `.bin`** on disk (status → `sleeping`) for fast re-activation. Pass `delete_files=True` to delete the cached artifacts entirely. |

---

## Code browsing

Orient yourself in an unfamiliar codebase — a graph-backed call hierarchy and
method index. (To read raw source, use your own checkout, or `run_cpgql_query`
to pull node `.code` from the graph.)

| Tool | What it does |
|------|--------------|
| `list_methods` | List methods/functions, with optional regex filters on name and file. |
| `list_calls` | List call relationships, filterable by caller and callee pattern. |
| `diff_cpgs` | Method-level diff between two CPGs, such as two commits (build each with `generate_cpg(commit=...)`) or two builds: added, removed, and modified methods, with whether a signature changed. Line-only moves count as unchanged. Warns when language, build options, or Joern version differ. |
| `diff_findings` | Run one memory-safety detector on two CPGs (e.g. two commits) and compare its findings: new, fixed, unchanged, or unconfirmed when a report was cut off by its limit. Findings are matched without line numbers, so code shifts don't make them look new. |
| `get_call_graph` | Outgoing (callees) or incoming (callers) call graph for a method, to a given depth. Select the root by `method_name` or by the exact `method_id` (`node_id` from `list_methods`, as a string or an integer); an ambiguous name lists candidate IDs. |
| `list_parameters` | Names, types, and order of a method's parameters, by name or exact `method_id`, with each method's owner (defining class). |
| `resolve_location` | Turn `file:line` or `file:line:column` into graph nodes with IDs, kind, column, and enclosing method, e.g. to pick one of two identical calls on a line and pass its ID to `find_taint_flows`. |
| `find_references` | Every read, write, read-write (`+=`, `++`), and address-taken use of one variable, found by its declaration (local or parameter of the innermost enclosing function that has it, so closures see outer variables, a file global, or a field of the enclosing type), so `x` never matches `x_count` or a pointer to it. |
| `find_literals` | Locate string and numeric literals, e.g. where an error message is produced. Punctuation is matched literally unless `match="regex"`; each hit carries the enclosing method's ID. |

---

## Semantic analysis

Deeper structural queries about control flow, types, and the macro layer — plus
a raw CPGQL escape hatch.

| Tool | What it does |
|------|--------------|
| `get_cfg` | Human-readable **control-flow graph** for a method (node-capped). Select it by `method_name` or exact `method_id`. |
| `get_type_definition` | Inspect a struct/class memory layout and its members. |
| `find_bounds_checks` | Check whether a buffer access has a corresponding bounds check on the index variable. A line without one moves to the nearest access or sized call within 3 lines, and the move is reported. |
| `run_cpgql_query` | Execute an **arbitrary CPGQL query** — the escape hatch for anything the tools above don't cover. Returns structured results. |
| `get_cpgql_syntax_help` | CPGQL syntax reference, common patterns, node types, and error fixes. Takes no `codebase_hash`. |

---

## Taint analysis & slicing

Track how untrusted data moves through the program and trace data dependencies.
Built on Joern's native dataflow engine (`reachableByFlows`).

| Tool | What it does |
|------|--------------|
| `find_taint_sources` | Locate likely external-input entry points (user input, env vars, network/file reads). |
| `find_taint_sinks` | Locate security-sensitive destinations (command execution, file ops, format strings). |
| `find_taint_flows` | Find concrete data flows from a source to a sink, including intermediate steps. |
| `get_program_slice` | Build a **backward** (what affects it) or **forward** (what it affects) slice from a call location, including dataflow and control dependencies. |
| `get_variable_flow` | Trace the data dependencies of a single variable at a location, with pointer-aliasing support. In a closure or lambda, the variable is resolved in the innermost enclosing function that declares it. |

---

## Vulnerability detectors

Purpose-built scanners that encode the query patterns for a specific bug class.
Each returns candidate findings with locations and supporting context. The
memory-safety detectors target **C/C++**.

### Memory safety

| Tool | Bug class |
|------|-----------|
| `find_use_after_free` | Use-After-Free — a pointer used after `free()` (intra- and inter-procedural, plus aliasing). |
| `find_double_free` | Double-Free — multiple `free()` calls on the same pointer. |
| `find_null_pointer_deref` | Null Pointer Dereference (CWE-476) — unchecked `malloc`/`calloc`/`realloc` results dereferenced. |
| `find_heap_overflow` | Heap buffer overflow (CWE-122) — a write that may exceed an allocated buffer. |
| `find_stack_overflow` | Stack buffer overflow (CWE-121) — a write past a fixed-size stack array's bounds. |
| `find_uninitialized_reads` | Uninitialized read (CWE-457) — a variable read before assignment. |

### Arithmetic & format

| Tool | Bug class |
|------|-----------|
| `find_integer_overflow` | Integer overflow/underflow (CWE-190) feeding an allocation or array index. |
| `find_format_string_vulns` | Format-string vulnerability (CWE-134) — a non-literal used as a `printf`-family format argument. |

### Concurrency & injection

| Tool | Bug class |
|------|-----------|
| `find_toctou` | TOCTOU race (CWE-367) — a file checked with `access`/`stat`/`lstat` then operated on separately. |
| `find_command_injection_sinks` | OS command injection (CWE-78) — a shell-exec function receiving a non-literal argument. |

---

## Extensibility

**Need a detector that isn't here?** You can add your own CPGQL-backed tool in
minutes without touching the core — see [Custom Tools](custom-tools.md).

> Git-history reconnaissance (mining fix commits) is no longer a built-in tool —
> codebadger keeps only the CPG, not the source `.git`. Run that recon on demand
> in your own checkout of the repository.

---

## Typical workflow

```mermaid
flowchart LR
    A[generate_cpg] --> B{get_cpg_status}
    B -- generating --> B
    B -- ready --> C[Explore<br/>list_methods · list_calls<br/>get_call_graph · list_parameters]
    C --> D[Hunt<br/>find_taint_flows · find_use_after_free<br/>find_integer_overflow · get_program_slice]
    D --> E{Promising?}
    E -- no --> C
    E -- yes --> F[Confirm<br/>get_variable_flow · get_cfg · run_cpgql_query]
    F --> G[Build & validate PoC]
```

See [Usage](usage.md) for client setup and a worked example session.
