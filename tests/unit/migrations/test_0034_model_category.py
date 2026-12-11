from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from sqlalchemy import Column


def test_category_migration_preserves_existing_models_and_reverses(monkeypatch) -> None:
    spec = spec_from_file_location(
        "migration_0034", Path("migrations/versions/0034_model_category.py")
    )
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    class Recorder:
        def __init__(self):
            self.added = []
            self.dropped = []

        def add_column(self, table, column):
            self.added.append((table, column))

        def drop_column(self, table, column):
            self.dropped.append((table, column))

    recorder = Recorder()
    monkeypatch.setattr(migration, "op", recorder)
    migration.upgrade()
    table, column = recorder.added[0]
    assert table == "models"
    assert isinstance(column, Column)
    assert column.name == "category"
    assert column.nullable is False
    assert column.server_default.arg == "custom"
    assert column.type.length == 64
    migration.downgrade()
    assert recorder.dropped == [("models", "category")]
