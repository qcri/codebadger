"""Unit tests for the shared tool helpers (src/tools/_common.py)."""

import types

import pytest

from src.exceptions import ValidationError
from src.tools._common import require_cpg, unwrap_result, is_error_output, parse_location, query_failure_hint, ERROR_PREFIXES


def _services(info):
    return {"codebase_tracker": types.SimpleNamespace(get_codebase=lambda h: info)}


def test_require_cpg_returns_info_when_ready():
    info = types.SimpleNamespace(cpg_path="/p/cpg.bin")
    assert require_cpg(_services(info), "a" * 16) is info


def test_require_cpg_raises_when_missing():
    with pytest.raises(ValidationError, match="CPG not found"):
        require_cpg(_services(None), "a" * 16)


def test_require_cpg_raises_when_no_cpg_path():
    info = types.SimpleNamespace(cpg_path=None)
    with pytest.raises(ValidationError, match="CPG not found"):
        require_cpg(_services(info), "a" * 16)


def test_require_cpg_rejects_bad_hash():
    with pytest.raises(ValidationError):
        require_cpg(_services(None), "not-a-valid-hash!!")


class _Result:
    def __init__(self, success, data=None, error=None, error_code=None):
        self.success, self.data, self.error, self.error_code = success, data, error, error_code


def test_unwrap_result_failure_raises_the_executor_code():
    import pytest
    from fastmcp.exceptions import ToolError

    with pytest.raises(ToolError, match=r"^TIMEOUT: Query timed out"):
        unwrap_result(_Result(False, error="Query timed out after 30s", error_code="TIMEOUT"))
    with pytest.raises(ToolError, match=r"^QUERY_ERROR: boom in <path>/cpg.bin"):
        unwrap_result(_Result(False, error="boom in /srv/private/cpg.bin"))


def test_unwrap_result_string_data_stripped():
    assert unwrap_result(_Result(True, data="  hi  ")) == "hi"


def test_unwrap_result_list_first_element():
    assert unwrap_result(_Result(True, data=["  x  ", "y"])) == "x"


def test_unwrap_result_unexpected_format():
    out = unwrap_result(_Result(True, data={"k": 1}))
    assert "unexpected format" in out


@pytest.mark.parametrize("prefix", ERROR_PREFIXES)
def test_is_error_output_detects_each_prefix(prefix):
    assert is_error_output(f"{prefix} something went wrong")


def test_is_error_output_false_for_normal_output():
    assert not is_error_output("<codebadger_result>\nFound 3 issues\n</codebadger_result>")
    assert not is_error_output("")
    assert not is_error_output(None)


def test_failures_never_reach_the_cache_as_text():
    # A failed query raises before rendering, so no error text can be cached.
    import pytest
    from fastmcp.exceptions import ToolError

    with pytest.raises(ToolError):
        unwrap_result(_Result(False, error="boom"))
    assert is_error_output("Error: legacy text") is True


def test_hints_name_status_tools_only_when_build_tools_are_enabled(monkeypatch):
    monkeypatch.setenv("CODEBADGER_DISABLED_TOOL_TAGS", "build,admin")

    with pytest.raises(ValidationError) as missing:
        require_cpg(_services(None), "a" * 16)

    assert "generate_cpg" not in str(missing.value)
    assert "get_cpg_status" not in query_failure_hint()
    monkeypatch.delenv("CODEBADGER_DISABLED_TOOL_TAGS")
    assert "get_cpg_status" in query_failure_hint()


@pytest.mark.parametrize(
    ("location", "parsed"),
    [
        ("src/a.c:12", ("src/a.c", 12, -1, "")),
        ("src/a.c:12:7", ("src/a.c", 12, 7, "")),
        ("ssl/sslxprint.c:104:sprintf", ("ssl/sslxprint.c", 104, -1, "sprintf")),
    ],
)
def test_parse_location_accepts_every_documented_form(location, parsed):
    loc = parse_location(location)
    assert (loc.file, loc.line, loc.column, loc.name) == parsed


@pytest.mark.parametrize("location", ["a.c", "a.c:x", ":3", "a.c:0", "a.c:3:4:5"])
def test_parse_location_rejects_other_forms(location):
    with pytest.raises(ValidationError, match="file:line:name"):
        parse_location(location)
