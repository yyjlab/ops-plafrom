# Architecture Decision Records

ExecPlan 的 `Decision Log` 记录任务内取舍；会长期影响多个模块、接口、数据模型、部署或安全边界的决定，应另建 ADR。

## 使用方式

1. 复制 [template.md](template.md)，命名为 `NNNN-short-title.md`。
2. 状态使用 `proposed`、`accepted`、`superseded` 或 `deprecated`。
3. 写明上下文、约束、候选方案、决定、后果和验证方式。
4. 新决定替代旧决定时保留旧文件，并互相链接。

ADR 记录为什么这样设计，不代替实施计划、接口文档或运行手册。
