from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


class OperationRecorder:
    def __init__(self) -> None:
        self.dropped: list[tuple[str, str, str]] = []
        self.created: list[tuple[str, str, str]] = []

    def drop_constraint(self, name: str, table: str, type_: str) -> None:
        self.dropped.append((name, table, type_))

    def create_check_constraint(self, name: str, table: str, condition: str) -> None:
        self.created.append((name, table, condition))

    def get_bind(self):
        return self

    def scalar(self, statement):
        return None


def test_migration_lowers_only_provider_cost_minimum(monkeypatch) -> None:
    path = Path("migrations/versions/0041_zero_provider_cost_multiplier.py")
    spec = spec_from_file_location("migration_0041", path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    recorder = OperationRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert migration.down_revision == "0040"
    assert recorder.dropped == [("ck_providers_cost_multiplier_range", "providers", "check")]
    assert recorder.created == [
        (
            "ck_providers_cost_multiplier_range",
            "providers",
            "cost_multiplier >= 0.00 AND cost_multiplier <= 10.00",
        )
    ]

    migration.downgrade()
    assert recorder.created[-1][2] == "cost_multiplier >= 0.10 AND cost_multiplier <= 10.00"


def test_downgrade_refuses_incompatible_data_before_dropping_constraint(monkeypatch) -> None:
    path = Path("migrations/versions/0041_zero_provider_cost_multiplier.py")
    spec = spec_from_file_location("migration_0041", path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    recorder = OperationRecorder()
    monkeypatch.setattr(migration, "op", recorder)
    monkeypatch.setattr(recorder, "scalar", lambda statement: 1)

    with pytest.raises(RuntimeError, match="before downgrading"):
        migration.downgrade()

    assert recorder.dropped == []
    assert recorder.created == []
