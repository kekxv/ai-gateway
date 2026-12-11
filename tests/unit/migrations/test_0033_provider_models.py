from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from sqlalchemy import Column


def test_provider_model_migration_preserves_routes_and_backfills_unique_pairs(monkeypatch):
    path = Path("migrations/versions/0033_provider_models.py")
    spec = spec_from_file_location("migration_0033", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)

    class Recorder:
        def __init__(self):
            self.tables = []
            self.sql = []
            self.columns = []

        def create_table(self, name, *columns):
            self.tables.append((name, columns))

        def create_index(self, *args, **kwargs):
            pass

        def add_column(self, table, column):
            self.columns.append((table, column))

        def create_foreign_key(self, *args, **kwargs):
            pass

        def execute(self, sql):
            self.sql.append(str(sql))

    recorder = Recorder()
    monkeypatch.setattr(module, "op", recorder)
    module.upgrade()
    assert module.down_revision == "0032"
    name, fields = recorder.tables[0]
    assert name == "provider_models"
    columns = {field.name: field for field in fields if isinstance(field, Column)}
    assert columns["input_price_per_million"].nullable
    assert columns["pricing_unit"].server_default.arg == "money"
    assert recorder.columns[0][1].name == "provider_model_id"
    sql = " ".join(recorder.sql).lower()
    assert "distinct" in sql and "provider_id" in sql and "upstream_model" in sql
    assert "delete" not in sql
    assert "set r.provider_model_id" in sql
    assert "set r.id" not in sql and "set r.weight" not in sql
