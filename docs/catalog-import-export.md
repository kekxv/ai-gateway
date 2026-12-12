# Catalog backup, restore, and legacy SQLite migration

Administrators can export and merge the global provider/model catalog from the **Providers** page
in the administration console. The portable JSON bundle has the fixed identifier
`ai-gateway.catalog` and `version` `2`. Version 2 includes provider-owned upstream model
records and route associations; the importer also accepts version 1 and creates provider model
records from its legacy route provider/upstream-name pairs.

## What a bundle contains

The bundle contains provider names and settings, provider protocols, balance-query settings,
provider models and their internal prices/points, canonical public models, public model
prices and multipliers, and routes. References use stable names and protocol/base-URL pairs, not
database IDs.

It deliberately excludes database IDs; users and their passwords or TOTP configuration; API keys
and their scopes; user account balances and billing ledger entries; the last upstream balance
snapshot; request and audit logs; sessions; conversations;
skills; tools; source channels; and route runtime/health state. It is a catalog backup, not a full
database backup. Legacy channels are used only to select the provider/model graph and are never
emitted in the bundle.

## Exporting and importing in the console

Use **Export backup** on the Providers page. The console always asks for confirmation before
requesting a secret-bearing export, then downloads `ai-gateway-catalog-v2.json`. The API supports
redacted exports by default (`GET /admin/configuration/export`); secrets are included only with
`?include_secrets=true`.

The import picker parses JSON locally only to validate its syntax before it asks for confirmation.
After confirmation it sends the original JSON text unchanged as `application/json` to
`POST /admin/configuration/import`, preserving all supported decimal price precision, and refreshes
the provider list.

Import is transactional and merge-only:

- Providers match by name, models by canonical name, provider protocols by provider name + protocol
  + base URL, and routes by model + provider protocol.
- Matching resources are updated and missing matching resources are created. Existing providers,
  protocols, models, and routes omitted from the bundle are never deleted.
- A `null` provider credential or protocol `extra_headers` does not overwrite an existing stored
  secret. For a newly created resource, a `null` secret means no secret is configured.
- Balance-query settings (upstream type, custom JSON mapping, automatic-sync flag, and interval) are
  included; the balance-query override secret and request headers are exported only with
  `?include_secrets=true`. A redacted bundle keeps the stored secret and, when it does not change
  the upstream type, the stored mapping as well. Changing the upstream type clears the stored
  mapping and the last balance snapshot, matching the provider editing API.
- Validation or a name/route conflict rejects the whole bundle; no partial merge is retained.

Treat any file produced with `include_secrets=true` as a credential. Store it only in approved
encrypted storage, do not commit or attach it to tickets, restrict access while importing, and
securely remove it after a successful import.

## Migrating a legacy SQLite installation

Use the [legacy SQLite exporter](../scripts/export_legacy_sqlite_catalog.py) to move one user's
channel/provider/model graph from the legacy Go project
[`kekxv/ai-gateway`](https://github.com/kekxv/ai-gateway) into the current gateway. The migration
deliberately uses a portable JSON bundle between the two applications instead of writing either
database directly:

```text
legacy Go gateway SQLite (read-only) -> ai-gateway.catalog JSON -> current gateway import
```

This migrates catalog configuration only. It does not migrate users, API keys, balances, request
history, sessions, or other runtime data.

### 1. Take a stable copy of the old database

Stop writes to the old gateway or use a filesystem/database snapshot, then copy its SQLite file to
a protected working location. Keep this untouched copy as the original rollback source. The
exporter opens SQLite with `mode=ro` and never modifies it, but a stable copy prevents an export
from observing an application write in progress.

If the legacy user ID is unknown, list the users with the SQLite CLI:

```bash
sqlite3 /path/to/ai-gateway.db 'SELECT id, email FROM "User" ORDER BY id;'
```

The `--user` option accepts either the numeric user ID or the exact legacy email value.

### 2. Export the selected user's catalog

Run the exporter from the root of this repository:

```bash
uv run python scripts/export_legacy_sqlite_catalog.py /path/to/ai-gateway.db \
  --user admin@example.com \
  --include-unowned \
  --include-secrets \
  --output legacy-user-catalog.json
```

Options:

- `--include-unowned` also includes providers, models, channels, and API-key channel associations
  whose legacy `userId` is `NULL`. It is commonly needed because older releases did not
  consistently assign administrator-created records to a user.
- `--include-secrets` includes upstream credentials. Omit it for a review-only or redacted backup.
- `--force` permits replacing an existing output path. Without it, the exporter refuses to
  overwrite a file.
- `--output` is required. The file is written atomically with mode `0600`.

The exporter follows the selected user's owned channels plus the associated provider/model graph,
promotes legacy aliases to standalone public models, deduplicates their names, and validates conflicts before writing anything. Legacy `anthropic`
protocols become `claude`; legacy token prices are converted to the current per-million-token
units; missing cache prices default to zero; and missing provider/model multipliers default to
`1.00`.

Review the generated JSON before importing. In particular, verify provider names, base URLs,
protocols, public model names, route weights, prices, and whether credentials are
present as intended. Do not commit a secret-bearing bundle to source control.

### 3. Back up the destination catalog

Before importing, export the current destination catalog from **Providers -> Export backup**. Use
a secret-bearing export only if an encrypted rollback copy of existing upstream credentials is
required. Because catalog import is merge-only, re-importing this backup can restore matching
values but will not delete resources newly created by the migration; use a normal MySQL backup when
an exact database rollback is required.

### 4. Import into the current gateway

The recommended method is **Providers -> Import backup** in the administration console. Select the
generated JSON file, review the confirmation dialog, and import it.

The same operation can be performed through the administration API with an administrator access
token:

```bash
curl --fail-with-body \
  -X POST "$GATEWAY_URL/admin/configuration/import" \
  -H "authorization: Bearer $ADMIN_TOKEN" \
  -H 'content-type: application/json' \
  --data-binary @legacy-user-catalog.json
```

Import runs in one transaction. Existing resources with the same stable identity are updated,
missing resources are created, and resources omitted from the bundle are not deleted. Any
validation, model, provider, protocol, or route conflict rejects the entire import.

### 5. Verify and retire the migration file

After import:

1. Confirm the expected providers, protocols, public models, prices, multipliers, and routes in
   the console.
2. Send a request using at least one public model converted from a legacy alias and confirm the selected route rewrites it to
   the configured upstream model.
3. Review the request log and billing result for the smoke-test request.
4. Securely remove the JSON file if it contains credentials, or move it to approved encrypted
   backup storage.

### Ownership limitation

The current gateway catalog is global, not user-owned. The legacy `--user` selection only chooses
source records for the export; after import, providers and models are shared by every gateway user.
Do not use this migration as a way to isolate one user's catalog in the current gateway.

### 公共模型分类与供应商模型 ID

公共模型支持 `category`（最多 64 字符），例如 `openai`、`ollama`、`claude`、`gemini` 或自定义分类；未指定时为 `custom`。该字段用于分类筛选，与 `model_type` 的文本/图像等能力类型无关。目录 v2 导入导出保留此字段，旧配置省略时使用默认分类。迁移 `0034` 为已有模型填入 `custom`。

`POST /admin/provider-models/{provider_model_id}/public-model` 在同一事务中创建公共模型和权重为 100 的手动路由。请求包含 `canonical_name`、`display_name`、公共输入/输出价格，可选 `model_type` 和 `category`。公共价格只写入 `Model`；创建失败时全部回滚。

价格同步 `ProviderModelPriceSyncResult.rows[*].provider_model_id` 是 `ProviderModel.id`，不是公共 `Model.id`。此前误命名的 `model_id` 字段已删除；客户端需改用新字段。同步内部价格不修改公共模型价格。

独立价格比较页面为 `/console/model-price-comparison`（管理员），也可从模型列表或导航进入。公共售价区间使用 `Model` 基础价、分段、时段规则和对外倍率；内部价格只读取关联 `ProviderModel`，货币与积分分开比较，未配置显示“未配置”。公共模型编辑表单不配置内部成本，供应商模型表格不展示公共售价。


### 0035：旧别名转换为独立公共模型

运行 `alembic upgrade head` 至 `0035`。管理 API、目录导入导出和控制台不再提供 `aliases` 字段；携带该字段的旧 JSON 会返回校验错误，不会静默丢弃。对于含别名的旧目录备份，应先在旧版本恢复、执行数据库迁移，再重新导出。旧 SQLite 导出脚本会直接输出转换后的独立模型。

迁移按数据库名称比较规则合并同名别名。已有同名公共模型保留其价格和已有路由；新建公共模型复制来源模型中 ID 最小者的基础价格、分段价格、时段价格及元数据。每个公共模型对同一供应商只保留一条路由；没有已有路由时，优先使用有效别名来源中 ID 最小的路由。原模型及原路由 ID、权重、健康状态和会话绑定保持不变，复制的路由使用新 ID。若同名公共模型已停用但存在有效旧别名，迁移会启用该公共模型。

受模型范围限制的旧 API Key 会获得对应公共模型授权，并保留原来源供应商范围，避免合并路由后扩大供应商访问权限。轮换 Key 和仅修改名称会保留该限制；显式重新选择模型授权会清除迁移限制，按新授权生效。

旧别名归档到 `model_aliases_archive`，移除其旧模型外键后允许删除源模型。降级可恢复原别名和同名公共模型原启用状态；若新模型或复制路由已有请求历史、新模型新增路由或新 Key 授权，或源模型已删除，降级会在修改数据前拒绝执行。上线后继续编辑目录时，请使用完整数据库备份作为回滚依据。
