# 生产前端同批次支持同步预发与按分支编译

- 状态：completed
- 创建：2026-10-28T00:00:00+08:00
- 更新：2026-10-28T17:19:12+08:00
- 负责人：Codex

## Purpose / 验收

生产前端一次选多个 Jenkins Job。已声明 `deploy_mode` 的 Job 默认以 `preprod` 发布，允许把个别 Job 改为 `build`；旧 Job 继续只传 `branch`。确认页和历史明细显示逐项实际方式。创建批次必须保持确认页中通过项的发布方式；确认到创建之间方式发生变化，或出现未确认的新恢复项时，拒绝创建并要求重新确认。配置变化、无权限、未知选项或选择了旧 Job 的 `build` 时不得猜测或降级为另一方式。

## Scope / 非目标

修改生产前端预检、批次创建、触发、记录及页面；预发和生产后端流程保持兼容。不调用真实 Jenkins 写接口，不执行生产 SQL 或重启服务。Jenkins Shell 的备份、复制和 SCM 逻辑由 Job 维护，平台不能仅凭参数存在保证脚本正确。

## Context / 架构与约束

`ProdDeployments.vue` 提交 `PreReleaseCreate`，`applications.py` 创建 `ReleaseBatch/ReleaseItem`，`release_service.py` 逐项调用 Jenkins。现有 `ReleaseItem.deploy_mode` 是 `jenkins/k8s`。管理员权限由 API 保证；对 Jenkins 的预检为只读 GET，实际触发为单次非幂等 POST。新增逐项字段需要完整 schema 与既有库增量 SQL。

## Progress

- [x] 2026-10-28 修复预检确认到创建批次之间的方式漂移：提交已确认方式，创建前校验，变化后重新确认；补回归验证。
- [x] 2026-10-28 核对现状、调用链、权限和存储语义。
- [x] 实现后端逐项方式识别、校验、持久化和触发前复核。
- [x] 实现前端默认同步预发、个别编译选择及逐项确认/历史显示。
- [x] 完成无外部副作用测试、静态检查、构建和文档。

## Surprises & Discoveries

- 现有 `deploy_mode` 指传输路径，不能存 Jenkins `deploy_mode` 值。
- 生产批次允许跳过预检失败项，因此所选 `build` 不支持时必须逐项明确显示失败/跳过，不能悄悄换成 `preprod`。
- 仅冻结输入和 `build_jobs` 无法冻结自动识别的方式：确认页到创建之间可能从 `preprod` 变为 `legacy` 或反向变化，且触发前复核会接受创建时重新选出的方式。新增提交已确认方式并在任何写入之前比对。
- 仓库的 README 曾引用不存在的 010 慢 SQL 脚本；本次增量脚本使用 011，避免混淆既有编号。

## Decision Log

- 2026-10-28：生产前端创建请求必须携带预检通过项的 `confirmed_frontend_modes`，与创建时只读复查结果逐项一致才允许写入；不允许缺省回退到自动识别。首次未通过但后来恢复的服务也需重新确认，避免加入未获确认的服务。预发和生产后端不要求此字段。
- 2026-10-28：用户仅需勾选需要 `build` 的 Job；其余在预检时按 Jenkins 参数声明识别 `preprod` 或旧逻辑。创建请求另携带逐项确认结果，减少批量填写成本并保持确认内容。
- 2026-10-28：新建 `frontend_publish_mode` 列，值为 `legacy/preprod/build`；历史行默认空表示旧记录方式未知，不伪造历史。
- 2026-10-28：提交时与逐项触发前分别验证配置；配置变化导致该项失败，禁止自动重试或改变方式。
- 2026-10-28：按用户要求，011 增量脚本改为与 002 相同的直接 `ALTER TABLE`；执行前人工确认列不存在，脚本只执行一次。

## Plan / 小步实现

1. 扩展只读 Jenkins Job 检查，读取 `deploy_mode` 选项并得出逐项方式。
2. API 将选择的少数 `build` Job 与服务列表比对，批次创建时保存每项方式；执行前按保存方式复查。
3. 页面提供个别 `build` 选择、逐项预检确认与历史明细。
4. 补 SQL、升级说明、模拟测试和构建。

## Milestones

- 后端测试证明旧 Job 只传分支，双模式默认 `preprod`，指定项传 `build`，配置漂移不会触发 POST。
- 前端预检能识别并展示每项方式，失败项与成功项分明。
- 新旧库结构一致，升级顺序明确。

## Concrete Steps

在仓库根目录检查 `git diff --check`、`python -m compileall -q ops-backend/app`；在 `ops-frontend` 执行 `npm run lint` 和 `npm run build:prod`。运行本地模拟测试，不触发生产 Job。

## Validation

覆盖旧 Job、双模式 Job、仅 `preprod`、不支持的 `build`、配置读取失败、提交后配置漂移和批量混合场景。真实 Jenkins 与生产数据库验收由上线方执行。

修复确认窗口后，后端 compileall、全部 73 条 unittest（包括本模块 12 条测试）、前端 lint、`node tests/prod-frontend-confirmation.smoke.cjs`、生产构建和 `git diff --check` 均通过。回归覆盖双向 `preprod/legacy` 漂移拒绝创建且不写库、不启动任务，缺失确认、新恢复项、混合三种方式持久化、失败项跳过以及生产后端兼容。前端模拟验证确认快照不随表单修改而变化，失败后失效旧确认并允许重新检查；构建产物确认包含最新版确认快照及失败处理逻辑。构建仍有既有资源体积告警和 Browserslist 数据过期提示；未连接真实 Jenkins、MySQL 或生产服务，本轮未执行浏览器或真机交互验证。

数据库升级：新库使用更新后的 `001_init_schema.sql`。上线方于 2026-10-28 确认既有环境已手工执行新增 `release_item.frontend_publish_mode` 列的 SQL；本任务未连接数据库复核，也未重复执行。一次性脚本按用户要求从仓库清理。其他已有环境部署新版后端前，先通过 `SHOW COLUMNS FROM release_item LIKE 'frontend_publish_mode';` 确认字段；缺失时根据 `001_init_schema.sql` 中的定义单独审核升级 SQL。必须先升级库再部署后端；旧版后端可忽略新增列，新版后端依赖该列。回退应用时旧版仍可读取表；如需回退数据库列，先备份/导出该列的发布明细，再经单独授权删除列，不能直接丢弃审计信息。历史行保持空值，不回填猜测方式。

## Runtime Observation

确认到创建之间方式变化时，API 显示“发布方式已变化”及重新检查提示，无批次、无 queue ID；旧页面未提交确认方式时也会拒绝创建，需刷新加载新版前端。已创建批次按明细核对服务、方式、分支、queue ID、构建号和 Jenkins 结果；触发前配置变化时该项为失败且无 queue ID。停止后续下发不会终止已触发的构建。

## Idempotence & Recovery

读检查可重复；触发不自动重试。既有环境的新增字段由上线方确认已手工升级，状态不明时先查询列是否存在，不得直接重跑 ALTER。若发布异常，停止后续下发并以 Jenkins queue/build URL 核对已触发项，再人工决定恢复。

## Outcomes & Retrospective

确认页到创建之间的方式漂移现已阻断；缺失逐项确认也不能绕过校验。前端创建失败时保留表单并清除旧确认，用户可重新检查。缺口来自只保存用户输入而未保存自动识别结果；已将“创建前对照已确认方式”的不变量写入约束和运行手册。

同一生产前端批次可按 Job 参数声明默认 `preprod`、个别选择 `build`，旧 Job 保持原有调用；逐项方式进入发布明细和日志。触发前配置漂移被判为该项失败，无自动重试。用户确认新增字段已手工升级，仓库内一次性 SQL 已清理；未连接数据库独立验证。Jenkins 参数存在无法证明 Shell 已正确执行复制或编译，因此真实 Job 验收仍是上线步骤。README 曾引用不存在的 010 脚本，本次整理时移除该失效命令。

发布前检查弹窗另增加逐服务的“发布模式”摘要，同时保留逐项检查表；旧 Job 显示“按原 Job 逻辑”，无法读取 Job 时显示“无法判断”，避免把未知方式误写成 `preprod`。本地前端 lint、生产构建与差异检查通过；未在真实 Jenkins 上验证。

## Artifacts & Interfaces

`PreReleaseCreate.build_jobs`、生产预检返回项的 `publish_mode`、`release_item.frontend_publish_mode`、生产前端页面；一次性 SQL 已按用户确认清理。

创建生产前端请求新增 `confirmed_frontend_modes`（服务名到 `legacy/preprod/build` 的映射，仅包含确认页通过项）；预检接口仍接受未携带该字段的请求。前后端需配套部署，旧页面创建时会被拒绝并提示重新检查，刷新页面即可恢复。本次确认窗口修复不新增数据库或配置变更；现有批次和历史行不受影响。

## Revision History

- 2026-10-28：创建计划。
- 2026-10-28：修复确认页到创建之间的方式漂移，补已确认方式契约、创建前一致性校验及前后端回归测试。
