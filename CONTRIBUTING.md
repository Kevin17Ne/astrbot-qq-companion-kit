# 参与改进

这个包的目标是**能被改**。欢迎直接 fork 改完提 PR。

## 代码风格

- Python 3.11，异步优先
- 插件之间不要 `import main`（用 importlib 按路径加载）
- 阻塞调用用 `asyncio.to_thread`
- 配置类的东西放 `_shared/settings.json`，不要写死在代码里

## 提 PR 前

1. 保证自己那台机器能跑通（至少 PrivateChat 能回）
2. 日志里没有 Traceback
3. 改了行为的话，在 `docs/CONFIG.md` 里同步更新参数说明

## 不要提交

- `settings.json`（个人配置）
- 任何 `data/` 目录（聊天记录、记忆）
- 日志文件
