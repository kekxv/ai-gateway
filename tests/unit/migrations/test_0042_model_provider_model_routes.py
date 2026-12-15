from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType

import pytest


class OperationRecorder:
    def __init__(self) -> None:
        self.dropped: list[tuple[str, str, str | None]] = []
        self.created: list[tuple[str, str, tuple[str, ...]]] = []
        self.duplicate_routes = 0

    def drop_constraint(self, name: str, table: str, type_: str | None = None) -> None:
        self.dropped.append((name, table, type_))

    def create_unique_constraint(self, name: str, table: str, columns: list[str]) -> None:
        self.created.append((name, table, tuple(columns)))

    def get_bind(self) -> OperationRecorder:
        return self

    def scalar(self, statement: object) -> int:
        assert "GROUP BY model_id, provider_id" in str(statement)
        return self.duplicate_routes


def load_migration() -> ModuleType:
    path = Path("migrations/versions/0042_model_provider_model_routes.py")
    spec = spec_from_file_location("migration_0042", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load migration at {path}")
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_upgrade_keys_uniqueness_by_public_and_provider_model(monkeypatch) -> None:
    migration = load_migration()
    recorder = OperationRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert recorder.dropped == [("uq_model_routes_model_provider", "model_routes", "unique")]
    assert recorder.created == [
        (
            "uq_model_routes_model_provider_model",
            "model_routes",
            ("model_id", "provider_model_id"),
        )
    ]


def test_downgrade_rejects_routes_that_cannot_fit_the_old_constraint(monkeypatch) -> None:
    migration = load_migration()
    recorder = OperationRecorder()
    recorder.duplicate_routes = 1
    monkeypatch.setattr(migration, "op", recorder)

    with pytest.raises(RuntimeError, match="Remove additional provider model routes"):
        migration.downgrade()

    assert recorder.dropped == []


def test_downgrade_restores_the_previous_unique_key_when_compatible(monkeypatch) -> None:
    migration = load_migration()
    recorder = OperationRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.downgrade()

    assert recorder.dropped == [("uq_model_routes_model_provider_model", "model_routes", "unique")]
    assert recorder.created == [
        ("uq_model_routes_model_provider", "model_routes", ("model_id", "provider_id"))
    ]
