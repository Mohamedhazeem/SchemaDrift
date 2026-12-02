import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

_MODULE_PATH = Path(__file__).resolve().parents[2] / "scripts" / "ci" / "purge_retention.py"
_SPEC = importlib.util.spec_from_file_location("schemadrift_purge_retention", _MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
purge_retention = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = purge_retention
_SPEC.loader.exec_module(purge_retention)

NOW = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
TENANT = "tenant-a"
OTHER_TENANT = "tenant-b"
OPERATOR = "operator-1"
PURGE_DSN = "postgresql://purge-capability:supersecret@db.example/app"
PURGE_DSN_ENV = purge_retention.PURGE_DSN_ENV

Row = purge_retention.PurgeRow
BlockReason = purge_retention.BlockReason
Preconditions = purge_retention.Preconditions


def _row(row_id: str, tenant_id: str, age_days: int, content: bytes = b"payload") -> Row:
    return Row(
        row_id=row_id,
        tenant_id=tenant_id,
        created_at=NOW - timedelta(days=age_days),
        content=content,
    )


def _content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class FakeExecutor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def delete(self, tenant_id: str, row_ids: tuple[str, ...]) -> int:
        self.calls.append((tenant_id, tuple(row_ids)))
        return len(row_ids)


class FakeSink:
    def __init__(self) -> None:
        self.records: list[dict[str, object]] = []

    def emit(self, record: dict[str, object]) -> None:
        self.records.append(dict(record))


class Harness:
    def __init__(
        self,
        rows: list[Row],
        env: dict[str, str],
        preconditions: Preconditions,
    ) -> None:
        self.rows = rows
        self.env = env
        self.preconditions = preconditions
        self.executor = FakeExecutor()
        self.sink = FakeSink()
        self.executor_dsns: list[str] = []

    def deps(self) -> purge_retention.PurgeDeps:
        return purge_retention.PurgeDeps(
            load_rows=lambda tenant_id: list(self.rows),
            load_preconditions=lambda tenant_id: self.preconditions,
            executor_factory=self._executor_factory,
            audit_sink_factory=lambda dsn: self.sink,
            env=self.env,
            now=lambda: NOW,
        )

    def _executor_factory(self, dsn: str) -> FakeExecutor:
        self.executor_dsns.append(dsn)
        return self.executor


def _harness(
    rows: list[Row] | None = None,
    env: dict[str, str] | None = None,
    *,
    legal_hold: bool = False,
    exports_complete: bool = True,
    dependent_pending_approvals: int = 0,
) -> Harness:
    return Harness(
        rows=rows if rows is not None else [_row("old-match", TENANT, 120)],
        env=env if env is not None else {PURGE_DSN_ENV: PURGE_DSN},
        preconditions=Preconditions(
            legal_hold=legal_hold,
            exports_complete=exports_complete,
            dependent_pending_approvals=dependent_pending_approvals,
        ),
    )


def _plan(
    rows: list[Row],
    *,
    retention_days: int = 90,
    legal_hold: bool = False,
    exports_complete: bool = True,
    dependent_pending_approvals: int = 0,
    credential_present: bool = True,
) -> purge_retention.PurgePlan:
    return purge_retention.plan_purge(
        rows,
        tenant_id=TENANT,
        retention_days=retention_days,
        now=NOW,
        legal_hold=legal_hold,
        exports_complete=exports_complete,
        dependent_pending_approvals=dependent_pending_approvals,
        credential_present=credential_present,
    )


def _run_main(harness: Harness, *extra: str) -> int:
    return purge_retention.main(
        ["--tenant", TENANT, "--operator", OPERATOR, "--retention-days", "90", *extra],
        deps=harness.deps(),
    )


def test_selects_only_old_rows_of_the_target_tenant() -> None:
    rows = [
        _row("old-match", TENANT, 120),
        _row("new-match", TENANT, 10),
        _row("old-other", OTHER_TENANT, 120),
    ]
    plan = _plan(rows)
    assert not plan.blocked
    selected = {candidate.row_id for candidate in plan.candidates}
    assert selected == {"old-match"}
    assert "new-match" not in selected
    assert "old-other" not in selected


def test_selection_boundary_is_strictly_older_than_retention() -> None:
    rows = [
        _row("exactly-90", TENANT, 90),
        _row("just-over-90", TENANT, 91),
    ]
    plan = _plan(rows, retention_days=90)
    selected = {candidate.row_id for candidate in plan.candidates}
    assert selected == {"just-over-90"}


def test_dry_run_deletes_nothing_but_reports_counts() -> None:
    harness = _harness()
    plan = _plan(harness.rows)
    result = purge_retention.purge(
        plan.candidates,
        harness.executor,
        harness.sink,
        tenant_id=TENANT,
        operator=OPERATOR,
        dry_run=True,
        now=NOW,
    )
    assert result.dry_run is True
    assert result.selected == 1
    assert result.deleted == 0
    assert harness.executor.calls == []
    assert len(harness.sink.records) == 1


def test_confirm_is_required_to_actually_delete() -> None:
    rows = [_row("old-match", TENANT, 120)]

    without = _harness(rows)
    assert _run_main(without) == 0
    assert without.executor.calls == []

    with_confirm = _harness(rows)
    assert _run_main(with_confirm, "--confirm") == 0
    assert with_confirm.executor.calls == [(TENANT, ("old-match",))]


def test_retention_over_90_days_is_rejected() -> None:
    rows = [_row("old-match", TENANT, 400)]

    plan = _plan(rows, retention_days=120)
    assert plan.blocked
    assert BlockReason.RETENTION_TOO_LONG in plan.blockers
    assert plan.candidates == ()

    harness = _harness(rows)
    code = purge_retention.main(
        ["--tenant", TENANT, "--operator", OPERATOR, "--retention-days", "120"],
        deps=harness.deps(),
    )
    assert code != 0
    assert harness.executor.calls == []


def test_legal_hold_blocks_the_purge() -> None:
    rows = [_row("old-match", TENANT, 120)]

    plan = _plan(rows, legal_hold=True)
    assert plan.blocked
    assert BlockReason.LEGAL_HOLD in plan.blockers
    assert plan.candidates == ()

    harness = _harness(rows, legal_hold=True)
    assert _run_main(harness, "--confirm") != 0
    assert harness.executor.calls == []


def test_export_incomplete_blocks_the_purge() -> None:
    rows = [_row("old-match", TENANT, 120)]

    plan = _plan(rows, exports_complete=False)
    assert plan.blocked
    assert BlockReason.EXPORT_INCOMPLETE in plan.blockers
    assert plan.candidates == ()

    harness = _harness(rows, exports_complete=False)
    assert _run_main(harness, "--confirm") != 0
    assert harness.executor.calls == []


def test_dependent_pending_approvals_block_the_purge() -> None:
    rows = [_row("old-match", TENANT, 120)]

    plan = _plan(rows, dependent_pending_approvals=2)
    assert plan.blocked
    assert BlockReason.DEPENDENT_APPROVALS in plan.blockers
    assert plan.candidates == ()

    harness = _harness(rows, dependent_pending_approvals=2)
    assert _run_main(harness, "--confirm") != 0
    assert harness.executor.calls == []


def test_audit_record_has_tenant_operator_counts_and_hashes_without_secrets() -> None:
    content = b"secret-payload"
    rows = [_row("old-match", TENANT, 120, content)]
    harness = _harness(rows)
    plan = _plan(rows)
    result = purge_retention.purge(
        plan.candidates,
        harness.executor,
        harness.sink,
        tenant_id=TENANT,
        operator=OPERATOR,
        dry_run=False,
        now=NOW,
    )
    assert result.deleted == 1
    assert len(harness.sink.records) == 1

    record = harness.sink.records[0]
    assert record["tenant_id"] == TENANT
    assert record["operator"] == OPERATOR
    assert record["deleted"] == 1
    assert record["content_hashes"] == [_content_hash(content)]

    blob = json.dumps(record).lower()
    assert "supersecret" not in blob
    assert "password" not in blob
    assert "secret" not in blob
    assert "dsn" not in blob
    assert PURGE_DSN not in json.dumps(record)


def test_purge_requires_separate_capability_credential_not_api_dsn() -> None:
    assert PURGE_DSN_ENV == "SCHEMADRIFT_PURGE_DSN"
    source = _MODULE_PATH.read_text(encoding="utf-8")
    assert "DATABASE_URL" not in source

    missing = _harness(env={})
    assert _run_main(missing, "--confirm") != 0
    assert missing.executor.calls == []
    assert missing.executor_dsns == []

    present = _harness(env={PURGE_DSN_ENV: PURGE_DSN})
    assert _run_main(present, "--confirm") == 0
    assert present.executor_dsns == [PURGE_DSN]
