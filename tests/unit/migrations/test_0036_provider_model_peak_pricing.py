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


def load_migration():
    path = Path("migrations/versions/0036_provider_model_peak_pricing.py")
    spec = spec_from_file_location("migration_0036", path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_migration_adds_peak_off_peak_prices_and_multiplier(monkeypatch) -> None:
    migration = load_migration()
    recorder = OperationRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert migration.down_revision == "0035"
    names = {column.name for table, column in recorder.added_columns if table == "provider_models"}
    assert len(names) == 13
    assert names == {
        "pricing_multiplier",
        *{
            f"{period}_{field}"
            for period in ("peak", "off_peak")
            for field in migration._PRICE_FIELDS
        },
    }
    multiplier = next(
        column for _, column in recorder.added_columns if column.name == "pricing_multiplier"
    )
    assert multiplier.nullable is False
    assert str(multiplier.server_default.arg) == "1.00"

    migration.downgrade()
    assert {name for _, name in recorder.dropped_columns} == names


def test_long_context_pricing_migration_adds_and_removes_six_rate_fields(monkeypatch) -> None:
    path = Path("migrations/versions/0037_provider_model_long_context_pricing.py")
    spec = spec_from_file_location("migration_0037", path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    recorder = OperationRecorder()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert migration.down_revision == "0036"
    names = {column.name for table, column in recorder.added_columns if table == "provider_models"}
    assert names == {f"long_context_{field}" for field in migration._PRICE_FIELDS}
    assert len(names) == 6

    migration.downgrade()
    assert {name for _, name in recorder.dropped_columns} == names
