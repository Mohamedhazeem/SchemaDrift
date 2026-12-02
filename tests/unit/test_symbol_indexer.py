from __future__ import annotations

from schemadrift_mcp.tools.repository import (
    MAX_BYTES,
    MAX_FILES,
    MAX_SYMBOLS_PER_FILE,
    MatchEngine,
    SymbolOccurrence,
    build_symbol_index,
    normalize_identifier,
)

_PY_SOURCE = """\
from sqlalchemy import Column


class User:
    email = Column("email")

    def get_email(self):
        return self.email


def email():
    return 1
"""

_JS_SOURCE = """\
function sendEmail(user) {
  const email = user.email;
  return email;
}
"""


def test_normalize_identifier_folds_unquoted_to_lowercase() -> None:
    assert normalize_identifier("Email") == "email"
    assert normalize_identifier("ACCOUNTS") == "accounts"
    assert normalize_identifier("Public.Accounts") == "public.accounts"


def test_normalize_identifier_preserves_quoted_case() -> None:
    assert normalize_identifier('"Email"') == "Email"
    assert normalize_identifier('Public.Accounts."Email"') == "public.accounts.Email"
    assert normalize_identifier('"a""b"') == 'a"b'


def test_build_symbol_index_python_match_types() -> None:
    index = build_symbol_index({"src/app/models.py": _PY_SOURCE})
    engines = {occ.match_engine for occ in index.entries.get("email", ())}
    assert MatchEngine.EXACT_SYMBOL in engines
    assert MatchEngine.AST_DERIVED in engines
    assert MatchEngine.ORM_METADATA in engines
    assert index.files_indexed == 1
    assert index.files_skipped == 0
    assert index.truncated is False


def test_build_symbol_index_orm_column_name_and_attribute() -> None:
    index = build_symbol_index({"src/app/models.py": _PY_SOURCE})
    occurrences = index.entries.get("email", ())
    orm = [occ for occ in occurrences if occ.match_engine is MatchEngine.ORM_METADATA]
    assert orm
    assert all(isinstance(occ, SymbolOccurrence) for occ in occurrences)
    assert all(occ.path == "src/app/models.py" for occ in occurrences)


def test_build_symbol_index_lexical_fallback_for_non_python() -> None:
    index = build_symbol_index({"web/app.js": _JS_SOURCE})
    occurrences = index.entries.get("email", ())
    assert occurrences
    assert all(occ.match_engine is MatchEngine.LEXICAL for occ in occurrences)


def test_build_symbol_index_is_deterministic() -> None:
    files = {"src/app/models.py": _PY_SOURCE, "web/app.js": _JS_SOURCE}
    first = build_symbol_index(files)
    second = build_symbol_index(files)
    assert first == second
    assert list(first.entries) == sorted(first.entries)


def test_build_symbol_index_truncates_per_file_symbols() -> None:
    tokens = " ".join(f"tok{i}" for i in range(MAX_SYMBOLS_PER_FILE + 50))
    index = build_symbol_index({"src/big.py": tokens})
    assert index.truncated is True
    recorded = sum(len(occs) for occs in index.entries.values())
    assert recorded <= MAX_SYMBOLS_PER_FILE


def test_build_symbol_index_skips_oversize_file() -> None:
    content = "x " * (MAX_BYTES)
    index = build_symbol_index({"src/huge.py": content})
    assert index.files_indexed == 0
    assert index.files_skipped == 1
    assert index.truncated is True


def test_build_symbol_index_caps_file_count() -> None:
    files = {f"src/f{i}.txt": "alpha beta" for i in range(MAX_FILES + 5)}
    index = build_symbol_index(files)
    assert index.files_indexed == MAX_FILES
    assert index.files_skipped == 5
    assert index.truncated is True


def test_build_symbol_index_empty_input() -> None:
    index = build_symbol_index({})
    assert index.entries == {}
    assert index.files_indexed == 0
    assert index.files_skipped == 0
    assert index.truncated is False
