from __future__ import annotations

from schemadrift_core.domain.repository import MatchEngine
from schemadrift_mcp.registry.manifest import compute_description_hash
from schemadrift_mcp.tools.repository_indexer import (
    MAX_BYTES,
    MAX_FILES,
    MAX_SYMBOLS_PER_FILE,
    SymbolIndex,
    SymbolOccurrence,
    build_symbol_index,
    normalize_identifier,
)
from schemadrift_mcp.tools.repository_search import (
    Connection,
    RepositorySearchError,
    RepositorySnapshotData,
    RepositorySymbolReference,
    SearchRepositorySymbolsInput,
    SearchRepositorySymbolsOutput,
    ToolAuthorizationFailure,
    ToolContext,
    ToolInputRejected,
    execute_search_repository_symbols,
    search_repository_symbols,
)

TOOL_NAME = "search_repository_symbols"
TOOL_VERSION = "1.0.0"
TOOL_DESCRIPTION = (
    "Search a pinned repository snapshot for exact, AST-derived, lexical, and ORM "
    "symbol references; reports match type and coverage."
)
TOOL_TIER = 1
TOOL_SCOPE = "repo:contents:read"
TOOL_TIMEOUT_SECONDS = 30.0
TOOL_OUTPUT_CAP_BYTES = 1_048_576
TOOL_RETRYABLE = "transient"
TOOL_DESCRIPTION_HASH = compute_description_hash(TOOL_DESCRIPTION)


__all__ = [
    "MAX_BYTES",
    "MAX_FILES",
    "MAX_SYMBOLS_PER_FILE",
    "TOOL_DESCRIPTION",
    "TOOL_DESCRIPTION_HASH",
    "TOOL_NAME",
    "TOOL_OUTPUT_CAP_BYTES",
    "TOOL_RETRYABLE",
    "TOOL_SCOPE",
    "TOOL_TIER",
    "TOOL_TIMEOUT_SECONDS",
    "TOOL_VERSION",
    "Connection",
    "MatchEngine",
    "RepositorySearchError",
    "RepositorySnapshotData",
    "RepositorySymbolReference",
    "SearchRepositorySymbolsInput",
    "SearchRepositorySymbolsOutput",
    "SymbolIndex",
    "SymbolOccurrence",
    "ToolAuthorizationFailure",
    "ToolContext",
    "ToolInputRejected",
    "build_symbol_index",
    "execute_search_repository_symbols",
    "normalize_identifier",
    "search_repository_symbols",
]
