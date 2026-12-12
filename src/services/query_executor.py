import json
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional, Union, TYPE_CHECKING

from ..models import QueryResult, SessionStatus
from ..exceptions import QueryExecutionError
from ..defaults import (
    MAX_QUERY_TIMEOUT_SECONDS,
    MAX_RESULT_ROWS,
    MAX_QUERY_OUTPUT_BYTES,
)
from ..utils.validators import sanitize_error_text
from .coordination import QueryLockTimeout
from .joern_client import HTTP_ERROR_PREFIX
from ..telemetry import get_tracer
from .joern_server_manager import JoernServerManager

if TYPE_CHECKING:
    from .joern_client import JoernServerClient
    from ..services.codebase_tracker import CodebaseTracker

# A query waits this long for a sleeping CPG to reload, then gets a retry hint.
REACTIVATION_WAIT_SECONDS = 60

logger = logging.getLogger(__name__)
tracer = get_tracer()

# Dataflow queries (reachableByFlows) return huge result sets and run for minutes.
# Auto-cap their output and give them a higher default timeout.
_DATAFLOW_PATTERNS = (".reachableByFlows", "reachableByFlows")
_DATAFLOW_RESULT_LIMIT = 50
_DATAFLOW_DEFAULT_TIMEOUT = 120  # seconds

# Scala 3 compiler diagnostics, e.g. "-- [E008] Not Found Error: ---" or "-- Error: ---".
# Joern prints them to stdout with a successful HTTP reply, so they must be detected here.
_COMPILE_ERROR_RE = re.compile(r"^-- (?:\[E\d+\] )?[A-Za-z ]*Error:", re.MULTILINE)
_ANSI_RE = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
_MAX_COMPILE_ERROR_CHARS = 2000


_SCALAR_OPEN = "<codebadger_scalar>"
_SCALAR_CLOSE = "</codebadger_scalar>"

class QueryExecutor:
    """Service for executing CPGQL queries against CPGs using Joern HTTP server"""

    def __init__(
        self,
        joern_server_manager: Optional["JoernServerManager"] = None,
        config: Optional[Dict[str, Any]] = None,
        codebase_tracker: Optional["CodebaseTracker"] = None,
        coordinator=None,
    ):
        self.joern_server_manager = joern_server_manager
        self.config = config or {}
        self.codebase_tracker = codebase_tracker
        # Serialize queries per codebase so a runaway query on one JVM doesn't
        # cause a second request to pile on. The (Redis-backed) coordinator makes
        # this lock hold across processes.
        if coordinator is None:
            raise ValueError("QueryExecutor requires a coordinator")
        self.coordinator = coordinator

    def _is_loading(self, codebase_hash: str) -> bool:
        """True if the codebase is mid-load/build, so its JVM is legitimately
        busy (not runaway) and must not be terminated on a query timeout."""
        if not self.codebase_tracker:
            return False
        try:
            info = self.codebase_tracker.get_codebase(codebase_hash)
        except Exception:
            return False
        if not info:
            return False
        return info.metadata.get("status") in (
            SessionStatus.LOADING,
            SessionStatus.GENERATING,
        )

    def execute_query(
        self,
        codebase_hash: str,
        cpg_path: str,
        query: str,
        timeout: int = 30,
        limit: Optional[int] = None,
    ) -> QueryResult:
        """Execute a CPGQL query using the Joern server for the specific codebase"""
        with tracer.start_as_current_span("query.execute") as span:
            span.set_attribute("query.codebase_hash", codebase_hash)
            span.set_attribute("query.length", len(query))

            start_time = time.time()

            # Clamp a caller-supplied timeout so an LLM can't hold a JVM + the
            # per-codebase query lock for an unbounded period.
            try:
                timeout = max(1, min(int(timeout), MAX_QUERY_TIMEOUT_SECONDS))
            except (TypeError, ValueError):
                timeout = 30

            try:
                logger.debug(f"Executing query for codebase {codebase_hash}: {query[:100]}...")

                if not self.joern_server_manager:
                    return QueryResult(
                        success=False,
                        error="No Joern server manager configured",
                        error_code="SERVER_UNAVAILABLE",
                        execution_time=time.time() - start_time,
                    )

                # Serialize queries per codebase: one JVM handles one query at a
                # time. Cross-process when the coordinator is Redis-backed.
                with self.coordinator.codebase_query_lock(codebase_hash):
                    port = self.joern_server_manager.get_server_port(codebase_hash)
                    if not port:
                        info = (
                            self.codebase_tracker.get_codebase(codebase_hash)
                            if self.codebase_tracker else None
                        )
                        status = info.metadata.get("status") if info else None
                        # Don't dispatch a query into a build/load in progress: the
                        # server isn't ready, so the call would hit a dead/not-ready
                        # port and surface as "connection refused". Tell the caller
                        # to poll instead.
                        if status in (SessionStatus.LOADING, SessionStatus.GENERATING):
                            return QueryResult(
                                success=False,
                                error="CPG is still loading; try again shortly.",
                                error_code="SERVER_UNAVAILABLE",
                                execution_time=time.time() - start_time,
                            )
                        # SLEEPING (idle-reaped) or READY-but-server-gone (a zombie
                        # whose worker was reaped/evicted): reactivate from the CPG
                        # on disk rather than failing. reload_with_retry absorbs a
                        # transient reactivation stall.
                        if info and info.cpg_path and status in (
                            SessionStatus.SLEEPING, SessionStatus.READY,
                        ):
                            logger.info(
                                f"Reactivating {status} codebase {codebase_hash} (no live server)"
                            )
                            try:
                                port = self._reactivate_bounded(codebase_hash, info.cpg_path)
                            except Exception as e:
                                return QueryResult(
                                    success=False,
                                    error=f"Failed to reactivate codebase: {e}",
                                    error_code="SERVER_UNAVAILABLE",
                                    execution_time=time.time() - start_time,
                                )
                            if port is None:
                                return QueryResult(
                                    success=False,
                                    error="CPG is loading after an idle period. Retry in about a minute.",
                                    error_code="SERVER_UNAVAILABLE",
                                    execution_time=time.time() - start_time,
                                )
                    if not port:
                        return QueryResult(
                            success=False,
                            error=f"No Joern server running for codebase {codebase_hash}",
                            error_code="SERVER_UNAVAILABLE",
                            execution_time=time.time() - start_time,
                        )

                    joern_client = self.joern_server_manager.get_or_create_client(codebase_hash)

                    # Single health check — no sleep. If the server was killed due to a
                    # previous query timeout it will be absent; auto-wake handles restart
                    # on the next call.
                    if not joern_client.check_health(timeout=10):
                        logger.warning(f"Joern server on port {port} not responding")
                        return QueryResult(
                            success=False,
                            error=(
                                f"Joern server not responding (port {port}). "
                                f"It may be restarting after a previous timeout. Try again shortly."
                            ),
                            error_code="SERVER_UNAVAILABLE",
                            execution_time=time.time() - start_time,
                        )

                    normalized_query, server_cap = self._plan_query(query, limit)
                    logger.debug(f"Normalized query for execution: {normalized_query}")

                    result = self._execute_via_client(
                        joern_client, normalized_query, timeout, server_cap=server_cap
                    )
                    result.execution_time = time.time() - start_time
                    span.set_attribute("query.execution_time_s", result.execution_time)
                    span.set_attribute("query.success", result.success)

                    # On timeout: kill the server so a runaway JVM doesn't peg CPU.
                    # Mark it sleeping so the next query auto-reactivates transparently.
                    # BUT never kill a server that is mid-load/build: a query that
                    # times out while a CPG is still importing means the JVM is busy,
                    # not runaway — terminating it aborts the load and permanently
                    # fails the codebase. Leave it to finish; the caller retries.
                    if result.error_code == "TIMEOUT":
                        if self._is_loading(codebase_hash):
                            logger.info(
                                f"Query timed out for {codebase_hash} while it is "
                                f"loading/generating — leaving the server to finish, "
                                f"not terminating"
                            )
                            return result
                        logger.warning(
                            f"Query timed out for {codebase_hash} — terminating server "
                            f"to stop runaway JVM (same pattern as load_cpg timeout)"
                        )
                        self.joern_server_manager.terminate_server(codebase_hash)
                        if self.codebase_tracker:
                            try:
                                self.codebase_tracker.update_codebase(
                                    codebase_hash,
                                    joern_port=None,
                                    metadata={"status": SessionStatus.SLEEPING},
                                )
                            except Exception as e:
                                logger.warning(f"Failed to mark codebase sleeping after timeout: {e}")

                    return result

            except QueryLockTimeout as e:
                logger.warning(f"Query lock busy for {codebase_hash}: {e}")
                return QueryResult(
                    success=False,
                    error="Server busy: another request is using this CPG. Try again shortly.",
                    error_code="SERVER_BUSY",
                    execution_time=time.time() - start_time,
                )
            except Exception as e:
                execution_time = time.time() - start_time
                logger.error(f"Error executing query: {e}", exc_info=True)
                return QueryResult(
                    success=False,
                    error=sanitize_error_text(str(e)),
                    execution_time=execution_time,
                )

    def _normalize_query(self, query: str, limit: Optional[int] = None) -> str:
        """Return only the normalized query text; see _plan_query."""
        return self._plan_query(query, limit)[0]

    def _plan_query(self, query: str, limit: Optional[int] = None) -> tuple[str, Optional[int]]:
        """Normalize a query to a JSON-producing form and report any server-imposed row cap.

        Returns (normalized_query, server_cap). When the server picks or clamps the limit,
        the query fetches server_cap + 1 rows so the caller can trim the extra row and know
        the cap cut results off. An explicit caller limit within bounds is authoritative and
        yields server_cap=None.

        A collection result is capped and serialized with `.toJsonPretty`; a single
        value (`.size`, `.id.head`) is wrapped in a scalar envelope that _parse_output
        turns back into a number or string. Which one applies is decided at run time.
        The base query is PARENTHESISED first: otherwise a trailing serializer binds only
        to the last operand of a `++` chain, so the String from toJsonPretty concatenates
        into the list as `List[String | Char]` — the run_cpgql_query char-explosion bug.

        Block queries ({ ... }) that already manage their own output are left untouched: a
        self-emitting <codebadger_result> envelope (the analysis templates — where the marker
        earns its keep), or an explicit .toJson/.toString tail."""
        query = query.strip()

        # Block queries that produce their own output — leave as-is.
        if query.startswith('{') and query.endswith('}'):
            if ('<codebadger_result>' in query
                    or '.toJsonPretty' in query
                    or '.toJson' in query
                    or '.toString()' in query[-50:]):
                return query, None

        # Remove existing output modifiers from the end
        if query.endswith('.toJsonPretty'):
            base_query = query[:-13]
        elif query.endswith('.toJson'):
            base_query = query[:-7]
        elif query.endswith('.l'):
            base_query = query[:-2]
        elif query.endswith('.toList'):
            base_query = query[:-7]
        else:
            base_query = query

        # Auto-cap dataflow queries that are not already limited — they fan out over the
        # entire identifier set and return enormous result sets if unconstrained.
        server_cap: Optional[int] = None
        if limit is None:
            # Dataflow queries fan out over the whole identifier set; anything else
            # unbounded (e.g. a raw `cpg.method.l`) could stream the whole graph back.
            if any(p in base_query for p in _DATAFLOW_PATTERNS):
                server_cap = _DATAFLOW_RESULT_LIMIT
            else:
                server_cap = MAX_RESULT_ROWS
        elif limit > MAX_RESULT_ROWS:
            server_cap = MAX_RESULT_ROWS
        cap = server_cap + 1 if server_cap is not None else max(int(limit), 1)

        # Whether the result is a collection or a single value (`.size`, `.id.head`,
        # `.name.head`) is decided when it runs, not guessed from the text: a
        # collection is capped and serialized as a JSON array; anything else comes
        # back in a scalar envelope so numbers stay numbers. A block binds the whole
        # expression (a `++` chain would otherwise bind only its last operand) and
        # accepts statements such as `val`. A single match expression keeps the REPL
        # from echoing it.
        return (
            f"({{\n{base_query}\n}}: Any) match {{\n"
            f"  case __cbIt: IterableOnce[?] => __cbIt.iterator.take({cap}).toList.toJsonPretty\n"
            f'  case __cbValue => "{_SCALAR_OPEN}\\n" + List(__cbValue).toJson + "\\n{_SCALAR_CLOSE}"\n'
            f"}}"
        ), server_cap

    def _execute_via_client(
        self,
        joern_client: 'JoernServerClient',
        query: str,
        timeout: int,
        server_cap: Optional[int] = None,
    ) -> QueryResult:
        """Execute query using Joern server client"""
        try:
            logger.debug(f"Executing query via Joern client: {query[:100]}...")

            result = joern_client.execute_query(query, timeout=timeout)

            if result.get("success"):
                stdout = result.get("stdout", "")
                compile_error = self._compile_error(stdout)
                if compile_error:
                    logger.warning(f"Query failed to compile: {compile_error[:200]}")
                    return QueryResult(
                        success=False,
                        error=sanitize_error_text(compile_error, max_len=_MAX_COMPILE_ERROR_CHARS),
                        error_code="QUERY_ERROR",
                    )
                # Bound the raw payload we parse/return so a single query can't
                # exhaust memory or flood the response channel.
                truncated = False
                if len(stdout) > MAX_QUERY_OUTPUT_BYTES:
                    stdout = stdout[:MAX_QUERY_OUTPUT_BYTES]
                    truncated = True
                data = self._parse_output(stdout)
                row_cap = MAX_RESULT_ROWS if server_cap is None else min(server_cap, MAX_RESULT_ROWS)
                if isinstance(data, list) and len(data) > row_cap:
                    data = data[:row_cap]
                    truncated = True
                row_count = len(data) if isinstance(data, list) else 1
                return QueryResult(success=True, data=data, row_count=row_count, truncated=truncated)
            else:
                stderr = result.get("stderr", "")
                if "timeout" in stderr.lower() or "timed out" in stderr.lower():
                    error_msg = (
                        f"Query timed out after {timeout}s. "
                        f"Try: 1) filtering by filename, "
                        f"2) increasing the timeout parameter, "
                        f"3) using simpler queries before taint analysis."
                    )
                    logger.error(f"Query execution timed out after {timeout}s: {query[:100]}...")
                    return QueryResult(success=False, error=error_msg, error_code="TIMEOUT")
                logger.error(f"Query execution failed: {stderr}")
                code = "SERVER_UNAVAILABLE" if stderr.startswith(HTTP_ERROR_PREFIX) else "QUERY_ERROR"
                # Joern stderr / stack traces embed host paths — redact before returning.
                return QueryResult(success=False, error=sanitize_error_text(stderr), error_code=code)

        except Exception as e:
            logger.error(f"Error executing query via Joern client: {e}")
            return QueryResult(success=False, error=sanitize_error_text(str(e)), error_code="QUERY_ERROR")

    def _reactivate_bounded(self, codebase_hash: str, cpg_path: str) -> Optional[int]:
        """Reactivate a sleeping CPG, waiting at most REACTIVATION_WAIT_SECONDS.

        Returns the port, or None while the reload continues in the background with
        the codebase marked LOADING (a failed reload marks it SLEEPING again).

        Raises:
            Exception: the reload's own error when it fails within the wait.
        """
        outcome: Dict[str, Any] = {}

        def reload() -> None:
            try:
                outcome["port"] = self.joern_server_manager.reactivate(codebase_hash, cpg_path)
            except Exception as error:
                outcome["error"] = error
                self._mark(codebase_hash, SessionStatus.SLEEPING)

        self._mark(codebase_hash, SessionStatus.LOADING)
        worker = threading.Thread(target=reload, name=f"reactivate-{codebase_hash}", daemon=True)
        worker.start()
        worker.join(REACTIVATION_WAIT_SECONDS)
        if "error" in outcome:
            raise outcome["error"]
        return outcome.get("port")

    def _mark(self, codebase_hash: str, status: str) -> None:
        if self.codebase_tracker:
            self.codebase_tracker.update_codebase(codebase_hash, metadata={"status": status})

    @staticmethod
    def _compile_error(stdout: str) -> Optional[str]:
        """Return compiler diagnostics when Joern rejected the query, else None.

        A query that compiled and ran may print anything, including text that looks
        like a diagnostic, so output carrying a <codebadger_result> envelope is trusted.
        """
        if not stdout or "<codebadger_result>" in stdout:
            return None
        text = _ANSI_RE.sub("", stdout)
        match = _COMPILE_ERROR_RE.search(text)
        if not match:
            return None
        return f"Query failed to compile: {text[match.start():].strip()}"

    def _parse_output(self, output: str) -> Union[list, int, float, str]:
        """Parse Joern query output"""
        if not output or not output.strip():
            return []

        # Remove ANSI color codes
        ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
        output = ansi_escape.sub('', output)

        # A single value (count, first ID, one name) from a normalized raw query.
        scalar_match = re.search(
            re.escape(_SCALAR_OPEN) + r"\s*(.*?)\s*" + re.escape(_SCALAR_CLOSE), output, re.DOTALL)
        if scalar_match:
            try:
                values = json.loads(scalar_match.group(1))
                if isinstance(values, list) and len(values) == 1:
                    return values[0]
            except json.JSONDecodeError:
                pass

        # codebadger_result markers wrap text output from non-JSON queries
        marker_match = re.search(r'<codebadger_result>\s*(.*?)\s*</codebadger_result>', output, re.DOTALL)
        if marker_match:
            return [marker_match.group(1).strip()]

        # Extract JSON from Scala REPL output (wrapped in triple quotes)
        match = re.search(r'"""(\[.*?\]|\{.*?\})"""', output, re.DOTALL)
        if match:
            json_str = match.group(1)
            try:
                data = json.loads(json_str)
                if isinstance(data, dict):
                    return [data]
                elif isinstance(data, list):
                    return data
                else:
                    return [{"value": str(data)}]
            except json.JSONDecodeError:
                pass

        # A short JSON value prints on one line as a quoted REPL string
        # (`val res8: String = "[]"`); decode the string literal, then the JSON.
        single = re.search(r'(?:^|\n)val \w+: String = ("[^\n]*")\s*$', output.strip())
        if single:
            try:
                data = json.loads(json.loads(single.group(1)))
                if isinstance(data, dict):
                    return [data]
                if isinstance(data, list):
                    return data
            except (json.JSONDecodeError, TypeError):
                pass

        # Try direct JSON parsing
        try:
            data = json.loads(output)
            if isinstance(data, dict):
                return [data]
            elif isinstance(data, list):
                return data
            else:
                return [{"value": str(data)}]
        except json.JSONDecodeError:
            # Not JSON: return a numeric primitive if it parses, else plain text.
            s = output.strip()
            try:
                return int(s)
            except Exception:
                pass
            try:
                return float(s)
            except Exception:
                pass
            return s
