"""
Centralized default configuration values.

This module contains all default configuration values used throughout the application.
This ensures a single source of truth for all configuration defaults, eliminating
duplication across config files and Python code.
"""

import os

# --- Backing services (Postgres / Redis) ----------------------------------
# Component defaults mirror the docker-compose service definitions. resolve_*_url()
# below build a connection URL from the SAME env vars compose uses
# (POSTGRES_*/REDIS_*), so a host-run MCP honors POSTGRES_PORT / REDIS_PORT /
# credential overrides without needing a full DATABASE_URL / REDIS_URL. Set
# DATABASE_URL or REDIS_URL to override the whole URL at once.
POSTGRES_USER = "codebadger"
POSTGRES_PASSWORD = "codebadger"
POSTGRES_DB = "codebadger"
POSTGRES_HOST = "localhost"
POSTGRES_PORT = "55432"
REDIS_HOST = "localhost"
REDIS_PORT = "56379"
REDIS_DB = "0"


def resolve_database_url() -> str:
    """Postgres URL: DATABASE_URL if set, else built from POSTGRES_* env/defaults."""
    explicit = os.getenv("DATABASE_URL")
    if explicit:
        return explicit
    return (
        f"postgresql://{os.getenv('POSTGRES_USER', POSTGRES_USER)}:"
        f"{os.getenv('POSTGRES_PASSWORD', POSTGRES_PASSWORD)}@"
        f"{os.getenv('POSTGRES_HOST', POSTGRES_HOST)}:"
        f"{os.getenv('POSTGRES_PORT', POSTGRES_PORT)}/"
        f"{os.getenv('POSTGRES_DB', POSTGRES_DB)}"
    )


def resolve_redis_url() -> str:
    """Redis URL: REDIS_URL if set, else built from REDIS_* env/defaults."""
    explicit = os.getenv("REDIS_URL")
    if explicit:
        return explicit
    return (
        f"redis://{os.getenv('REDIS_HOST', REDIS_HOST)}:"
        f"{os.getenv('REDIS_PORT', REDIS_PORT)}/"
        f"{os.getenv('REDIS_DB', REDIS_DB)}"
    )


SERVER_HOST = "127.0.0.1"
SERVER_PORT = 4242
SERVER_LOG_LEVEL = "INFO"
# Per-run file logging. When enabled, every run writes a timestamped log file
# under SERVER_LOG_DIR (rotated) in addition to stdout, so a `screen` run can be
# consulted after the fact instead of scrolling a firehose.
SERVER_LOG_DIR = "logs"
SERVER_LOG_TO_FILE = True
# Rotation: cap each log file and keep this many backups (per run file).
SERVER_LOG_MAX_BYTES = 50 * 1024 * 1024
SERVER_LOG_BACKUP_COUNT = 5

# Chat / hosted deployment posture. When true, source_type='local' is DISABLED in
# generate_cpg: a chat-facing MCP must never expose arbitrary host filesystem
# paths. Callers use a github.com/gitlab.com URL or a pasted snippet instead.
CHAT_DEPLOY = False

# --- Custom git clone servers (self-hosted Forgejo / Gitea / GitLab, ...) ----
# Beyond the built-in github.com/gitlab.com https allowlist, an operator can
# allowlist their own git server(s) for cloning via generate_cpg. Addresses are
# configured through the environment so a LAN deployment needs no code changes:
#   GIT_CLONE_EXTRA_HOSTS   ','-separated `host[:port]` entries accepted in
#                           addition to github.com/gitlab.com. A bare host means
#                           port 22 only; `host:port` pins that port; `host:*`
#                           allows any port on it. Custom hosts are cloned over
#                           ssh:// only (github.com/gitlab.com stay https-only).
#                           Parsed at startup — a malformed value fails the boot.
#   GIT_CLONE_SSH_KEY_PATH  Private key for ssh:// clones of custom hosts.
#   GIT_CLONE_SSH_KNOWN_HOSTS
#                           known_hosts file pinning the custom servers' host
#                           keys (StrictHostKeyChecking=yes). Unset = accept-new,
#                           i.e. trust-on-first-use.
#   GIT_CLONE_SSH_COMMAND   Full ssh command override (takes precedence over the
#                           key path; passed to git as GIT_SSH_COMMAND).
GIT_CLONE_EXTRA_HOSTS = ""
GIT_CLONE_SSH_KEY_PATH = ""
GIT_CLONE_SSH_KNOWN_HOSTS = ""
GIT_CLONE_SSH_COMMAND = ""

# Optional ':'-separated allowlist of host directory roots that source_type=
# 'local' paths must canonically resolve within. Empty = no allowlist (the
# denylist + symlink-resolving canonicalization in resolve_host_path still apply).
# Set this in trusted batch deployments to hard-contain local source access.
ALLOWED_SOURCE_ROOTS = ""

# The MCP endpoint rejects any Host header other than loopback (HTTP 421), which
# stops DNS-rebinding pages from driving the tools from a browser. Deployments
# reached by another name (a LAN IP, a DNS name, a reverse proxy) list it here as
# ','-separated hostnames; fnmatch wildcards such as `*.example.com` are allowed.
MCP_ALLOWED_HOSTS = ""

JOERN_BINARY_PATH = "joern"
JOERN_JAVA_OPTS = "-Xmx4G -Xms2G -XX:+UseG1GC -XX:+UseStringDeduplication -Dfile.encoding=UTF-8"
JOERN_SERVER_HOST = "localhost"
JOERN_SERVER_PORT = 8080
JOERN_PORT_MIN = 13371
JOERN_PORT_MAX = 13870
JOERN_SERVER_INIT_SLEEP_TIME = 3.0
JOERN_SERVER_STARTUP_TIMEOUT = 300

# Joern HTTP connection pooling defaults
HTTP_POOL_CONNECTIONS = 10
HTTP_POOL_MAXSIZE = 10
HTTP_CONNECT_TIMEOUT = 5.0
HTTP_READ_TIMEOUT = 300.0
HTTP_MAX_RETRIES = 3
HTTP_BACKOFF_FACTOR = 0.3

# 30 min: c2cpg/frontends on large repos (v8, full wireshark) routinely exceed
# 10 min. Scope the source path or lower this for small-only batches.
CPG_GENERATION_TIMEOUT = 1800
# Extra budget beyond the generation timeout before a 'generating' build with no
# live worker is reconciled to FAILED (covers queue wait + spawn + load).
CPG_GENERATION_DEADLINE_GRACE = 900
MAX_REPO_SIZE_MB = 1024
MIN_CPG_FILE_SIZE = 1024
OUTPUT_TRUNCATION_LENGTH = 2000

SUPPORTED_LANGUAGES = [
    "java", "c", "cpp", "javascript", "python", "go",
    "kotlin", "csharp", "ghidra", "jimple", "php", "ruby", "swift",
    "rust"
]

# Frontends that get the default exclusion rules (exclusion_patterns_for). ghidra
# and jimple read binaries/bytecode, where source-path rules don't apply. Rust was
# once omitted because the old prefix rules collapsed a rust2cpg CPG to 0 methods;
# the segment rules are validated against it like every other frontend.
LANGUAGES_WITH_EXCLUSIONS = [
    "c", "cpp", "java", "javascript", "python", "go",
    "kotlin", "csharp", "php", "ruby", "swift", "rust",
]

# Default --exclude-regex rules: whole directory names plus per-language test-file
# conventions. Never bare word prefixes: `test.*` used to drop redis's testhelp.h,
# `java/` every Maven src/main/java/, and `util/`, `helpers/`, `builder/`,
# `cache/` real product code. Measured on 30 repositories across 10 languages
# (20,254 source files), these rules exclude no product files and keep almost no
# tests, vendored code, or docs; the old prefix list dropped 1,203 product files.
#
# Every pattern must work under both frontend regimes:
#   * JVM frontends (c2cpg, javasrc2cpg, pysrc2cpg, ...) full-match the pattern
#     (`Regex.matches`) against the path RELATIVE to the input dir.
#   * astgen frontends (jssrc2cpg, ...) run an unanchored substring search
#     (`RegExp.test()`) against the ABSOLUTE path.
# `(?:^|.*/)` anchors a token at the start of the path or right after a `/`, so it
# matches a whole path component under both (see issue #23).
_SEG = "(?:^|.*/)"


def _dirs(*names: str) -> str:
    return _SEG + "(?:" + "|".join(names) + ")/.*"


EXCLUSION_COMMON = [
    _SEG + r"\.[^/]*(?:/.*)?",  # hidden files and directories (.git, .github, .venv, ...)
    _dirs("tests?", "Tests?", "testing", "testdata", "test-data", "__tests__", "__mocks__",
          "e2e", "fuzz", "fuzzing", "fuzzers?", "benchmarks?", "bench", "benches"),
    _dirs("examples?", "samples?", "demos?", "docs?", "documentation", "tutorials?"),
    # Vendored dependencies; callers auditing them pass their own patterns.
    _dirs("vendor", "node_modules", "bower_components", "third_party", "third-party",
          "3rdparty", "extern", "external", "deps"),
    # Build output and environments. `bin/` and `target/` hold product code in many
    # trees (radare2 libr/bin/), so only the toolchains that build there exclude them.
    _dirs("build", "dist", "out", "obj", r"cmake-build-[^/]*", "CMakeFiles",
          "__pycache__", r"\.?venv", "site-packages", "Pods", "DerivedData"),
]

# Below a JVM source root (src/<set>/java|kotlin/) directory names are package
# names (org/springframework/samples/...). For the JVM frontends (full match) the
# directory rules therefore consume the path one segment at a time and refuse to
# step into a source root: `examples/src/main/java/Ex.java` is still excluded, but
# `src/main/java/org/acme/samples/X.java` is not.
_JVM_PREFIX = r"(?:(?!src/[^/]+/(?:java|kotlin|scala|groovy)/)[^/]*/)*"
_JVM_TARGET = _JVM_PREFIX + r"target/.*"

EXCLUSION_BY_LANGUAGE = {
    "c": [r".*_(?:test|unittest|tests)\.[ch]$", _SEG + r"test_[^/]*\.c$"],
    "cpp": [r".*_(?:test|unittest|tests)\.(?:c|cc|cpp|cxx|h|hh|hpp)$",
            _SEG + r"test_[^/]*\.(?:cc|cpp|cxx)$"],
    "go": [r".*_test\.go$"],
    "python": [_SEG + r"test_[^/]*\.py$", r".*_test\.py$", _SEG + r"conftest\.py$"],
    "javascript": [r".*\.(?:test|spec)\.[cm]?[jt]sx?$", r".*\.min\.js$", r".*\.bundle\.js$"],
    "java": [_SEG + r"src/(?:test|it|[a-zA-Z]*Test)/.*", r".*(?:Test|Tests|IT|TestCase)\.java$",
             _JVM_TARGET],
    "kotlin": [_SEG + r"src/(?:test|[a-zA-Z]*Test)/.*", r".*(?:Test|Tests)\.kts?$", _JVM_TARGET],
    "csharp": [_dirs("bin"), _SEG + r"[^/]*\.(?:Tests?|UnitTests?|IntegrationTests?|Benchmarks?)/.*",
               r".*Tests?\.cs$"],
    "php": [r".*Test\.php$"],
    "ruby": [_dirs("spec", "specs", "features"), r".*_(?:spec|test)\.rb$"],
    "swift": [r".*Tests?\.swift$"],
    "rust": [_dirs("target")],
}

_JVM_LANGUAGES = {"java", "kotlin"}


def exclusion_patterns_for(language: str) -> list:
    """Default exclusion patterns for one language's frontend."""
    common = list(EXCLUSION_COMMON)
    if language in _JVM_LANGUAGES:
        common = [common[0]] + [p.replace(_SEG, _JVM_PREFIX, 1) for p in common[1:]]
    return common + list(EXCLUSION_BY_LANGUAGE.get(language, []))

QUERY_TIMEOUT = 300
CPG_LOAD_TIMEOUT = 300  # importCpg triggers overlay computation; kill if it exceeds this
QUERY_CACHE_ENABLED = True
QUERY_CACHE_TTL = 300
# Don't cache tool outputs larger than this (bytes) — large query results (e.g.
# full list_methods dumps) bloat the DB without much reuse benefit. Override via
# MAX_CACHE_OUTPUT_BYTES. 0 disables the cap.
MAX_CACHE_OUTPUT_BYTES = 262144

WORKSPACE_ROOT = "/tmp/codebadger"
CLEANUP_ON_SHUTDOWN = True

# Joern server pool (LRU eviction)
MAX_ACTIVE_JOERN_SERVERS = 16
JOERN_EVICTION_POLICY = "lru"

# Worker mode. "shared" = run all Joern query servers as processes
# inside the single codebadger-joern-server container (default; also the build
# container). "pool" = run each CPG's Joern server in its OWN cgroup-capped
# Docker container, so an OOM kills just that worker, not every server at once.
JOERN_WORKER_MODE = "shared"
# Image used for per-CPG worker containers in pool mode.
JOERN_WORKER_IMAGE = "codebadger-joern-server:latest"
# Port Joern binds INSIDE each pool worker container (published to a unique host
# port from the worker range below). Fixed because each container has its own
# network namespace.
JOERN_WORKER_INTERNAL_PORT = 8080
# Host-port range for pool workers. MUST be disjoint from JOERN_PORT_MIN/MAX
# (which the shared container already publishes) to avoid bind conflicts.
JOERN_WORKER_PORT_MIN = 14000
JOERN_WORKER_PORT_MAX = 14999

# Memory-aware admission. When > 0, the Joern pool admits servers
# while the sum of their per-CPG heap *reservations* stays under this budget
# (MB), evicting LRU servers to make room — instead of a fixed server count.
# 0 = auto-derive from host RAM at startup (see src/utils/recommend.py); the
# count cap above then acts only as a safety ceiling. With AUTO_TUNE_MEMORY=false
# a 0 budget stays 0 and the count cap alone limits admission.
JOERN_MEMORY_BUDGET_MB = 0

# Evict the LRU server when the container's RSS exceeds this (MB). A backstop
# on top of the reservation ledger. 0 = auto-derive from host RAM at startup.
JOERN_RSS_EVICTION_THRESHOLD_MB = 0

# Idle reaping. A Joern query worker that hasn't served a query for this many
# seconds is offloaded (container torn down, CPG marked SLEEPING) so it stops
# pinning RAM; the next query for that codebase transparently reactivates it
# (spawn + reload CPG). This is what bounds steady-state memory to the set of
# *recently active* codebases rather than every codebase ever queried. 0 = off.
JOERN_IDLE_TTL_SECONDS = 600
# How often the background reaper scans for idle workers (seconds).
JOERN_REAPER_INTERVAL_SECONDS = 60
# Read timeout for the post-import readiness probe (cpg.method...size). The probe
# must comfortably exceed the time a freshly-loaded CPG takes to answer its first
# query under host pressure; a too-short value (the old hard-coded 15s) condemned
# valid CPGs as failed/empty during load. The probe is still polled and the total
# verify time is bounded by the load_cpg timeout, so this only sets the per-poll cap.
JOERN_VERIFY_TIMEOUT_SECONDS = 60
# How many times to (re-spawn and) reload an existing cpg.bin from disk before
# marking a codebase permanently failed. A transient stall (host CPU/memory
# pressure) during reactivation used to fail the codebase on the first miss even
# though the CPG was valid on disk; a few bounded retries reclaim it without
# regenerating. A genuinely empty/broken build is never retried.
JOERN_LOAD_MAX_ATTEMPTS = 3

# MCP connection concurrency limit
MAX_MCP_CONNECTIONS = 16

# CPG build queue
CPG_BUILD_WORKERS = 4
# Max heap (GB) for each CPG-build frontend (c2cpg/javasrc2cpg/...). CRITICAL:
# without this the frontend JVM defaults its heap to ~25% of the container limit
# (~25 GB on a 100 GB cap), and N concurrent unbounded frontends exhaust host
# RAM and trigger the OOM-killer. Keep build_workers * build_heap within the
# generation reserve from scripts/recommend_config.py.
CPG_BUILD_HEAP_GB = 6
# Queue backend: "durable" = Postgres-backed jobs table (survives restart, never
# silently dropped, dedup + backpressure via the DB) — the default. "memory" =
# in-process asyncio.Queue (drops on full, lost on restart); use only for a
# throwaway single-process run.
CPG_QUEUE_BACKEND = "durable"
# Max pending (queued, not-yet-running) CPG build jobs before new requests are
# rejected with queue_full. Sizes only the waiting room — concurrent builds stay
# capped at CPG_BUILD_WORKERS, so raising this does NOT increase build memory. A
# value tied to build_workers (e.g. workers*4 = 8) saturates under a 12+-way
# client and rejects ~30% of generations; keep generous headroom here instead.
CPG_QUEUE_MAXSIZE = 64

# Ephemeral source: once a build produces a cpg.bin, the source snapshot under
# playground/codebases/<hash> (and any github clone there) is deleted — the CPG is
# the sole persisted artifact, and no tool reads source from disk anymore. A later
# regenerate re-fetches source (re-copy local / re-clone github). Set
# CPG_EPHEMERAL_SOURCE=false to keep snapshots (e.g. for debugging a build).
CPG_EPHEMERAL_SOURCE = True

# Large-project guard: generate_cpg returns a "large_project_warning" (instead of
# building) for a local source above either threshold, unless force=True. Meant to
# stop an interactive user from accidentally committing to a giant full-project
# build. Thresholds are deliberately high so only genuinely enormous trees warn;
# set CPG_LARGE_PROJECT_GUARD=false for unattended/batch drivers that always intend
# to build (they can't pass force=True per call).
CPG_LARGE_PROJECT_GUARD = True
CPG_LARGE_PROJECT_MAX_MB = 2000
CPG_LARGE_PROJECT_MAX_LOC = 2_000_000

# Hard ceiling on the on-disk cpg.bin size we will try to load into a Joern
# query server. A CPG above this almost never loads reliably into a
# memory-capped worker (FFmpeg's full tree at ~1.6 GB was the motivating case);
# above the ceiling we fail fast with guidance to scope the build instead of
# emitting the opaque "failed to reload into a Joern server". 2 GB.
CPG_MAX_LOAD_MB = 2048

# Auto-use a compile_commands.json discovered in a C/C++ source tree when the
# caller didn't pass `compile_commands` explicitly (highest-fidelity parse).
CPG_AUTODETECT_COMPILE_DB = True

# Cold-CPG garbage collection. By default the sweep only releases allocations
# (Joern server, port, memory) of CPGs gone cold and marks them SLEEPING; the
# cpg.bin stays on disk and reloads on the next query. Disk deletion is opt-in.
CPG_GC_ENABLED = True
CPG_GC_INTERVAL_SECONDS = 600
CPG_GC_MAX_AGE_SECONDS = 86400
CPG_GC_MAX_COUNT = 50
CPG_GC_DELETE_COLD = False

# Language-specific Joern frontend binaries (full paths inside the container)
# Per-frontend flag support, read from `<frontend> --help` (Joern as bundled in
# the container). The build path consults this so it only passes a flag to a
# frontend that actually accepts it — handing a C-only flag (e.g. --define,
# --compilation-database) to pysrc2cpg/jssrc2cpg/... makes the frontend error
# out and the whole build fail. `--exclude`/`--exclude-regex` are universal
# (every frontend supports them), so scoping via exclude-regex works for ALL
# languages; the header/define/compdb capabilities are frontend-specific.
# Capability keys: exclude_regex, include, define, auto_include_discovery,
# preprocessed, compilation_database.
FRONTEND_CAPABILITIES = {
    "c2cpg.sh":        {"exclude_regex", "include", "define", "auto_include_discovery",
                        "preprocessed", "compilation_database"},
    "swiftsrc2cpg.sh": {"exclude_regex", "define"},
    "javasrc2cpg":     {"exclude_regex"},
    "jssrc2cpg.sh":    {"exclude_regex"},
    "pysrc2cpg":       {"exclude_regex"},
    "gosrc2cpg":       {"exclude_regex"},
    "kotlin2cpg":      {"exclude_regex"},
    "csharpsrc2cpg":   {"exclude_regex"},
    "php2cpg":         {"exclude_regex"},
    "rubysrc2cpg":     {"exclude_regex"},
    "jimple2cpg":      {"exclude_regex"},
    "ghidra2cpg":      {"exclude_regex"},
    "rust2cpg":        {"exclude_regex"},
}

# Capability every frontend has, used as the safe fallback for unknown binaries.
FRONTEND_UNIVERSAL_CAPABILITIES = {"exclude_regex"}

LANGUAGE_COMMANDS = {
    "java":       "/opt/joern/joern-cli/javasrc2cpg",
    "c":          "/opt/joern/joern-cli/c2cpg.sh",
    "cpp":        "/opt/joern/joern-cli/c2cpg.sh",
    "javascript": "/opt/joern/joern-cli/jssrc2cpg.sh",
    "python":     "/opt/joern/joern-cli/pysrc2cpg",
    "go":         "/opt/joern/joern-cli/gosrc2cpg",
    "kotlin":     "/opt/joern/joern-cli/kotlin2cpg",
    "csharp":     "/opt/joern/joern-cli/csharpsrc2cpg",
    "ghidra":     "/opt/joern/joern-cli/ghidra2cpg",
    "jimple":     "/opt/joern/joern-cli/jimple2cpg",
    "php":        "/opt/joern/joern-cli/php2cpg",
    "ruby":       "/opt/joern/joern-cli/rubysrc2cpg",
    "swift":      "/opt/joern/joern-cli/swiftsrc2cpg.sh",
    "rust":       "/opt/joern/joern-cli/rust2cpg",
}


def frontend_capabilities(language: str) -> set:
    """Capabilities of the Joern frontend for `language` (safe fallback for
    unknown languages: the universal {exclude_regex})."""
    binary = LANGUAGE_COMMANDS.get(language, "")
    name = binary.rsplit("/", 1)[-1] if binary else ""
    return FRONTEND_CAPABILITIES.get(name, FRONTEND_UNIVERSAL_CAPABILITIES)


def frontend_supports(language: str, capability: str) -> bool:
    """True if `language`'s frontend accepts the given build flag capability."""
    return capability in frontend_capabilities(language)


# Source-file extensions that count as compilable translation units per
# language, used by include_globs scoping to decide which files to exclude when
# out of scope. C/C++ HEADERS are deliberately omitted so they stay resolvable
# for #include from in-scope sources (scoping restricts which TUs are compiled,
# never which headers can be included). Fallback: the LANGUAGE_EXTENSIONS entry.
SCOPE_SOURCE_EXTENSIONS = {
    "c":          ["c", "cc", "cpp", "cxx", "c++", "i"],
    "cpp":        ["c", "cc", "cpp", "cxx", "c++", "i"],
    "java":       ["java"],
    "javascript": ["js", "jsx", "mjs", "cjs", "ts", "tsx"],
    "python":     ["py", "pyi"],
    "go":         ["go"],
    "kotlin":     ["kt", "kts"],
    "csharp":     ["cs"],
    "php":        ["php", "phtml", "php3", "php4", "php5"],
    "ruby":       ["rb"],
    "swift":      ["swift"],
    "rust":       ["rs"],
}

# Default file extension per language, used to name a pasted code snippet
# (source_type="snippet") so the Joern frontend picks the right parser.
LANGUAGE_EXTENSIONS = {
    "java":       "java",
    "c":          "c",
    "cpp":        "cpp",
    "javascript": "js",
    "python":     "py",
    "go":         "go",
    "kotlin":     "kt",
    "csharp":     "cs",
    "jimple":     "jimple",
    "php":        "php",
    "ruby":       "rb",
    "swift":      "swift",
    "rust":       "rs",
}

# Upper bound on a pasted code snippet (source_type="snippet"). Snippets are meant
# to be small; anything larger should be staged as a local path or GitHub repo.
MAX_SNIPPET_BYTES = 1_000_000

# Resource ceilings for query inputs coming from the (LLM-driven) client. These
# bound how much CPU/memory/output a single tool call can demand from a Joern
# server and from the response channel.
MAX_QUERY_TIMEOUT_SECONDS = 300   # hard cap for any caller-supplied query timeout
MAX_RESULT_ROWS = 10000           # hard ceiling on rows a single query may return
MAX_QUERY_OUTPUT_BYTES = 5_000_000  # max raw Joern stdout we will parse / return
MAX_SEARCH_PATTERN_LEN = 512      # max length of a caller-supplied regex/name filter
MAX_TRAVERSAL_DEPTH = 64          # max caller-supplied graph depth (call-graph / slice)
