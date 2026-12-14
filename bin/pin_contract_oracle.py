"""Re-pin vendored ANBIMA XSDs from the URLs recorded in ``tests/fixtures/xsd/oracles.yaml``.

Run it after ``bin/check_contract_drift.py`` reports drift and the change has been reviewed: it
downloads each named file from its registry URL, overwrites the vendored copy with the published
bytes, untouched (fixtures are never reformatted) and sets the entry's ``pinned:`` date to today.
Review the resulting ``git diff`` before committing, then
re-run the reader and writer tests against the new schema.

The point of re-downloading instead of hand-editing is the same as for the check: the vendored
bytes come out of the source, never out of someone's reading of it.

Usage
-----
    python bin/pin_contract_oracle.py <file> [<file> ...]
    python bin/pin_contract_oracle.py --all

``<file>`` is the registry's ``file:`` value, e.g. ``50/SchemaCommon.xsd``.
"""

import argparse
import datetime
import importlib.util
import pathlib
import re
import sys
from types import ModuleType


def load_drift_module() -> ModuleType:
    """Load ``check_contract_drift`` from the folder next to this file (``bin/`` is not a package).

    Returns
    -------
    ModuleType
        The loaded module, which owns the registry parser, downloader and normaliser.

    Raises
    ------
    ImportError
        If the sibling script cannot be loaded.
    """
    path_script = pathlib.Path(__file__).with_name("check_contract_drift.py")
    cls_spec = importlib.util.spec_from_file_location("check_contract_drift", path_script)
    if cls_spec is None or cls_spec.loader is None:
        raise ImportError(f"cannot load {path_script}")
    cls_module = importlib.util.module_from_spec(cls_spec)
    cls_spec.loader.exec_module(cls_module)
    return cls_module


def set_pinned_date(str_registry: str, *, str_file: str, str_date: str) -> str:
    """Return the registry text with one entry's ``pinned:`` value replaced.

    Parameters
    ----------
    str_registry : str
        The registry file's text.
    str_file : str
        The entry's ``file:`` value.
    str_date : str
        The new ``YYYY-MM-DD`` date.

    Returns
    -------
    str
        The updated text.

    Raises
    ------
    ValueError
        If the entry has no ``pinned:`` line to update.
    """
    re_entry = re.compile(
        rf"(- file: {re.escape(str_file)}\n(?:    (?!- ).*\n)*?    pinned: )\S+", re.MULTILINE
    )
    str_new, int_hits = re_entry.subn(rf"\g<1>{str_date}", str_registry)
    if not int_hits:
        raise ValueError(f"no `pinned:` line found for {str_file}")
    return str_new


def main() -> int:
    """Re-pin the named files and report what changed.

    Returns
    -------
    int
        0 on success, 1 when a name is unknown or an entry has no URL or cannot be fetched.
    """
    cls_parser = argparse.ArgumentParser(description="Re-pin vendored XSDs from their URLs.")
    cls_parser.add_argument(
        "files", nargs="*", help="registry file: values, e.g. 50/SchemaCommon.xsd"
    )
    cls_parser.add_argument("--all", action="store_true", help="re-pin every registered file")
    cls_args = cls_parser.parse_args()

    mod_drift = load_drift_module()
    path_registry = pathlib.Path(mod_drift._REGISTRY_PATH)  # noqa: SLF001 -- same-folder sibling
    str_registry = path_registry.read_text(encoding="utf-8")
    dict_entries = {str(e["file"]): e for e in mod_drift.parse_registry(str_registry)}
    list_wanted = sorted(dict_entries) if cls_args.all else cls_args.files
    list_unknown = [name for name in list_wanted if name not in dict_entries]
    if not list_wanted or list_unknown:
        print(f"Name registered files or pass --all. Unknown: {list_unknown or 'none given'}")
        return 1

    str_today = datetime.datetime.now(tz=datetime.UTC).date().isoformat()
    int_failures = 0
    for str_file in list_wanted:
        dict_entry = dict_entries[str_file]
        try:
            bytes_new = mod_drift.fetch_upstream(dict_entry, fn_download=mod_drift.download)
        except Exception as cls_err:  # noqa: BLE001 -- report and carry on with the other files
            print(f"FAILED {str_file}: {type(cls_err).__name__}: {cls_err}")
            int_failures += 1
            continue
        path_target = path_registry.parent / str_file
        try:
            str_registry = set_pinned_date(str_registry, str_file=str_file, str_date=str_today)
        except ValueError as cls_err:
            print(f"FAILED {str_file}: {cls_err}")
            int_failures += 1
            continue
        path_target.write_bytes(bytes_new)
        print(f"pinned {str_file} from {dict_entry['url']}")
    path_registry.write_text(str_registry, encoding="utf-8")
    return 1 if int_failures else 0


if __name__ == "__main__":
    sys.exit(main())
