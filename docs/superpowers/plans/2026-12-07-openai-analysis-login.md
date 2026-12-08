# OpenAI 接入分析与登录修复 Implementation Plan

**Goal:** 分析 Responses WebSocket 和分时长缓存写入的接入方案；修复三输入框登录和多端会话互踢。

**Architecture:** 保留现有 JWT 接口及用户级安全撤销时间。将 refresh 的全局撤销改为已消费 token 哈希记录，以数据库事务保护单 token 轮换；OpenAI 部分交付分析文档。

**Tech Stack:** FastAPI、SQLAlchemy、MySQL、Alembic、Vue、Vitest、pytest。

**Spec:** 用户本轮需求；验证码沿用现有 TOTP，未开启双重验证时可空，已开启时必须验证。

## Global Constraints

- 不在普通登录或刷新时撤销其他设备的 access / refresh token。
- 保留 refresh token 防重放与修改密码后的全局撤销。
- 不存储明文 token；旧版已签发 refresh token 可以继续轮换。
- OpenAI 新能力本轮为现状、差距、实施建议分析，不宣称已接入。

## Review Focus

- 第二台设备刷新后第一台仍可访问和刷新。
- 同 token 重放及并发刷新只允许成功一次。
- 同一秒内刷新和密码撤销的精度。
- 空验证码可以提交；预填六位验证码首次提交即发送。
- 同一 OpenAI 请求混合两种 TTL，不能按请求 TTL 推断写入量。

### Task 1: 登录表单

- [x] 修改 `frontend/tests/login.spec.ts`：首屏存在三个输入框、验证码初始非必填、空验证码不发送、预填验证码首次发送。
- [x] 运行 `npm test -- --run tests/login.spec.ts`，确认新增断言失败。
- [x] 修改 `frontend/src/views/LoginView.vue`：始终显示验证码；非空时发送；TOTP 错误时仍聚焦并提示；账号可编辑。
- [x] 运行前端测试、lint 和 build。

### Task 2: 独立 token 轮换

- [x] 在 `tests/integration/auth/test_login_totp.py` 添加多设备交替刷新、已有 access token、重放、全局撤销与过期记录清理测试；确认多端用例失败。
- [x] `db/models/identity.py` 新增 `RefreshTokenUse(token_hash, user_id, expires_at)` 并导出；迁移 0028 建表及过期索引；更新启动迁移要求。
- [x] `auth/service.py::refresh_access_token`：用户行锁下校验撤销时间与 token 消费记录；消费当前 token 并提交，禁止刷新修改用户级撤销时间；清理当前用户过期记录。
- [x] 运行 auth 集成测试、迁移验证、并发测试和后端全量检查。

### Task 3: 接入分析

- [x] `docs/openai-websocket-cache-support.md`：官方来源与日期；现有代码位置；Responses 与 Realtime 区别；端点、能力选择、连接内模型与路由限制、重连、计费与审计改造。
- [x] 说明 `prompt_cache_options.ttl`、断点覆盖与混合 TTL、两个写入计数及倍率、全链路字段扩展与历史兼容、回归测试清单。
- [x] 检查最终 diff 并记录验证结果。

## 验证记录

- 回归已确认多端互踢与首屏隐藏验证码的原始失败。
- 增补等价 JWT 编码重放、已开启事务快照的并发刷新与过期记录清理覆盖。
- 前端 372 项通过；类型检查、lint、生产构建通过（依赖注释和大包提示仍存在）。
- 后端全量通过；Ruff、mypy 通过；MySQL 升级到 0028、降到 0027 再升级通过。
- 实现检查由本会话完成。普通刷新只消费当前 jti，不推进用户全局撤销时间。
- 已消费记录在该用户后续刷新时清理；不再活跃用户的过期记录保留至后续清理/用户删除。
