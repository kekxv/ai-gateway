"""Promote legacy aliases to standalone public models.

Revision ID: 0035
Revises: 0034
"""

import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def _model_alias_foreign_keys() -> list[str]:
    foreign_keys = sa.inspect(op.get_bind()).get_foreign_keys("model_aliases")
    return [
        name
        for foreign_key in foreign_keys
        if foreign_key.get("referred_table") == "models"
        and isinstance(name := foreign_key.get("name"), str)
    ]


def upgrade() -> None:
    op.create_table(
        "model_alias_conversion_backup",
        sa.Column("alias", sa.String(255), primary_key=True),
        sa.Column("source_model_id", sa.Integer(), primary_key=True),
        sa.Column("target_model_id", sa.Integer(), nullable=False),
        sa.Column("target_created", sa.Boolean(), nullable=False),
        sa.Column("target_enabled_before", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "model_alias_route_backup",
        sa.Column("route_id", sa.Integer(), primary_key=True),
    )
    op.create_table(
        "model_alias_api_key_backup",
        sa.Column("api_key_id", sa.Integer(), primary_key=True),
        sa.Column("source_model_id", sa.Integer(), primary_key=True),
        sa.Column("model_id", sa.Integer(), primary_key=True),
    )
    op.create_table(
        "api_key_model_provider_scopes",
        sa.Column("api_key_id", sa.Integer(), primary_key=True),
        sa.Column("model_id", sa.Integer(), primary_key=True),
        sa.Column("provider_id", sa.Integer(), primary_key=True),
        sa.ForeignKeyConstraint(
            ["api_key_id", "model_id"],
            ["api_key_models.api_key_id", "api_key_models.model_id"],
            ondelete="CASCADE",
        ),
    )
    op.execute(
        sa.text(
            "CREATE TEMPORARY TABLE tmp_model_alias_targets ("
            "alias_name VARCHAR(255) NOT NULL PRIMARY KEY, "
            "source_model_id INT NOT NULL, target_model_id INT NULL, "
            "target_created BOOLEAN NOT NULL DEFAULT 0, "
            "enabled BOOLEAN NOT NULL DEFAULT 0) ENGINE=InnoDB"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO tmp_model_alias_targets (alias_name, source_model_id, enabled) "
            "SELECT MIN(a.alias), MIN(a.model_id), "
            "MAX(CASE WHEN a.enabled = 1 AND m.enabled = 1 THEN 1 ELSE 0 END) "
            "FROM model_aliases a JOIN models m ON m.id = a.model_id "
            "WHERE TRIM(a.alias) <> '' GROUP BY a.alias"
        )
    )
    op.execute(
        sa.text(
            "UPDATE tmp_model_alias_targets t JOIN models m ON m.canonical_name = t.alias_name "
            "SET t.target_model_id = m.id"
        )
    )
    op.execute(
        sa.text("UPDATE tmp_model_alias_targets SET target_created = target_model_id IS NULL")
    )
    op.execute(
        sa.text(
            "INSERT INTO models (canonical_name, display_name, category, model_type, model_types, "
            "pi_context_window, pi_max_tokens, pi_reasoning, enabled, input_price_per_million, "
            "output_price_per_million, cache_read_price_per_million, "
            "cache_write_price_per_million, "
            "cache_write_30m_price_per_million, cache_write_12h_price_per_million, "
            "price_multiplier, routing_strategy) "
            "SELECT t.alias_name, t.alias_name, source.category, source.model_type, "
            "source.model_types, source.pi_context_window, source.pi_max_tokens, "
            "source.pi_reasoning, t.enabled, source.input_price_per_million, "
            "source.output_price_per_million, source.cache_read_price_per_million, "
            "source.cache_write_price_per_million, source.cache_write_30m_price_per_million, "
            "source.cache_write_12h_price_per_million, source.price_multiplier, "
            "source.routing_strategy FROM tmp_model_alias_targets t "
            "JOIN models source ON source.id = t.source_model_id WHERE t.target_created = 1"
        )
    )
    op.execute(
        sa.text(
            "UPDATE tmp_model_alias_targets t JOIN models m ON m.canonical_name = t.alias_name "
            "SET t.target_model_id = m.id"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO model_alias_conversion_backup "
            "(alias, source_model_id, target_model_id, target_created, target_enabled_before) "
            "SELECT a.alias, a.model_id, t.target_model_id, t.target_created, target.enabled "
            "FROM model_aliases a JOIN tmp_model_alias_targets t ON t.alias_name = a.alias "
            "JOIN models target ON target.id = t.target_model_id"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO model_price_tiers (model_id, max_input_tokens, input_price_per_million, "
            "output_price_per_million, cache_read_price_per_million, "
            "cache_write_price_per_million, "
            "cache_write_30m_price_per_million, cache_write_12h_price_per_million) "
            "SELECT t.target_model_id, tier.max_input_tokens, tier.input_price_per_million, "
            "tier.output_price_per_million, tier.cache_read_price_per_million, "
            "tier.cache_write_price_per_million, tier.cache_write_30m_price_per_million, "
            "tier.cache_write_12h_price_per_million FROM tmp_model_alias_targets t "
            "JOIN model_price_tiers tier ON tier.model_id = t.source_model_id "
            "WHERE t.target_created = 1"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO model_time_price_rules (model_id, weekdays, start_time, end_time, "
            "effective_at, input_price_per_million, output_price_per_million, "
            "cache_read_price_per_million, cache_write_price_per_million, "
            "cache_write_30m_price_per_million, cache_write_12h_price_per_million) "
            "SELECT t.target_model_id, rule.weekdays, rule.start_time, rule.end_time, "
            "rule.effective_at, rule.input_price_per_million, rule.output_price_per_million, "
            "rule.cache_read_price_per_million, rule.cache_write_price_per_million, "
            "rule.cache_write_30m_price_per_million, rule.cache_write_12h_price_per_million "
            "FROM tmp_model_alias_targets t JOIN model_time_price_rules rule "
            "ON rule.model_id = t.source_model_id WHERE t.target_created = 1"
        )
    )

    op.execute(
        sa.text(
            "CREATE TEMPORARY TABLE tmp_model_alias_original_routes AS SELECT * FROM model_routes"
        )
    )
    op.execute(
        sa.text(
            "CREATE TEMPORARY TABLE tmp_model_alias_routes ("
            "model_id INT NOT NULL, provider_id INT NOT NULL, route_id INT NOT NULL, "
            "mapping_enabled BOOLEAN NOT NULL, "
            "needs_insert BOOLEAN NOT NULL DEFAULT 0, PRIMARY KEY(model_id, "
            "provider_id)) ENGINE=InnoDB"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO tmp_model_alias_routes (model_id, provider_id, route_id, mapping_enabled) "
            "SELECT t.target_model_id, route.provider_id, "
            "COALESCE(MIN(CASE WHEN a.enabled AND source.enabled THEN route.id END), "
            "MIN(route.id)), MAX(a.enabled AND source.enabled) "
            "FROM tmp_model_alias_targets t JOIN model_aliases a ON a.alias = t.alias_name "
            "JOIN models source ON source.id = a.model_id "
            "JOIN tmp_model_alias_original_routes route ON route.model_id = a.model_id "
            "WHERE route.model_id <> t.target_model_id GROUP BY "
            "t.target_model_id, route.provider_id"
        )
    )
    op.execute(
        sa.text(
            "UPDATE tmp_model_alias_routes candidate LEFT JOIN model_routes current "
            "ON current.model_id = candidate.model_id AND current.provider_id "
            "= candidate.provider_id "
            "SET candidate.needs_insert = current.id IS NULL"
        )
    )
    op.execute(
        sa.text(
            "INSERT IGNORE INTO model_routes (model_id, provider_id, provider_model_id, "
            "upstream_model, weight, enabled, manually_disabled, source, runtime_state, "
            "consecutive_failures, disabled_until, last_error_code, last_error_at) "
            "SELECT candidate.model_id, route.provider_id, route.provider_model_id, "
            "route.upstream_model, route.weight, route.enabled AND candidate.mapping_enabled, "
            "route.manually_disabled OR NOT candidate.mapping_enabled, "
            "route.source, route.runtime_state, route.consecutive_failures, "
            "route.disabled_until, route.last_error_code, route.last_error_at "
            "FROM tmp_model_alias_routes candidate JOIN tmp_model_alias_original_routes route "
            "ON route.id = candidate.route_id"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO model_alias_route_backup (route_id) "
            "SELECT route.id FROM tmp_model_alias_routes candidate JOIN model_routes route "
            "ON route.model_id = candidate.model_id AND route.provider_id = candidate.provider_id "
            "WHERE candidate.needs_insert = 1"
        )
    )
    op.execute(
        sa.text(
            "CREATE TEMPORARY TABLE tmp_model_alias_original_grants AS SELECT * FROM api_key_models"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO model_alias_api_key_backup (api_key_id, source_model_id, model_id) "
            "SELECT DISTINCT link.api_key_id, link.model_id, t.target_model_id "
            "FROM tmp_model_alias_targets t JOIN model_aliases a ON a.alias = t.alias_name "
            "JOIN api_key_models link ON link.model_id = a.model_id "
            "JOIN models source ON source.id = a.model_id "
            "LEFT JOIN api_key_models existing ON existing.api_key_id = link.api_key_id "
            "AND existing.model_id = t.target_model_id "
            "WHERE existing.api_key_id IS NULL AND a.enabled AND source.enabled"
        )
    )
    op.execute(
        sa.text(
            "INSERT IGNORE INTO api_key_models (api_key_id, model_id) "
            "SELECT api_key_id, model_id FROM model_alias_api_key_backup"
        )
    )
    # Apply scopes to existing target grants too, so merged routes never expand their access.
    op.execute(
        sa.text(
            "CREATE TEMPORARY TABLE tmp_model_alias_grant_sources AS "
            "SELECT DISTINCT link.api_key_id, t.target_model_id, "
            "original.model_id AS source_model_id "
            "FROM api_key_models link JOIN tmp_model_alias_targets t "
            "ON t.target_model_id = link.model_id "
            "JOIN tmp_model_alias_original_grants original "
            "ON original.api_key_id = link.api_key_id "
            "JOIN models source ON source.id = original.model_id "
            "WHERE original.model_id = t.target_model_id OR (source.enabled AND EXISTS ("
            "SELECT 1 FROM model_aliases a WHERE a.model_id = original.model_id "
            "AND a.alias = t.alias_name AND a.enabled))"
        )
    )
    op.execute(
        sa.text(
            "INSERT IGNORE INTO api_key_model_provider_scopes (api_key_id, model_id, provider_id) "
            "SELECT sources.api_key_id, sources.target_model_id, route.provider_id "
            "FROM tmp_model_alias_grant_sources sources "
            "JOIN tmp_model_alias_original_routes route ON route.model_id = sources.source_model_id"
        )
    )
    # Provider IDs are positive; zero records an empty allowlist instead of an unrestricted grant.
    op.execute(
        sa.text(
            "INSERT IGNORE INTO api_key_model_provider_scopes (api_key_id, model_id, provider_id) "
            "SELECT sources.api_key_id, sources.target_model_id, 0 "
            "FROM tmp_model_alias_grant_sources sources "
            "WHERE NOT EXISTS (SELECT 1 FROM tmp_model_alias_original_routes route "
            "WHERE route.model_id = sources.source_model_id)"
        )
    )
    # Promote disabled canonical targets only after routes and grants have been copied.
    # Otherwise a target that is itself an alias source would activate its old aliases
    # during this migration, expanding both route availability and key permissions.
    # The original enabled state is backed up above for downgrade.
    op.execute(
        sa.text(
            "UPDATE models target JOIN tmp_model_alias_targets t "
            "ON target.id = t.target_model_id SET target.enabled = 1 "
            "WHERE t.target_created = 0 AND t.enabled = 1"
        )
    )
    op.execute(sa.text("DROP TEMPORARY TABLE tmp_model_alias_grant_sources"))
    op.execute(sa.text("DROP TEMPORARY TABLE tmp_model_alias_original_grants"))
    op.execute(sa.text("DROP TEMPORARY TABLE tmp_model_alias_original_routes"))
    op.execute(sa.text("DROP TEMPORARY TABLE tmp_model_alias_routes"))
    op.execute(sa.text("DROP TEMPORARY TABLE tmp_model_alias_targets"))
    for foreign_key in _model_alias_foreign_keys():
        op.drop_constraint(foreign_key, "model_aliases", type_="foreignkey")
    op.rename_table("model_aliases", "model_aliases_archive")


def downgrade() -> None:
    bind = op.get_bind()
    unsafe_model = bind.scalar(
        sa.text(
            "SELECT log.id FROM request_logs log "
            "LEFT JOIN model_alias_conversion_backup conversion "
            "ON conversion.target_model_id = log.model_id AND conversion.target_created = 1 "
            "LEFT JOIN model_alias_route_backup route ON route.route_id = log.model_route_id "
            "WHERE conversion.target_model_id IS NOT NULL OR route.route_id IS NOT NULL LIMIT 1"
        )
    )
    if unsafe_model is not None:
        raise RuntimeError(
            "Cannot downgrade alias conversion after converted models or routes "
            "have request history"
        )
    untracked_route = bind.scalar(
        sa.text(
            "SELECT route.id FROM model_routes route "
            "JOIN model_alias_conversion_backup conversion ON "
            "conversion.target_model_id = route.model_id "
            "LEFT JOIN model_alias_route_backup backup ON backup.route_id = route.id "
            "WHERE conversion.target_created = 1 AND backup.route_id IS NULL LIMIT 1"
        )
    )
    if untracked_route is not None:
        raise RuntimeError(
            "Cannot downgrade alias conversion after converted models gained new routes"
        )
    untracked_key = bind.scalar(
        sa.text(
            "SELECT link.model_id FROM api_key_models link "
            "JOIN model_alias_conversion_backup conversion ON "
            "conversion.target_model_id = link.model_id "
            "LEFT JOIN model_alias_api_key_backup backup ON backup.api_key_id = link.api_key_id "
            "AND backup.model_id = link.model_id "
            "WHERE conversion.target_created = 1 AND backup.model_id IS NULL LIMIT 1"
        )
    )
    if untracked_key is not None:
        raise RuntimeError(
            "Cannot downgrade alias conversion after converted models gained API key grants"
        )
    missing_source = bind.scalar(
        sa.text(
            "SELECT archive.model_id FROM model_aliases_archive archive "
            "LEFT JOIN models source ON source.id = archive.model_id "
            "WHERE source.id IS NULL LIMIT 1"
        )
    )
    if missing_source is not None:
        raise RuntimeError("Cannot downgrade alias conversion after source models are missing")

    op.execute(
        sa.text(
            "UPDATE models target JOIN (SELECT target_model_id, "
            "MIN(target_enabled_before) AS enabled_before "
            "FROM model_alias_conversion_backup WHERE target_created = 0 "
            "GROUP BY target_model_id) backup ON backup.target_model_id = target.id "
            "SET target.enabled = backup.enabled_before "
            "WHERE target.enabled <> backup.enabled_before"
        )
    )
    op.execute(
        sa.text(
            "DELETE link FROM api_key_models link JOIN model_alias_api_key_backup backup "
            "ON backup.api_key_id = link.api_key_id AND backup.model_id = link.model_id"
        )
    )
    op.execute(
        sa.text(
            "DELETE route FROM model_routes route JOIN model_alias_route_backup backup "
            "ON backup.route_id = route.id"
        )
    )
    op.execute(
        sa.text(
            "DELETE model FROM models model JOIN model_alias_conversion_backup conversion "
            "ON conversion.target_model_id = model.id WHERE conversion.target_created = 1"
        )
    )
    op.rename_table("model_aliases_archive", "model_aliases")
    op.create_foreign_key(
        "fk_model_aliases_model_id_models",
        "model_aliases",
        "models",
        ["model_id"],
        ["id"],
    )
    op.drop_table("model_alias_api_key_backup")
    op.drop_table("model_alias_route_backup")
    op.drop_table("model_alias_conversion_backup")
    op.drop_table("api_key_model_provider_scopes")
