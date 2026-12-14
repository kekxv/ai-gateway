from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


class OperationRecorder:
    def __init__(self) -> None:
        self.added_columns: list[tuple[str, object]] = []
        self.dropped_columns: list[tuple[str, str]] = []

    def add_column(self, table: str, column: object) -> None:
        self.added_columns.append((table, column))

    def drop_column(self, table: str, column: str) -> None:
        self.dropped_columns.append((table, column))


def test_migration_adds_and_removes_context_limit_on_time_rules(monkeypatch) -> None:
    path = Path("migrations/versions/0040_time_price_context_tiers.py")
    spec = spec_from_file_location("migration_0040", path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    recorder = OperationRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert migration.down_revision == "0039"
    assert len(recorder.added_columns) == 1
    table, column = recorder.added_columns[0]
    assert table == "model_time_price_rules"
    assert column.name == "max_input_tokens"
    assert column.nullable is True

    migration.downgrade()
    assert recorder.dropped_columns == [("model_time_price_rules", "max_input_tokens")]
