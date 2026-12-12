from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("unsafe_check", "message"),
    [
        (0, "request history"),
        (1, "new routes"),
        (2, "API key grants"),
        (3, "source models are missing"),
    ],
)
def test_alias_downgrade_rejects_new_usage_before_any_mutation(
    monkeypatch, unsafe_check: int, message: str
) -> None:
    spec = spec_from_file_location(
        "migration_0035", Path("migrations/versions/0035_convert_model_aliases.py")
    )
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    class GuardConnection:
        def __init__(self) -> None:
            self.checks = 0

        def scalar(self, _statement):
            result = 1 if self.checks == unsafe_check else None
            self.checks += 1
            return result

    class GuardOperations:
        def get_bind(self):
            return GuardConnection()

        def execute(self, _statement):
            pytest.fail("Downgrade mutated data before checking safety")

    monkeypatch.setattr(migration, "op", GuardOperations())
    with pytest.raises(RuntimeError, match=message):
        migration.downgrade()
