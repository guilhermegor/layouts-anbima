"""Offline tests for the ANBIMA XSD drift check and its re-pin companion.

The downloader is injected everywhere, so nothing here touches the network (the conftest blocks
sockets). The registry test reads the real ``oracles.yaml`` against the real vendored files.
"""

import importlib.util
import io
import itertools
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import Mock
import zipfile

import pytest


_ROOT = Path(__file__).resolve().parents[2]
_XSD_ROOT = _ROOT / "tests" / "fixtures" / "xsd"
_URL = "https://example.invalid/pack.zip"
_ENTRY = {"file": "a.xsd", "url": _URL, "member": "a.xsd", "pinned": "2026-01-01"}


def _load(str_name: str) -> ModuleType:
    """Load a ``bin/`` script by path (``bin/`` is not a package).

    Parameters
    ----------
    str_name : str
        Module stem under ``bin/``.

    Returns
    -------
    ModuleType
        The imported module.
    """
    path_script = _ROOT / "bin" / f"{str_name}.py"
    cls_spec = importlib.util.spec_from_file_location(str_name, path_script)
    cls_module = importlib.util.module_from_spec(cls_spec)
    sys.modules[str_name] = cls_module
    cls_spec.loader.exec_module(cls_module)
    return cls_module


drift = _load("check_contract_drift")
pin = _load("pin_contract_oracle")


def _zip(dict_members: dict[str, bytes]) -> bytes:
    """Build an in-memory ZIP.

    Parameters
    ----------
    dict_members : dict
        Member name to content.

    Returns
    -------
    bytes
        The archive.
    """
    cls_buffer = io.BytesIO()
    with zipfile.ZipFile(cls_buffer, "w") as cls_zip:
        list(itertools.starmap(cls_zip.writestr, dict_members.items()))
    return cls_buffer.getvalue()


def _report(
    tmp_path: Path, *, bytes_vendored: bytes, bytes_published: bytes
) -> tuple[str, list[str], list[str]]:
    """Run ``build_report`` for one entry against an injected downloader.

    Parameters
    ----------
    tmp_path : pathlib.Path
        Folder that holds the vendored copy.
    bytes_vendored : bytes
        Content of the vendored ``a.xsd``.
    bytes_published : bytes
        Content ``a.xsd`` has inside the downloaded ZIP.

    Returns
    -------
    tuple
        What ``build_report`` returns.
    """
    (tmp_path / "a.xsd").write_bytes(bytes_vendored)
    bytes_zip = _zip({"a.xsd": bytes_published})
    return drift.build_report([_ENTRY], path_root=tmp_path, fn_download=lambda str_url: bytes_zip)


def _fail(str_url: str) -> bytes:
    """Fail like a source that is down.

    Parameters
    ----------
    str_url : str
        Ignored.

    Raises
    ------
    OSError
        Always.
    """
    raise OSError(f"cannot reach {str_url}")


def test_parse_registry_reads_entries_and_null() -> None:
    """Entries keep their keys, ``null`` becomes None and the comments are ignored."""
    str_text = "# top\noracles:\n  - file: a.xsd\n    url: null  # todo\n    pinned: 2026-12-14\n"
    assert drift.parse_registry(str_text) == [
        {"file": "a.xsd", "url": None, "pinned": "2026-12-14"}
    ]


def test_normalise_ignores_line_endings_and_trailing_whitespace() -> None:
    """CRLF, trailing spaces and trailing blank lines do not count as a change."""
    assert drift.normalise(b"<a> \r\n<b/>\r\n\r\n") == drift.normalise(b"<a>\n<b/>")


def test_normalise_keeps_a_changed_line() -> None:
    """A real content change survives normalisation."""
    assert drift.normalise(b"<a/>") != drift.normalise(b"<b/>")


def test_extract_member_steps_into_a_nested_archive_with_a_wildcard() -> None:
    """``!`` enters the inner archive and ``*`` survives a version bump in its name."""
    bytes_outer = _zip({"libs/Galgo-9.9.9.jar": _zip({"x/a.xsd": b"<a/>"})})
    assert drift.extract_member(bytes_outer, str_member="libs/Galgo-*.jar!x/a.xsd") == b"<a/>"


def test_extract_member_missing_entry_raises() -> None:
    """A member that is not in the archive is an error, not an empty file."""
    with pytest.raises(FileNotFoundError):
        drift.extract_member(_zip({"a.xsd": b"<a/>"}), str_member="b.xsd")


def test_download_refuses_a_non_https_url() -> None:
    """Plain http would let anyone on the path rewrite the schema being compared."""
    with pytest.raises(ValueError):  # noqa: PT011 -- the only error this guard raises
        drift.download("http://example.invalid/a.zip")


def test_build_report_is_empty_when_nothing_changed(tmp_path: Path) -> None:
    """A published copy that differs only by whitespace is not drift."""
    tuple_result = _report(tmp_path, bytes_vendored=b"<a/>\n", bytes_published=b"<a/>  \r\n")
    assert tuple_result == ("", [], [])


@pytest.mark.parametrize("str_needle", ["### `a.xsd`", "+<b/>"])
def test_build_report_names_the_file_and_shows_the_diff_on_drift(
    tmp_path: Path, *, str_needle: str
) -> None:
    """A changed schema is reported with its file name and the changed line.

    Parameters
    ----------
    tmp_path : pathlib.Path
        Folder that holds the vendored copy.
    str_needle : str
        Text the report must contain.
    """
    str_report = _report(tmp_path, bytes_vendored=b"<a/>\n", bytes_published=b"<b/>\n")[0]
    assert str_needle in str_report


def test_build_report_marks_an_unreachable_source_as_skipped_not_drift(tmp_path: Path) -> None:
    """A fetch failure yields an empty report and a skipped entry, never a finding."""
    (tmp_path / "a.xsd").write_bytes(b"<a/>\n")
    tuple_result = drift.build_report([_ENTRY], path_root=tmp_path, fn_download=_fail)
    assert (tuple_result[0], tuple_result[2]) == ("", ["a.xsd"])


def test_build_report_skips_an_entry_without_a_url(tmp_path: Path) -> None:
    """``url: null`` is skipped with a note instead of being fetched."""
    dict_entry = {"file": "a.xsd", "url": None, "todo": "find it"}
    (tmp_path / "a.xsd").write_bytes(b"<a/>\n")
    tuple_result = drift.build_report([dict_entry], path_root=tmp_path, fn_download=_fail)
    assert tuple_result[2] == ["a.xsd"]


def test_build_report_downloads_each_url_once(tmp_path: Path) -> None:
    """Five entries sharing one 37 MB archive must not download it five times."""
    fn_download = Mock(
        spec=drift.download, return_value=_zip({"a.xsd": b"<a/>", "b.xsd": b"<a/>"})
    )
    (tmp_path / "a.xsd").write_bytes(b"<a/>")
    (tmp_path / "b.xsd").write_bytes(b"<a/>")
    list_entries = [_ENTRY, {**_ENTRY, "file": "b.xsd", "member": "b.xsd"}]
    drift.build_report(list_entries, path_root=tmp_path, fn_download=fn_download)
    assert fn_download.call_count == 1


def test_build_report_flags_a_vendored_xsd_missing_from_the_registry(tmp_path: Path) -> None:
    """A new XSD dropped into the folder without a registry entry is reported."""
    (tmp_path / "new.xsd").write_bytes(b"<a/>")
    str_report = drift.build_report([], path_root=tmp_path, fn_download=_fail)[0]
    assert "### `new.xsd`" in str_report


def test_main_exits_zero_and_writes_the_report_on_drift(tmp_path: Path) -> None:
    """Drift is reported through the file; the exit code stays 0."""
    path_registry = tmp_path / "oracles.yaml"
    path_report = tmp_path / "report.md"
    path_registry.write_text(
        f"oracles:\n  - file: a.xsd\n    url: {_URL}\n    member: a.xsd\n", encoding="utf-8"
    )
    (tmp_path / "a.xsd").write_bytes(b"<a/>\n")
    bytes_zip = _zip({"a.xsd": b"<b/>"})
    int_code = drift.main(
        fn_download=lambda str_url: bytes_zip, path_registry=path_registry, path_report=path_report
    )
    assert (int_code, "+<b/>" in path_report.read_text(encoding="utf-8")) == (0, True)


def test_main_exits_zero_with_an_empty_report_when_the_source_is_down(tmp_path: Path) -> None:
    """An outage is not drift: exit 0 and an empty report."""
    path_registry = tmp_path / "oracles.yaml"
    path_report = tmp_path / "report.md"
    path_registry.write_text(f"oracles:\n  - file: a.xsd\n    url: {_URL}\n", encoding="utf-8")
    int_code = drift.main(fn_download=_fail, path_registry=path_registry, path_report=path_report)
    assert (int_code, path_report.read_text(encoding="utf-8")) == (0, "")


def test_main_exits_zero_without_a_registry(tmp_path: Path) -> None:
    """A missing registry file is reported on stdout, never raised."""
    int_code = drift.main(
        path_registry=tmp_path / "missing.yaml", path_report=tmp_path / "report.md"
    )
    assert int_code == 0


def test_registry_lists_every_vendored_xsd() -> None:
    """The real registry covers every XSD under ``tests/fixtures/xsd/`` and nothing else."""
    list_entries = drift.parse_registry((_XSD_ROOT / "oracles.yaml").read_text(encoding="utf-8"))
    set_registered = {dict_entry["file"] for dict_entry in list_entries}
    set_vendored = {p.relative_to(_XSD_ROOT).as_posix() for p in _XSD_ROOT.rglob("*.xsd")}
    assert set_registered == set_vendored


def test_registry_urls_are_https_or_explained() -> None:
    """Every entry has an https URL, or ``null`` with a ``todo:`` note saying why."""
    list_entries = drift.parse_registry((_XSD_ROOT / "oracles.yaml").read_text(encoding="utf-8"))
    list_bad = [
        e["file"]
        for e in list_entries
        if not (
            str(e.get("url")).startswith("https://") or (e.get("url") is None and e.get("todo"))
        )
    ]
    assert list_bad == []


def test_set_pinned_date_changes_only_the_named_entry() -> None:
    """Re-pinning one file leaves the other entry's date alone."""
    str_text = (
        "oracles:\n  - file: a.xsd\n    url: u\n    pinned: 2026-01-01\n"
        "  - file: b.xsd\n    url: u\n    pinned: 2026-01-01\n"
    )
    str_new = pin.set_pinned_date(str_text, str_file="b.xsd", str_date="2026-12-14")
    assert str_new == str_text.replace(
        "b.xsd\n    url: u\n    pinned: 2026-01-01", "b.xsd\n    url: u\n    pinned: 2026-12-14"
    )


def test_parse_registry_ignores_keys_before_the_first_entry() -> None:
    """A stray top-level key must not crash the always-exit-0 reporter."""
    assert drift.parse_registry("version: 1\noracles:\n  - file: a.xsd\n") == [{"file": "a.xsd"}]


def test_redirect_to_http_is_refused() -> None:
    """An https URL that redirects to http must not be followed."""
    handler = drift._HttpsOnlyRedirect()
    with pytest.raises(ValueError):  # noqa: PT011 -- the only error this guard raises
        handler.redirect_request(Mock(), None, 302, "Found", {}, "http://example.invalid/a.zip")


def test_main_survives_non_utf8_drift(tmp_path: Path) -> None:
    """A Latin-1 line in the diff must reach the report, not crash the write."""
    path_registry = tmp_path / "oracles.yaml"
    path_report = tmp_path / "report.md"
    path_registry.write_text(
        f"oracles:\n  - file: a.xsd\n    url: {_URL}\n    member: a.xsd\n", encoding="utf-8"
    )
    (tmp_path / "a.xsd").write_bytes(b"<a/>\n")
    bytes_zip = _zip({"a.xsd": b"<a>\xe7</a>"})
    int_code = drift.main(
        fn_download=lambda str_url: bytes_zip, path_registry=path_registry, path_report=path_report
    )
    assert (int_code, "<a>" in path_report.read_text(encoding="utf-8")) == (0, True)


def test_main_turns_an_unexpected_crash_into_the_report(tmp_path: Path) -> None:
    """An error outside the download guard still exits 0 and opens an issue."""
    path_registry = tmp_path / "oracles.yaml"
    path_report = tmp_path / "report.md"
    path_registry.write_text(
        f"oracles:\n  - file: a.xsd\n    url: {_URL}\n    member: a.xsd\n", encoding="utf-8"
    )
    (tmp_path / "a.xsd").mkdir()
    int_code = drift.main(
        fn_download=lambda str_url: _zip({"a.xsd": b"<a/>"}),
        path_registry=path_registry,
        path_report=path_report,
    )
    assert (int_code, "crashed" in path_report.read_text(encoding="utf-8")) == (0, True)


def test_set_pinned_date_refuses_a_missing_pinned_line() -> None:
    """A no-op date update must fail loudly, not print 'pinned'."""
    with pytest.raises(ValueError):  # noqa: PT011 -- the only error this guard raises
        pin.set_pinned_date(
            "oracles:\n  - file: a.xsd\n    url: u\n", str_file="a.xsd", str_date="x"
        )


def _section(str_name: str, *, int_lines: int = 0) -> str:
    """Return a report section shaped like ``check_entry``'s, with a fenced diff."""
    str_body = "\n".join("+x" * 20 for _ in range(int_lines))
    return f"### `{str_name}`\n\n````diff\n{str_body}\n````"


def test_truncate_report_keeps_a_report_at_the_cap_and_cuts_one_char_over() -> None:
    """The boundary is inclusive: exactly the cap is unchanged, one more is cut."""
    str_at_cap = "x" * drift._MAX_REPORT_CHARS
    str_over = "x" * (drift._MAX_REPORT_CHARS + 1)
    tuple_checks = (
        drift.truncate_report(str_at_cap) == str_at_cap,
        len(drift.truncate_report(str_over)) <= drift._MAX_REPORT_CHARS,
        drift.truncate_report(str_over) != str_over,
    )
    assert tuple_checks == (True, True, True)


def test_truncate_report_cuts_at_a_section_boundary_and_names_the_omitted_files() -> None:
    """No fence is left open, and a reader can see which contracts were dropped."""
    list_sections = [_section(f"f{n}.xsd", int_lines=40) for n in range(40)]
    str_out = drift.truncate_report("\n\n".join(list_sections))
    str_head, _, str_tail = str_out.partition("\n\n_... report truncated")
    tuple_checks = (
        len(str_out) <= drift._MAX_REPORT_CHARS,
        str_head.count("````") % 2,
        str_head.endswith("````"),
        "`f39.xsd`" in str_tail,
        "`f0.xsd`" in str_head,
    )
    assert tuple_checks == (True, 0, True, True, True)


def test_truncate_report_names_the_section_a_hard_cut_splits() -> None:
    """A section cut mid-diff is named, so no contract looks complete when it is not."""
    str_out = drift.truncate_report(_section("big.xsd", int_lines=5_000))
    assert "Truncated: `big.xsd`" in str_out


def test_truncate_report_caps_the_named_omissions_and_counts_the_rest() -> None:
    """Past ten omitted sections the notice names ten and counts the remainder."""
    list_sections = [_section(f"f{n}.xsd", int_lines=25) for n in range(100)]
    str_out = drift.truncate_report("\n\n".join(list_sections))
    assert (str_out.count(".xsd`,") + 1, " more._" in str_out) == (10, True)


def test_truncate_report_closes_the_fence_when_one_section_alone_is_too_big() -> None:
    """A single oversized section is hard-cut, but its fence is still closed."""
    str_out = drift.truncate_report(_section("big.xsd", int_lines=5_000))
    tuple_checks = (len(str_out) <= drift._MAX_REPORT_CHARS, str_out.count("````") % 2)
    assert tuple_checks == (True, 0)


def test_truncate_report_counts_characters_not_bytes() -> None:
    """GitHub's limit is in characters, so accented text is not cut early."""
    str_accented = "ã" * drift._MAX_REPORT_CHARS
    assert drift.truncate_report(str_accented) == str_accented


def test_main_truncates_an_oversized_report_with_a_visible_notice(
    tmp_path: Path, *, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A report past GitHub's body cap is cut to the limit and says so."""
    str_huge = "x" * (drift._MAX_REPORT_CHARS * 2)
    monkeypatch.setattr(drift, "build_report", lambda *args, **kwargs: (str_huge, [], []))
    path_registry = tmp_path / "oracles.yaml"
    path_report = tmp_path / "report.md"
    path_registry.write_text(f"oracles:\n  - file: a.xsd\n    url: {_URL}\n", encoding="utf-8")
    drift.main(fn_download=_fail, path_registry=path_registry, path_report=path_report)
    str_written = path_report.read_text(encoding="utf-8")
    tuple_checks = (
        len(str_written) <= drift._MAX_REPORT_CHARS,
        "report truncated" in str_written,
    )
    assert tuple_checks == (True, True)


def test_main_leaves_a_report_under_the_limit_unchanged(
    tmp_path: Path, *, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A report under the cap is written byte for byte."""
    str_small = "### `a.xsd`\n\n+<b/>"
    monkeypatch.setattr(drift, "build_report", lambda *args, **kwargs: (str_small, [], []))
    path_registry = tmp_path / "oracles.yaml"
    path_report = tmp_path / "report.md"
    path_registry.write_text(f"oracles:\n  - file: a.xsd\n    url: {_URL}\n", encoding="utf-8")
    drift.main(fn_download=_fail, path_registry=path_registry, path_report=path_report)
    assert path_report.read_text(encoding="utf-8") == str_small
