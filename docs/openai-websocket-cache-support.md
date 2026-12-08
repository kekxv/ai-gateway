# OpenAI Responses WebSocket 与缓存写入支持分析

核对日期：2026-12-07。官方参考：[WebSocket mode](https://developers.openai.com/api/docs/guides/websocket-mode)、[Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)。官方文档会变动，实施时应再次核对模型支持表和价格。

## 当前代码状态

- 网关已有 OpenAI Realtime WebSocket：`/v1/realtime`，代码位于 `gateway/websocket.py`、`transport/websocket.py`。一条连接开始时读取模型，选择一个上游路由、预留一次余额，然后中继帧并结算用量。这是 Realtime 协议支持。
- 普通 Responses API 的 `POST /v1/responses` 已在 `gateway/openai.py` 代理，并按普通 HTTP/SSE 处理。
- Responses WebSocket mode 使用相同的 `/v1/responses` 路径，但升级为 WebSocket 连接并交换 `response.create` 等事件。现有路由没有此 WebSocket handler；需要先做协议/ASGI 路由分流，并验证 POST 与 WebSocket 同路径能正确并存。
- OpenAI HTTP 与 WebSocket 的解析器已认出 `cached_tokens` 和聚合 `cache_write_tokens`；数据库请求日志及计费只有一个缓存写入计数和一档缓存写入价格。不能分别表达两种 TTL 的写入量或价格。

## Responses WebSocket 接入建议

1. **保持 POST 与 WebSocket 分流。** 在 `/v1/responses` 增加 WebSocket handler，保留已有 POST handler。连接握手仍通过现有 API key、限额和 WebSocket 安全检查；上游继续使用已配置的 provider WebSocket URL。
2. **第一阶段限制每条连接的模型。** 官方客户端的 `response.create` 携带 `model`，可把第一条创建事件用于模型解析，并像当前 Realtime 一样选择该连接的路由。验证后续事件的模型不变，模型改变时返回有说明的协议错误。当前连接级账单、路由和 reservation 不能正确处理一条连接里不同 provider/model 的并发请求。
3. **兼容 Responses 事件而不是 Realtime session。** 转发 `response.create`、取消、错误及完成事件，重写事件中的公开模型名为 provider 模型名；支持 `stream_id` 和 `previous_response_id` 的透传。不能把 Realtime 的 `session.update` 处理方式套到 Responses 事件上。
4. **账单边界先明确。** 现有 WebSocket 服务在连接级预留并累计用量，而 Responses WS 可以在同一连接多 lane 并发，且每个响应独立完成。第一版需要规定聚合结算和失败时的 reservation 生命周期，确保每个 response usage 只累计一次；若需要每响应独立余额、路由或审计，则把 reservation/settlement 提升到 response 级。这是上线前必须由测试覆盖的核心设计点。
5. **分阶段交付。** 先支持固定模型的连接、事件透传、native usage、断连和限额；再加入 `stream_id` 并发和响应级路由/余额。对比官方 WebSocket 客户端与普通 HTTP Responses 的事件行为，重点测 POST/WebSocket 同路径、无模型首帧、无效事件、重复 completion、并发响应、provider 断连及回退路由。

上游配置还需区分 Realtime 与 Responses：目前每个 provider protocol 只有一个 `websocket_url`，不能同时明确表示两个端点。建议添加 Responses 专用 URL/能力字段或由 `base_url` 明确推导，并在路由选择时按能力过滤。重连后 `previous_response_id` 可能只在原 provider/连接上下文可用；利用现有 session affinity 绑定 provider，收到找不到上下文的错误时返回给客户端重放完整输入，不能静默切换 provider 后继续增量会话。

## 30 分钟及 12 小时缓存写入

对支持 `prompt_cache_options` 的 Responses API 模型，请求使用 `prompt_cache_options: {"ttl":"30m"}` 或 `{"ttl":"12h"}`；省略时采用 30 分钟默认值。明确缓存断点时，`prompt_cache_breakpoint.ttl` 可以覆盖全请求 TTL。因此一份请求可同时有两种有效期，不可只查看请求级 `ttl` 推断实际写入。

官方当前列出的总写入单价倍率为：30 分钟 `1.25 × 未缓存输入单价`，12 小时 `2.5 × 未缓存输入单价`；二者是该写入 token 的总单价，不是叠加在普通输入费用上的额外费率。缓存读取单价不因这两个有效期而变化。只有支持这些参数的模型才可使用；不支持值可能返回 400。官方说明该新参数用于 GPT-5.6 及更新模型；旧模型的 `prompt_cache_retention` 是另一套参数，不能自动互换。

Responses usage 包含 `input_tokens_details.cache_write_tokens_details.ttl_30m_tokens` 与 `ttl_12h_tokens`。两值不重叠，和等于 `cache_write_tokens`。`cached_tokens` 是计费读取 token 数；写入 token 不应再算普通输入或缓存读取。OpenAI 示例中普通输入为 `input_tokens - cached_tokens - cache_write_tokens`。

以每百万 token 标价，输入项应计算为：

```text
(
  普通输入 × 输入单价
  + 缓存读取 × 缓存读取单价
  + 30m 写入 × 输入单价 × 1.25
  + 12h 写入 × 输入单价 × 2.5
) / 1,000,000
```

实现建议：

- 将两个 TTL 写入计数加入 `CanonicalUsage`，同时保留 `cache_write_tokens` 作为兼容汇总值；校验两个分项非负、互不重叠，若 provider 同时给汇总和分项则校验总和相等。缺少分项的旧 provider/旧 Responses 返回沿用既有单档 cache-write 价格，避免把不明 TTL 猜成 30 分钟。
- 从 Responses HTTP final usage 与 WebSocket `response.completed` 的 `response.usage` 解析 `cache_write_tokens_details`。流式/SSE 中途 usage、重复累计 usage 和 reservation recovery 一并扩展；按 response ID 去重。
- 为模型基价、价格 tier、time price rule、用户覆盖价以及 provider cost 价格决定 30m/12h 单价规则。OpenAI 官方倍率基于模型输入价，但网关同时有用户价和 provider 成本倍率，不能在结算时绕过已有 multiplier 逻辑。建议分别保存两档缓存写入价格；导入旧配置时把旧 `cache_write_price` 映射到兼容价格，新增倍率须明确以哪个输入单价为基准。
- 扩展请求日志、结算 reservation/recovery metadata、成本计算、管理端模型价格编辑、公开价目与账单统计。历史记录缺少 TTL 分项时保留总数并展示“未区分”，不回填或拆分猜测值。
- 上线前用固定价格覆盖三类用量 fixture：只含 30m、只含 12h、两类混合且另有 cache read。断言 `cache_write_tokens == ttl_30m_tokens + ttl_12h_tokens`，并验证 HTTP、SSE、WebSocket 与 recovery 的费用一致。

范围顺序建议：先实现 usage schema、精确计费及价格配置，再实现 Responses WebSocket；这样新传输首次产生 usage 时就能准确结算两种 cache write。该阶段原先仅交付分析；当前实现状态见下节。

## 实现状态（2026-12-07）

已实现 `/v1/responses` WebSocket，与同路径 HTTP POST 以及 `/v1/realtime` 独立共存。Provider 的 OpenAI 协议需设置 `responses_websocket_url`（如 `wss://api.openai.com/v1/responses`）并开启 Responses 能力。首帧必须是包含公开模型名的 `response.create`；连接固定模型和 provider，后续可以省略模型，换模型会以 `model_mismatch` 关闭。`stream_id`、`previous_response_id`、`prompt_cache_options` 及块级选项透明转发。

响应完成、失败或不完整时使用 provider usage，按 response ID 去重。并发流按 stream_id 保留未完成请求的估算用量；断线仍结算已发生用量。日志按整个连接汇总。连接采用建立时的时间价格规则，后续跨时段不重算已完成用量。

重连续接应携带稳定 session-id/thread-id 或 prompt_cache_key，以使用 provider affinity。HTTP 路由 affinity 默认 3 小时滑动过期，可通过 `ROUTE_AFFINITY_TTL_SECONDS` 调整；命中绑定后会续期。若客户端没有发送稳定 ID（或请求使用不同 API key），同会话无法保证命中原供应商。已有绑定对应的供应商/路由不可用时，路由会按当前可用项回退。

两档价格配置 `cache_write_30m_price_per_million` / `cache_write_12h_price_per_million` 支持模型、长度档位和时间规则；null 使用所选输入单价的 1.25 / 2.5 倍，显式零为免费。现有倍率继续作用于用户费用与平台成本。`cache_write_tokens` 为总写入量，新增 `cache_write_tokens_30m` / `cache_write_tokens_12h` 为其分项；旧数据剩余部分显示“未区分”，继续使用旧写入单价。日志、统计、预扣恢复及配置导入导出包含新字段。

升级运行前执行 `alembic upgrade head`，当前 schema head 为 `0030`。迁移保留旧价格、旧聚合用量，TTL 价格默认为 null，历史 TTL 用量默认为零。`0030` 增加手动停用标记：管理员手动停用的已发现路由不会被模型自动同步重新启用；升级时已有的禁用已发现路由按手动停用保留。此前关于“本轮仅交付分析”的说明属于前一阶段；本节为当前实现状态。
