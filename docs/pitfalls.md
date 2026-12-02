# 踩过的坑

按踩到的先后顺序记录。环境：OpenViking 0.5.x，单机 dev 模式。

## 1. 批量导入别用你日常对话的模型额度

导入时 OpenViking 会给每个目录、每个文件生成摘要，十几个导入任务会并发调用 VLM。如果它和你日常用的 AI 共用一个额度，额度会被打满，日常对话跟着被限流。

**做法**：摘要/记忆提取单独配一个网关或模型，便宜、快的模型就够用。

## 2. 只导入 `.md`

项目目录里常有大量 csv、pkl、sql、日志。全量导入会把原始数据送去摘要，又慢又没用。

**做法**：`ov add-resource <dir> --include "*.md" --ignore-dirs "node_modules,.git,dist,build"`

## 3. dev 模式下取消不了任务

dev 模式下 ROOT 调 `ov task cancel` 会报 `PERMISSION_DENIED`。重启服务也没用，任务存在持久化队列里，启动后会恢复执行。

**做法**：导入前先确认范围。真要中止，停服务后把 `data/` 目录移走，再起一个空库。

## 4. ingest 的 `paths` 填根目录

会话导入配置里的 `paths` 会被自动拼上 `*/*.jsonl`。写成 glob 会匹配 0 个会话，dry-run 显示 `0 sessions` 而不是报错。

```json
"paths": ["/path/to/sessions-root"]
```

## 5. dev 模式下 Admin API 不可用

想用 `PATCH /api/v1/admin/accounts/.../users/.../settings` 设记忆类型白名单，dev 模式会返回 `PERMISSION_DENIED`。

**做法**：写在 `ov.conf` 的 `server.user_config_defaults.memory_policy` 里，作为默认策略：

```json
"server": {
  "user_config_defaults": {
    "memory_policy": { "memory_types": ["profile", "events", "entities"] }
  }
}
```

注意：策略只影响之后的提交，已经提取出的记忆要手动删。

## 6. 云文档搜索接口有条数上限

按 owner 搜索「我创建的文档」时，结果恰好停在 200 条，很像被截断。

**做法**：用「遍历云盘目录」再拉一份完整清单对比。我这里两边只差 1 篇，200 是巧合，但不对比就不知道。

## 7. 拿不到「我编辑过的文件」

云文档 API 一般只给 owner 和修改时间，不给「谁编辑过」。按「最近打开过」筛会混进大量只读资料和无关内容。

**做法**：换个思路，选一篇能代表你工作的核心文档做种子，导入它引用的文档，再往下一层。范围可控、相关性高。

## 8. 表格别塞进一个文件

两万行的表格做成一个 Markdown，摘要和向量都会失真，检索命中不到具体那一段。

**做法**：按 500 行分块，每块重复表头，并写明「第 X–Y 行，共 N 行」。

## 9. 导入会留下上传缓存

每次 `add-resource` 都会把源目录打包放进 `data/temp/upload/`，任务完成后不会自动删。我这里一次全量导入留下了约 700MB。

**做法**：同步脚本最后等所有任务完成，再清空这个目录。

## 10. 自动提取的偏好记忆大量重复

从历史会话里提取出的偏好，常见同一主题的中英文两份，或者同一个人存在两个身份目录下。

**做法**：如果你已经有手写的规则/偏好体系，就别让 OpenViking 存偏好，见第 5 条。

## 11. 召回压缩会让 Claude Code 的提问钩子超时

插件对 Claude Code 默认开启召回压缩（`recallCompress=auto`）：召回本身不到 1 秒，之后它会另起一个 `claude -p --model haiku` 子进程压缩结果。如果你的 Claude Code 走的是自定义网关或代理，这个子进程用的是默认的 `claude` 配置，往往调不通，会一直挂到超时。我这里实测卡了 110 秒，超过 UserPromptSubmit 钩子的 60 秒上限，报 `UserPromptSubmit hook timed out after 60s`，召回结果也被丢弃。

**做法**：在 `ovcli.conf` 的 `plugin.claude_code` 里加 `"recallCompress": "off"`，钩子耗时降到 0.3 秒以内。召回仍受 token 预算限制，关掉压缩影响很小。别去调大 `hooks.json` 的 `timeout`：那只会让每次提问多等，且该文件在插件缓存目录里，升级就被覆盖。

排查方法：设 `OPENVIKING_DEBUG=1`，手动把一段 JSON 喂给 `auto-recall.mjs`，看 `~/.openviking/logs/cc-hooks.log` 停在哪个 stage；出现 `host_compressor_failed` 且 `timedOut: true` 就是这个问题。

## 12. 任务返回的 `token_usage` 是会话累计值

每次 commit 把本次用量 `+=` 进会话 `.meta.json`，任务结果里的 `token_usage` 不是本次用量。

**做法**：看单次用量用前后两次任务相减。否则会把多 archive 会话的历史累计误判成这一次超限（我曾据此误判 `reasoning_effort` 没生效）。

## 13. 任务 completed 不代表目录摘要生成了

目录摘要是异步生成的，导入任务 completed 时仍可能存在占位摘要。判据：`.overview.md` 的内容是 `[Directory overview is not generated]`。

**做法**：`ov reindex <uri> --mode semantic_and_vectors --force` 逐资源串行补。不加 `--force` 会因 fingerprint 未变直接跳过（`rebuilt=0`），看起来像成功了其实没重建。

## 14. 只重导个别会话

`ingest backfill` 没有按会话过滤的参数，而 `--reset` 会删除并重建它扫到的每一个会话。

**做法**：建一个临时 staging 目录只放目标的 `.jsonl`，复制一份 `ov.conf` 只改 `ingest` 的 `paths`，用 `OPENVIKING_CONFIG_FILE` 指向它；先 `--dry-run` 确认命中的会话数，再 `--reset`。

## 15. 推理模型默认开思考，会吃光输出预算

部分推理模型默认开启思考，思考 token 计入输出上限。实测思考占输出 84%，撞上 32768 截断，表现为记忆提取失败 `finish_reason='length'`。

**做法**：`vlm.reasoning_effort: "none"` 实测归零（设 `low` 只减约三分之一）。不同网关对该参数支持不一，改完用一个短会话确认提取正常。

## 16. 锁租约错误（0.5.6 及以前）

`invalid lock request: owned lease capability does not match ref`：单用户、两个导入前后脚提交也会触发（上游 #8406，修复 PR #8422）。

**缓解**：导入加 `--wait` 串行 + `storage.agfs.pathlock.lock_expire_secs: 120`。0.5.7 起 SQLite 写入改为串行化，升级后连续导入多个包未再复现。

## 17. 网关风控拦截的失败不要重试

部分网关对内容敏感的会话直接返回 441 `risk_control`，按内容拦截，重试永远无效。

**做法**：失败统计跳过这类（`scripts/count_failed.py` 已过滤），否则每天都会提醒一个修不好的任务。

## 18. 经验记忆（0.5.7+）两个开关缺一不可

`memory_types` 里包含 `experiences` 时会自动激活 `cases` 和 `trajectories`；但 `server.agent_evolution.enabled` 默认是 `false`，不打开则经验分支完全不跑，只按普通方式提取。

```json
"server": {
  "user_config_defaults": { "memory_policy": { "memory_types": ["profile", "events", "entities", "experiences"] } },
  "agent_evolution": { "enabled": true }
}
```

生效判据：commit 任务返回 `effective_memory_types` 含 `cases` / `experiences` / `trajectories`，且 `agent_evolution_enabled: true`。实测：带工具调用和失败重试的任务才产出 cases + trajectories（含 Task Signature / Rubric / 执行链），纯问答只产 events；EXP 需要同一个 case 的第二条轨迹做新旧对比才会提炼，单次任务只有 trajectory。
