"""Weekly, non-gating drift check: does each vendored ANBIMA XSD still match the published one.

The contract this package can fall out of date with is the set of XSDs ANBIMA publishes, vendored
in ``tests/fixtures/xsd/``. A vendored copy proves the readers and writers matched the schema the
day it was pinned; only re-downloading it catches ANBIMA changing it afterwards.

This script re-downloads every file listed in ``tests/fixtures/xsd/oracles.yaml``, compares it with
the vendored copy and writes ``contract_drift_report.md`` (empty when nothing changed). It **always
exits 0**: a network test contradicts the socket-blocking ``conftest``, and "ANBIMA is down" and
"our schema is stale" look the same as a failed check. The scheduled ``contract-drift.yml``
workflow turns a non-empty report into an issue, never into a red check, and it never runs on PR
or push CI.

A source that could not be fetched is **not drift**: it is logged and counted as skipped, so an
empty report is never mistaken for an all-clear.

The registry is read without PyYAML (the workflow installs nothing), so keep it to the flat
``- key: value`` shape documented in ``oracles.yaml``.
"""

from collections.abc import Callable
import difflib
import fnmatch
import io
import pathlib
import re
import sys
import urllib.request
import zipfile


_XSD_ROOT = pathlib.Path("tests/fixtures/xsd")
_REGISTRY_PATH = _XSD_ROOT / "oracles.yaml"
_REPORT_PATH = pathlib.Path("contract_drift_report.md")
_TIMEOUT_SECONDS = 120
_MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024
_MAX_MEMBER_BYTES = 10 * 1024 * 1024
_MAX_DIFF_LINES = 40
_MAX_REPORT_CHARS = 60_000
_NOTICE_RESERVE = 2_000
_MAX_NAMED_OMISSIONS = 10

Downloader = Callable[[str], bytes]


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse a redirect that leaves HTTPS, so the HTTPS-only rule survives a 3xx."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN202, PLR0913, PLR0917
        """Return the redirected request, or raise if ``newurl`` is not HTTPS."""
        if not newurl.startswith("https://"):
            raise ValueError(f"refusing redirect to non-https URL: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HttpsOnlyRedirect)


def parse_registry(str_text: str) -> list[dict[str, str | None]]:
    """Parse the flat ``oracles:`` list of ``oracles.yaml`` into one dict per entry.

    Parameters
    ----------
    str_text : str
        The registry file's text.

    Returns
    -------
    list of dict
        One ``{key: value}`` mapping per ``- key: value`` entry; ``null`` becomes ``None``.
    """
    list_entries: list[dict[str, str | None]] = []
    for str_raw in str_text.splitlines():
        str_line = str_raw.split(" #")[0].rstrip()
        if not str_line.strip() or str_line.lstrip().startswith("#") or str_line == "oracles:":
            continue
        str_item = str_line.strip()
        if str_item.startswith("- "):
            list_entries.append({})
            str_item = str_item[2:]
        if not list_entries:
            continue
        str_key, _, str_value = str_item.partition(": ")
        str_value = str_value.strip().strip("\"'")
        list_entries[-1][str_key.strip()] = None if str_value == "null" else str_value
    return list_entries


def normalise(bytes_xsd: bytes) -> list[str]:
    """Return the lines of an XSD with line endings, trailing whitespace and a BOM ignored.

    Parameters
    ----------
    bytes_xsd : bytes
        The raw file.

    Returns
    -------
    list of str
        The text lines, each right-stripped, without trailing blank lines.
    """
    list_lines = [
        ln.rstrip() for ln in bytes_xsd.decode("utf-8-sig", errors="surrogateescape").splitlines()
    ]
    while list_lines and not list_lines[-1]:
        list_lines.pop()
    return list_lines


def download(str_url: str) -> bytes:
    """Download a URL over HTTPS, refusing anything larger than the size cap.

    Parameters
    ----------
    str_url : str
        An ``https://`` URL.

    Returns
    -------
    bytes
        The response body.

    Raises
    ------
    ValueError
        If the URL is not HTTPS or the body exceeds the cap.
    """
    if not str_url.startswith("https://"):
        raise ValueError(f"refusing non-https URL: {str_url}")
    cls_request = urllib.request.Request(  # noqa: S310 -- https checked above
        str_url, headers={"User-Agent": "layouts-anbima-contract-drift"}
    )
    with _OPENER.open(cls_request, timeout=_TIMEOUT_SECONDS) as cls_response:
        bytes_body = cls_response.read(_MAX_DOWNLOAD_BYTES + 1)
    if len(bytes_body) > _MAX_DOWNLOAD_BYTES:
        raise ValueError(f"{str_url} is larger than {_MAX_DOWNLOAD_BYTES} bytes")
    return bytes_body


def extract_member(bytes_archive: bytes, *, str_member: str) -> bytes:
    """Return a file from a ZIP, stepping into nested archives at each ``!``.

    Parameters
    ----------
    bytes_archive : bytes
        The outer ZIP (or JAR).
    str_member : str
        ``name`` or ``name!inner-name``; each segment may use ``*`` wildcards and the first
        archive entry matching it (in sorted order) is taken.

    Returns
    -------
    bytes
        The extracted file.

    Raises
    ------
    FileNotFoundError
        If a segment matches nothing in its archive.
    ValueError
        If the extracted file is larger than the size cap.
    """
    bytes_current = bytes_archive
    for str_segment in str_member.split("!"):
        with zipfile.ZipFile(io.BytesIO(bytes_current)) as cls_zip:
            list_hits = sorted(
                n for n in cls_zip.namelist() if fnmatch.fnmatchcase(n, str_segment)
            )
            if not list_hits:
                raise FileNotFoundError(f"no entry matching {str_segment!r} in the archive")
            if cls_zip.getinfo(list_hits[0]).file_size > _MAX_MEMBER_BYTES:
                raise ValueError(f"{list_hits[0]} is larger than {_MAX_MEMBER_BYTES} bytes")
            bytes_current = cls_zip.read(list_hits[0])
    return bytes_current


def fetch_upstream(dict_entry: dict[str, str | None], *, fn_download: Downloader) -> bytes:
    """Return the published XSD for one registry entry.

    Parameters
    ----------
    dict_entry : dict
        A registry entry with ``url`` and optionally ``member``.
    fn_download : Callable
        The downloader, ``url -> bytes`` (injected so tests stay offline).

    Returns
    -------
    bytes
        The published XSD.
    """
    bytes_body = fn_download(str(dict_entry["url"]))
    str_member = dict_entry.get("member")
    return extract_member(bytes_body, str_member=str_member) if str_member else bytes_body


def diff_lines(list_vendored: list[str], *, list_upstream: list[str]) -> list[str]:
    """Return the unified diff of two normalised XSDs (vendored to upstream).

    Parameters
    ----------
    list_vendored : list of str
        The vendored copy's lines.
    list_upstream : list of str
        The published copy's lines.

    Returns
    -------
    list of str
        Unified-diff lines; empty when the two are equal.
    """
    return list(
        difflib.unified_diff(
            list_vendored, list_upstream, "vendored", "published", lineterm="", n=1
        )
    )


def section_for_entry(
    dict_entry: dict[str, str | None],
    *,
    path_root: pathlib.Path,
    bytes_upstream: bytes,
) -> str:
    """Return the report section for one entry, or ``""`` when it still matches.

    Parameters
    ----------
    dict_entry : dict
        A registry entry.
    path_root : pathlib.Path
        The folder holding the vendored copies.
    bytes_upstream : bytes
        The freshly published XSD.

    Returns
    -------
    str
        A Markdown section naming the file and showing the start of the diff.
    """
    str_file = str(dict_entry["file"])
    path_vendored = path_root / str_file
    if not path_vendored.exists():
        return f"### `{str_file}`\n\nThe vendored copy is missing; the published one exists."
    list_diff = diff_lines(
        normalise(path_vendored.read_bytes()), list_upstream=normalise(bytes_upstream)
    )
    if not list_diff:
        return ""
    list_shown = list_diff[:_MAX_DIFF_LINES]
    str_more = (
        f"\n... {len(list_diff) - _MAX_DIFF_LINES} more diff lines"
        if len(list_diff) > _MAX_DIFF_LINES
        else ""
    )
    str_changes = sum(1 for ln in list_diff if ln[:1] in "+-" and ln[:3] not in {"+++", "---"})
    return (
        f"### `{str_file}`\n\n"
        f"Published copy differs from the vendored one ({str_changes} changed lines).\n\n"
        f"- source: {dict_entry['url']}\n"
        f"- member: `{dict_entry.get('member')}`\n"
        f"- pinned: {dict_entry.get('pinned')}\n\n"
        "````diff\n" + "\n".join(list_shown) + str_more + "\n````"
    )


def unregistered_files(
    list_entries: list[dict[str, str | None]], *, path_root: pathlib.Path
) -> list[str]:
    """List the XSDs under ``path_root`` that no registry entry covers.

    Parameters
    ----------
    list_entries : list of dict
        The parsed registry.
    path_root : pathlib.Path
        The folder holding the vendored copies.

    Returns
    -------
    list of str
        Sorted paths relative to ``path_root``.
    """
    set_known = {str(dict_entry.get("file")) for dict_entry in list_entries}
    set_found = {p.relative_to(path_root).as_posix() for p in path_root.rglob("*.xsd")}
    return sorted(set_found - set_known)


def caching_downloader(fn_download: Downloader) -> Downloader:
    """Wrap a downloader so each URL is fetched once, failures included.

    Parameters
    ----------
    fn_download : Callable
        The downloader, ``url -> bytes``.

    Returns
    -------
    Callable
        A downloader that replays the first outcome (bytes or the exception) for a repeat URL.
    """
    dict_cache: dict[str, bytes | Exception] = {}

    def cached(str_url: str) -> bytes:
        if str_url not in dict_cache:
            try:
                dict_cache[str_url] = fn_download(str_url)
            except Exception as cls_err:  # noqa: BLE001 -- a failed fetch is a note, never a crash
                dict_cache[str_url] = cls_err
        bytes_or_err = dict_cache[str_url]
        if isinstance(bytes_or_err, Exception):
            raise bytes_or_err
        return bytes_or_err

    return cached


def check_entry(
    dict_entry: dict[str, str | None], *, path_root: pathlib.Path, fn_download: Downloader
) -> tuple[str, str]:
    """Check one registry entry.

    Parameters
    ----------
    dict_entry : dict
        A registry entry.
    path_root : pathlib.Path
        The folder holding the vendored copies.
    fn_download : Callable
        The downloader, ``url -> bytes``.

    Returns
    -------
    tuple of (str, str)
        ``(section, note)``: the report section (``""`` when it matches), and a log-only note
        that is non-empty exactly when the entry could **not** be checked (no URL, or a failed
        fetch -- not drift either, because the source may be down).
    """
    str_file = str(dict_entry.get("file"))
    if not dict_entry.get("url"):
        return "", f"{str_file}: no url registered ({dict_entry.get('todo')})"
    try:
        bytes_upstream = fetch_upstream(dict_entry, fn_download=fn_download)
    except Exception as cls_err:  # noqa: BLE001 -- see the docstring
        return "", f"{str_file}: {type(cls_err).__name__}: {cls_err} (NOT checked)"
    str_section = section_for_entry(dict_entry, path_root=path_root, bytes_upstream=bytes_upstream)
    return str_section, ""


def build_report(
    list_entries: list[dict[str, str | None]],
    *,
    path_root: pathlib.Path,
    fn_download: Downloader,
) -> tuple[str, list[str], list[str]]:
    """Compare every registered XSD with its published copy.

    Each distinct archive URL is downloaded once, however many entries use it.

    Parameters
    ----------
    list_entries : list of dict
        The parsed registry.
    path_root : pathlib.Path
        The folder holding the vendored copies.
    fn_download : Callable
        The downloader, ``url -> bytes``.

    Returns
    -------
    tuple of (str, list of str, list of str)
        The Markdown report (``""`` when nothing drifted and nothing is unregistered), the
        log-only notes, and the files that could **not** be checked. The last one keeps an
        empty report from being read as an all-clear.
    """
    fn_cached = caching_downloader(fn_download)
    list_sections: list[str] = []
    list_notes: list[str] = []
    list_skipped: list[str] = []
    for dict_entry in list_entries:
        str_section, str_note = check_entry(dict_entry, path_root=path_root, fn_download=fn_cached)
        if str_note:
            list_notes.append(str_note)
            list_skipped.append(str(dict_entry.get("file")))
        if str_section:
            list_sections.append(str_section)
    for str_file in unregistered_files(list_entries, path_root=path_root):
        list_sections.append(
            f"### `{str_file}`\n\n➕ vendored XSD with no entry in `oracles.yaml`."
        )
    return "\n\n".join(list_sections), list_notes, list_skipped


def truncate_report(str_report: str) -> str:
    """Cut a report to ``_MAX_REPORT_CHARS`` at a section boundary, naming what was dropped.

    GitHub rejects an issue or comment body over 65,536 characters (not bytes), so the cap
    sits below it. Cutting between ``### `` sections keeps every diff fence closed; a single
    section too big on its own is hard-cut and its fence closed by hand.

    Parameters
    ----------
    str_report : str
        The full Markdown report.

    Returns
    -------
    str
        The report unchanged when it fits, else a prefix plus a notice naming the omitted
        sections, within the cap.
    """
    if len(str_report) <= _MAX_REPORT_CHARS:
        return str_report
    int_limit = _MAX_REPORT_CHARS - _NOTICE_RESERVE
    int_cut = str_report.rfind("\n\n### ", 0, int_limit)
    str_split = ""
    if int_cut <= 0:
        int_cut = int_limit
        list_heads = re.findall(r"^### (.+)$", str_report[:int_cut], flags=re.MULTILINE)
        str_split = f" Truncated: {list_heads[-1]}." if list_heads else ""
    str_kept = str_report[:int_cut]
    if str_kept.count("````") % 2:
        str_kept += "\n````"
    list_omitted = re.findall(r"^### (.+)$", str_report[int_cut:], flags=re.MULTILINE)
    str_named = ", ".join(list_omitted[:_MAX_NAMED_OMISSIONS])
    if len(list_omitted) > _MAX_NAMED_OMISSIONS:
        str_named += f" and {len(list_omitted) - _MAX_NAMED_OMISSIONS} more"
    str_omitted = f" Omitted: {str_named}." if str_named else ""
    str_notice = "report truncated to fit GitHub's issue body limit."
    return f"{str_kept}\n\n_... {str_notice}{str_split}{str_omitted}_"


def main(
    *,
    fn_download: Downloader = download,
    path_registry: pathlib.Path = _REGISTRY_PATH,
    path_report: pathlib.Path = _REPORT_PATH,
) -> int:
    """Run the drift check and write the report. Always returns 0 (reporter, never a gate).

    Parameters
    ----------
    fn_download : Callable
        The downloader, ``url -> bytes``.
    path_registry : pathlib.Path
        The registry file.
    path_report : pathlib.Path
        Where the Markdown report is written.

    Returns
    -------
    int
        Always 0: drift is reported through the written file, never through the exit code.
    """
    if not path_registry.exists():
        path_report.write_text("", encoding="utf-8")
        print(f"No registry at {path_registry} -- nothing to check.")
        return 0
    list_entries = parse_registry(path_registry.read_text(encoding="utf-8"))
    try:
        str_report, list_notes, list_skipped = build_report(
            list_entries, path_root=path_registry.parent, fn_download=fn_download
        )
    except Exception as cls_err:  # noqa: BLE001
        str_report = f"### The drift check itself crashed\n\n`{type(cls_err).__name__}: {cls_err}`"
        list_notes, list_skipped = [], []
    str_report = truncate_report(str_report.encode("utf-8", "replace").decode("utf-8"))
    path_report.write_text(str_report, encoding="utf-8")
    for str_note in list_notes:
        print(f"note: {str_note}")
    if str_report:
        print("Contract drift detected:\n")
        print(str_report)
    if list_skipped:
        str_level = "error" if len(list_skipped) == len(list_entries) else "warning"
        print(
            f"::{str_level}::SKIPPED: {len(list_skipped)} of {len(list_entries)} file(s) "
            "could not be checked "
            f"-- {', '.join(sorted(list_skipped))}. This run proves nothing about them."
        )
    elif not str_report:
        print("No contract drift -- every vendored XSD matches its published copy.")
    return 0


if __name__ == "__main__":
    for cls_stream in (sys.stdout, sys.stderr):
        if hasattr(cls_stream, "reconfigure"):
            cls_stream.reconfigure(encoding="utf-8", errors="surrogateescape")

    sys.exit(main())
