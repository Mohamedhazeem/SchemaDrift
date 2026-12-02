import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_DIR = REPO_ROOT / "scripts" / "ci"
SCHEMAS_DIR = REPO_ROOT / "packages" / "contracts" / "schemas"
GENERATED_DIR = REPO_ROOT / "packages" / "contracts" / "generated"
REQUIRED_KEYWORDS = ("$schema", "$id", "title", "version", "type", "properties")
VALID_TYPES = frozenset({"object", "array", "string", "integer", "number", "boolean", "null"})


def _load(name: str) -> ModuleType:
    path = CI_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_ci_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _schema_files() -> list[Path]:
    return sorted(SCHEMAS_DIR.glob("*.schema.json"))


def test_schemas_directory_has_sources() -> None:
    assert _schema_files(), "no JSON Schema source files found"


@pytest.mark.parametrize("path", _schema_files(), ids=lambda p: p.name)
def test_schema_is_well_formed(path: Path) -> None:
    schema = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(schema, dict)
    for keyword in REQUIRED_KEYWORDS:
        assert keyword in schema, f"{path.name} missing {keyword}"
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    properties = schema["properties"]
    assert isinstance(properties, dict) and properties
    for key in schema.get("required", []):
        assert key in properties, f"{path.name} required {key} not in properties"
    for prop, spec in properties.items():
        ptype = spec.get("type") if isinstance(spec, dict) else None
        entries = ptype if isinstance(ptype, list) else [ptype]
        for entry in entries:
            assert entry is None or entry in VALID_TYPES, f"{path.name}.{prop} bad type {entry}"


def test_schema_ids_are_unique() -> None:
    ids = [json.loads(p.read_text(encoding="utf-8"))["$id"] for p in _schema_files()]
    assert len(ids) == len(set(ids))


def test_generator_reports_no_findings_on_repo() -> None:
    gen = _load("gen_contracts")
    assert gen.check(REPO_ROOT) == []


def test_generator_is_deterministic_and_idempotent(tmp_path: Path) -> None:
    gen = _load("gen_contracts")
    first = tmp_path / "first"
    second = tmp_path / "second"
    assert gen.write(REPO_ROOT, first) == []
    assert gen.write(REPO_ROOT, second) == []
    names = sorted(p.name for p in first.iterdir())
    assert names == sorted(p.name for p in second.iterdir())
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()
    assert gen.write(REPO_ROOT, first) == []
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_generated_files_match_fresh_render() -> None:
    gen = _load("gen_contracts")
    schemas, findings = gen.load_schemas(REPO_ROOT)
    assert findings == []
    rendered = gen.render(schemas)
    assert set(rendered) == {"contracts.py", "manifest.json"}
    for name, content in rendered.items():
        assert (GENERATED_DIR / name).read_text(encoding="utf-8") == content
