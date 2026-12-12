# codebadger

codebadger provides static analysis as a service to AI agents. It packages the
analyses that a security auditor runs by hand as tools that an agent calls by
name. An agent can ask whether a freed pointer is used again, whether a buffer
index is checked, or whether network input reaches a `memcpy`. codebadger then
runs an analysis program over the code's [Joern](https://joern.io/) Code
Property Graph (CPG) and returns a bounded answer with file and line. It uses
the Model Context Protocol (MCP), so Claude Code, VS Code, and custom agents
can call it.

## What codebadger adds

codebadger moves the expertise of an analyst from the agent into the server.
Joern provides the graph and a query language. Using them well requires
knowing which query to write and how to read its result. Language models,
especially small ones, often write such queries incorrectly.

### Analysis programs

Each tool runs an analysis program that encodes how an analyst answers one
question. codebadger ships 23 such programs in about 4,900 lines of CPGQL. The
table lists five of them.

| The agent asks | codebadger runs |
|---|---|
| Is this pointer used after it is freed? (`find_use_after_free`) | For each free, follows the freed value along data flow to later uses, which excludes uses after reassignment, on exclusive branches, or after a return. Then tracks aliases of the pointer and checks whether external input can reach the free. |
| Is this allocation size safe? (`find_integer_overflow`) | Finds allocation sizes built by multiplication, shifts, or addition of variables. Skips `calloc` and `reallocarray`, which check overflow themselves, and looks for overflow guards in the conditions that control the call. |
| Is this index checked? (`find_bounds_checks`) | Derives the facts each controlling condition guarantees on the branch that reaches the access, including through `!(a || b)` and `a && b`, and reports whether the index is bounded on both sides. |
| What decides the value on this line? (`get_program_slice`) | Computes reaching definitions and control dependences, follows values through call arguments and struct fields into other functions, and lists the key lines to check first. |
| Can input reach a dangerous call? (`find_taint_flows`) | Tests language-specific catalogs of input sources against catalogs of dangerous sinks, and returns each path with its intermediate steps. |

The ten detectors cover use-after-free, double free, null dereference, heap and
stack overflows, uninitialized reads, integer overflow, format strings, TOCTOU,
and command injection. Browsing tools cover methods, calls, call graphs,
control flow, types, literals, and variable references resolved to their
declarations. [Available Tools](docs/available-tools.md) lists all of them.
When no tool fits, `run_cpgql_query` runs any CPGQL query.

### Service design for language models

The service layer adapts each answer to the limits of a language model.

- Every reply states its size and whether it was cut off (`total`,
  `returned`, `truncated`). Analysis tools default to a compact view that fits
  in a model's context.
- Tools accept the location and name forms that agents send, such as
  `parser.c:120`, `Type::method`, and `pkg.Type.method`. All tools parse them
  the same way.
- A failed call returns a stable error code and a one-line fix. For a failed
  CPGQL query, the fix names the specific mistake and comes before a short
  excerpt of the compiler output.
- `generate_cpg` builds a graph in the background from a GitHub URL, a local
  path, or a pasted snippet. codebadger caches graphs by source, commit, and
  build options. Idle graphs sleep and wake on the next query.
- A memory-aware pool of Joern workers serves many graphs at once. State lives
  in Postgres and Redis, so large batch evaluations can run and resume without
  supervision.

codebadger supports C, C++, Java, JavaScript, Python, Go, Kotlin, C#, PHP,
Ruby, Swift, and Rust, plus Jimple bytecode and binaries through Ghidra.
Researchers used it to find CVEs in libsoup, VLC, libxml2, and PHP (see
[TROPHIES.md](TROPHIES.md)).

## Getting started

The following steps need a machine with Docker.

1. Start the server.

   ```bash
   git clone https://github.com/qcri/codebadger && cd codebadger
   cp .env.example .env
   sed -i "s|^PLAYGROUND_HOST_PATH=.*|PLAYGROUND_HOST_PATH=$PWD/playground|" .env
   ./scripts/deploy.sh
   ```

2. Connect your assistant. For Claude Code:

   ```bash
   claude mcp add --transport http codebadger http://localhost:4242/mcp
   ```

3. Ask a question. A first try needs no repository:

   > Use codebadger to analyze this C snippet and tell me whether it has a
   > use-after-free: `void f(char *p) { free(p); if (p[0]) puts(p); }`

   The assistant calls `generate_cpg` with the snippet, waits for
   `get_cpg_status` to report `ready`, and runs `find_use_after_free`, which
   reports the read of `p[0]` after the free.

To analyze a real project, give the assistant a GitHub URL or a local path.

## Setup

### Requirements

- Docker Engine with the Compose v2 plugin.
- A host dedicated to codebadger. The server starts Joern workers through the
  Docker socket, which is root-equivalent on the host. Read
  [Security](docs/security.md) before you expose it to a network.
- RAM for the graphs you load. A loaded graph needs many times the memory of
  its file on disk, so set the budget before you analyze large projects.

### Deploy the full stack

1. Clone the repository and create `.env`:

   ```bash
   git clone https://github.com/qcri/codebadger && cd codebadger
   cp .env.example .env
   ```

2. Edit `.env`:

   | Variable | Set it to |
   |---|---|
   | `PLAYGROUND_HOST_PATH` | The absolute path of `./playground`. Required, because Joern workers mount it through the host's Docker daemon. |
   | `MCP_HOST` | `127.0.0.1` behind a reverse proxy, or `0.0.0.0` to listen on all interfaces. |
   | `JOERN_MEM_LIMIT`, `JOERN_MEMORY_BUDGET_MB` | The values printed by `python scripts/recommend_config.py`. The defaults derive a budget from host RAM. |

3. Build and start the stack, then check its health:

   ```bash
   ./scripts/deploy.sh
   curl -s http://localhost:4242/health
   ```

   A healthy server reports `"status":"up"` with Joern, Postgres, and Redis up.
   The MCP endpoint is `http://<host>:4242/mcp`.

4. Day-to-day operation uses the same script:

   ```bash
   ./scripts/deploy.sh status     # health and container state
   ./scripts/deploy.sh logs       # follow the server log
   ./scripts/deploy.sh restart
   ./scripts/deploy.sh down
   ```

Clients that reach the server under a hostname other than `localhost` need
that hostname in `MCP_ALLOWED_HOSTS`. The server answers other hostnames with
HTTP 421.

### Connect a client

| Client | Setup |
|---|---|
| Claude Code | `claude mcp add --transport http codebadger http://localhost:4242/mcp` |
| VS Code | In `mcp.json`: `{"servers": {"codebadger": {"url": "http://localhost:4242/mcp", "type": "http"}}}` |
| Claude Desktop | In `claude_desktop_config.json`: `{"mcpServers": {"codebadger": {"url": "http://localhost:4242/mcp", "type": "http"}}}` |
| Your own code | Any MCP client over streamable HTTP. See below. |

### Develop on the server

To run the MCP server from a Python checkout while Joern, Postgres, and Redis
run in Docker:

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
docker compose up -d --scale codebadger-mcp=0
cp config.example.yaml config.yaml
python main.py
```

[Installation](docs/installation.md) has the details, and
[Deployment](docs/deployment.md) covers worker modes, backups, and large batches.

## Usage

### In an AI coding assistant

The assistant chooses the tools from a stated goal, for example: "Build
a CPG of https://github.com/GNOME/libsoup and check whether any header length
read from the network reaches a memcpy without a bounds check." A typical
sequence of calls:

```text
generate_cpg(source_type="github", source_path="https://github.com/GNOME/libsoup", language="c")
get_cpg_status(codebase_hash=...)                      # poll until "ready"
list_methods(codebase_hash=..., name_pattern=".*header.*")
find_taint_flows(codebase_hash=..., mode="auto")
get_program_slice(codebase_hash=..., location="soup-headers.c:120")
find_bounds_checks(codebase_hash=..., buffer_access_location="soup-headers.c:131")
```

### In your own agent or pipeline

With [FastMCP](https://gofastmcp.com):

```python
from fastmcp import Client

async with Client("http://localhost:4242/mcp") as client:
    build = await client.call_tool("generate_cpg", {
        "source_type": "local", "source_path": "/path/to/repo", "language": "c"})
    codebase_hash = build.structured_content["codebase_hash"]
    # poll get_cpg_status until "ready", then call any analysis tool
```

[examples/sample_client.py](examples/sample_client.py) is a complete script.
For agent prompts, follow the tool order in the
[LLM workflow guide](docs/llm-workflows.md).

### To review a change

Build two commits with `generate_cpg(commit=...)`, then compare them.
`diff_cpgs` lists the methods added, removed, or modified. `diff_findings`
reruns a detector on both graphs and reports which findings the change
introduced or fixed.

### With your own analyses

`run_cpgql_query` runs any CPGQL query, and `get_cpgql_syntax_help` explains
the syntax and common mistakes. To turn a query into a permanent tool, write it
as a Scala template and register it, as described in
[Custom Tools](docs/custom-tools.md).

## Configuration

Settings live in `config.yaml`, and environment variables override them.
[Configuration](docs/configuration.md) lists every option.

## Documentation

| Doc | Contents |
|-----|----------|
| [Installation](docs/installation.md) | Prerequisites, Docker setup, local development |
| [Usage](docs/usage.md) | MCP clients, an example session, researcher workflow |
| [LLM workflow guide](docs/llm-workflows.md) | Recommended tool order for agents |
| [Available Tools](docs/available-tools.md) | Every tool and what it returns |
| [Configuration](docs/configuration.md) | `config.yaml` and environment reference |
| [Deployment](docs/deployment.md) | Postgres, Redis, memory sizing, scaling |
| [Architecture](docs/architecture.md) | System design and diagrams |
| [Security](docs/security.md) | Threat model and production hardening |
| [Custom Tools](docs/custom-tools.md) | Adding your own detectors |
| [Contributing](docs/contributing.md) | Development setup, tests, commit format |
| [Roadmap](docs/roadmap.md) | What has shipped and what is next |

## Testing

```bash
pytest tests/ -q --ignore=tests/integration
```

[Contributing](docs/contributing.md) explains the Postgres, integration, and
live Joern tests.

## News

codebadger and its paper, "Bridging Code Property Graphs and Language Models
for Program Analysis", were accepted at the Software Vulnerability Management
Workshop at ICSE 2026.

## Reporting vulnerabilities found with codebadger

Open a pull request that adds it to [TROPHIES.md](TROPHIES.md) with the CVE ID,
project, a one-line description, and the date.

## Citation

```bibtex
@inproceedings{lekssays2026bridging,
  title={Bridging Code Property Graphs and Language Models for Program Analysis},
  author={Lekssays, Ahmed},
  booktitle={Proceedings of the 2026 IEEE/ACM 4th International Workshop on Software Vulnerability Management},
  pages={33--40},
  year={2026}
}
```

## License

GPL-3.0. See [LICENSE](LICENSE).
