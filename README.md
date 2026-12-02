# viking-solo

单机专属工作知识库，不用每次开会话都给 AI 交代一遍背景，它都能自己找到～把本地项目、飞书文档和历史会话整理进本机 OpenViking，让 AI 每次对话自动召回你的工作上下文。

> Stop re-explaining yourself to AI: your docs, definitions and past decisions are recalled automatically.

viking-solo 是一套**单人、单机**的工作知识库搭法：把你本地的项目笔记、云文档和 Claude Code 历史会话整理进本机的 OpenViking，再通过 OpenViking 的 Claude Code 插件，让每次对话开始前自动召回相关上下文。

底座用的是**火山引擎开源的 [OpenViking](https://github.com/volcengine/OpenViking)**：面向 AI Agent 的上下文数据库，用 `viking://` 虚拟文件系统组织资料、记忆和技能，每层目录自动生成摘要，检索可以限定在某个子目录内。本仓库用的是它的开源自部署版（AGPLv3），没有用火山引擎的托管服务，数据全部留在本机。

viking-solo 不是一个新产品，而是在 OpenViking 之上的一组配置 + 脚本 + 踩坑记录，不修改 OpenViking 本身的代码。OpenViking 需要单独安装。

---

## 我在做什么

我是一名产品经理，日常大量用 Claude Code 写 PRD、跑数、做实验回收。痛点很具体：

- 资料散在三处：本地项目目录、云文档、过去几百轮 AI 会话
- 每开一个新会话，都要重新交代「我负责什么、这个口径是什么、上次怎么定的」
- AI 只能 grep 关键词，换个说法就找不到

目标：一个**只装我自己这部分**的知识库，跑在本机，每天自动更新，所有 Claude Code 会话共用。

## 我做了什么（真实效果）

| 项 | 规模 |
|---|---|
| 本地项目空间 | 17 个（只收 `.md`） |
| 个人记忆 / 技能文件 | 约 690 个 `.md` |
| 本人创建的云文档 | 约 190 篇，另有 81 个表格分块（按 500 行分块全量导入） |
| 引用文档 | 以一篇核心文档为种子，向下展开 2 层引用 |
| 历史 AI 会话 | 269 个会话 / 约 5.8 万条消息，提取出画像、事件、实体 |

检索验证：用 9 个真实问题测试，Top1 全部命中正确文档，相似度 0.81–0.90。

带来的增量：

- **云文档可检索**：不用再贴链接让 AI 一篇篇读
- **跨来源统一检索**：一次查询覆盖本地项目、记忆、云文档
- **语义检索**：换个说法也能找到
- **会话变经验**：历史会话里提取出「我负责什么」的画像，新会话启动自动注入
- **召回自动发生**：每次提问前插件自动检索，不依赖 AI 记得去查
- **每天自动更新**：定时增量同步

没解决的：召回内容可能过期（以当天同步为准），关键数字仍要回原文核对。

## 你想做，可以怎么做

### 架构

```
本地项目 .md ─┐
个人记忆 .md ─┤
云文档导出器 ──┼─> ov add-resource ──> OpenViking (127.0.0.1:1933)
AI 会话日志 ──┘      (每日增量)          ├─ embedding: 本地 Ollama bge-m3
                                          ├─ 摘要/记忆提取: 任意 OpenAI 兼容网关
                                          └─> Claude Code 插件：每次提问前自动召回
```

### 前置条件

- macOS，或 Linux（systemd），或 Windows 上的 WSL2（需开启 systemd）。自启和定时：macOS 用 launchd，Linux / WSL2 用 systemd user 服务

  | 平台 | 验证情况 |
  |---|---|
  | macOS | 真机 launchd：服务常驻、被杀后自动拉起、定时同步按时触发 |
  | Linux（systemd） | Ubuntu 24.04 真实 systemd：服务常驻、被杀后自动重启、重启机器后自动恢复、定时同步可执行 |
  | WSL2 | 与 Linux 走同一套 systemd 逻辑，尚未在 Windows 真机验证，欢迎反馈 |
- Python 3.10+、[uv](https://docs.astral.sh/uv/)、Node.js 18+
- [Ollama](https://ollama.com)
- 一个 OpenAI 兼容的 Chat Completions 接口，用于生成摘要和提取记忆

### 步骤

1. **装依赖**
   ```bash
   # macOS
   brew install ollama && brew services start ollama
   # Linux / WSL2（官方安装脚本会顺带注册 systemd 服务）
   curl -fsSL https://ollama.com/install.sh | sh

   ollama pull bge-m3
   uv tool install openviking
   ```
2. **写配置**：复制 `config/ov.conf.example` 到 `~/.openviking/ov.conf`，填你的网关地址和模型名；API key 写进 `~/.openviking/llm.key`（`chmod 600`），不要写进配置文件
3. **自检**：`openviking-server doctor`
4. **常驻服务**：`scripts/install-service.sh [HH:MM]` 按系统自动选择：macOS 装两个 launchd 任务，Linux / WSL2 装 systemd user 服务 + 定时器——服务常驻、每日同步（默认 11:30）。WSL2 先在 `/etc/wsl.conf` 写 `[boot]` `systemd=true` 并 `wsl --shutdown` 重启；没有 systemd 时脚本会提示改用手动启动 + cron
5. **配置你的数据源**：复制 `config/sources.example.json` 到 `~/.openviking/sources.json`，列出要导入的目录和云文档种子
6. **首次导入**：`scripts/daily-sync.sh`
7. **接入 Claude Code**：按 OpenViking 官方文档安装 `openviking-memory` 插件，然后把 `config/ovcli.conf.example` 里的插件开关合并进 `~/.openviking/ovcli.conf`

### 云文档导出器

`exporters/` 定义了一个很薄的接口：**输入文档清单，输出带 frontmatter 的 Markdown**。同步脚本只依赖这个接口。

你需要按自己的云文档平台实现它，可选方式：

- 用平台开放 API 自己实现（参考 `exporters/README.md` 里的接口约定）
- 如果是飞书，也可以直接用 OpenViking 官方的飞书直连：`ov add-resource <飞书 URL>`，配合应用凭证或 user token，详见 OpenViking 资源管理文档

仓库里的导出逻辑保留了几个设计：

- **按修改时间增量导出**，没改的文档跳过
- **表格全量导出、按 500 行分块**，每块带表头和「第 X–Y 行，共 N 行」
- **按引用逐层展开**：给定种子文档，向下抓 N 层引用，去重

### 主动提醒（发到你的任务工具）

每日同步末尾会做一次自检，发现需要你处理的事就提醒你，不用自己盯日志：

| 检查项 | 提醒里给的处理办法 |
|---|---|
| OpenViking 服务不通 | 重启服务的命令 |
| Ollama 不通 | 重启 Ollama |
| 云文档导出器检查失败（多半是登录过期） | 重新登录 |
| 有导入任务失败（只算近 24 小时、没被后续成功重试覆盖的） | 查看失败原因的命令 |
| 有任务卡在 running / pending 超过 30 分钟 | 查看是哪个任务 |
| OpenViking 有新版本 | 已自动预检（临时环境装新版 + 起服务验证），升级仍手动确认 |
| 偏好记忆又出现了 | 检查记忆类型白名单 |
| 数据超过 5GB | 清理临时目录 |

通道：

- **桌面通知**：macOS 用系统通知，Linux 用 `notify-send`（没有就跳过；服务器 / WSL2 建议配下面的任务工具通道）
- **你的任务工具**：在 `sources.json` 的 `notify.command` 填一个命令，`scripts/notify.py` 会按 `<命令> <标题> <正文>` 调用它。参考 `exporters/notify_task_example.sh`，把它换成调用你日常用的任务 / IM 工具的创建任务接口
- **去重**：同一问题只在首次出现时提醒一次，问题消失后再发一条「已恢复」
- **待办清单**：同时写到 `~/.openviking/logs/attention.md`

我自己用的是工作 IM 自带的任务功能：给自己建一个任务，截止时间设在 5 分钟后并加到点提醒——自己建给自己的任务创建时不推送，到点才提醒。

### 经验记忆（0.5.7+，可选）

OpenViking 0.5.7 起可以从历史会话提炼三类执行记忆：`cases`（任务签名 + 评分标准）、`trajectories`（完整执行链）、`experiences`（可复用的条件-动作经验）。开启需要两处配置同时生效：

```json
"server": {
  "user_config_defaults": { "memory_policy": { "memory_types": ["profile", "events", "entities", "experiences"] } },
  "agent_evolution": { "enabled": true }
}
```

只加 `experiences` 不够：`agent_evolution.enabled` 默认 `false`，不开则整条经验链路不跑；而只写 `cases` / `trajectories` 也不会生效——不含 `experiences` 时它们会被忽略。两处都开，`experiences` 会自动带出 `cases` 和 `trajectories`。

实际表现：带工具调用、失败重试的任务才产出 case 和 trajectory，纯问答只产 events；同一个 case 出现第二条轨迹后才会提炼 experience。开启后每次会话提交会多一轮 VLM 分析，用便宜模型时成本可接受。

## 设计取舍

| 选择 | 原因 |
|---|---|
| 本地文件是原件，OpenViking 只做检索层 | 现有的 git、备份、手写规则不受影响；OpenViking 坏了也不丢数据 |
| 只导入 `.md` | 项目目录里的 csv/pkl/sql 是原始数据，送去摘要没意义还烧钱 |
| 插件关闭 auto-capture | 每轮自动写入会产生大量重复、互相矛盾的记忆；会话沉淀改由每日同步批量做 |
| 记忆类型默认只保留 profile / events / entities | 偏好类记忆最容易和你手写的规则打架，以手写规则为准；执行类记忆（0.5.7 起）按需开，见上文 |
| 摘要模型不用你日常对话的那个额度 | 批量导入会并发调用，会把额度打满，连带日常使用被限流 |

## 踩过的坑

见 [docs/pitfalls.md](docs/pitfalls.md)。

## 目录

```
config/      配置模板（不含任何密钥）
scripts/     服务启动、每日同步、会话导入、自启安装（launchd / systemd）
exporters/   云文档导出器接口与说明
docs/        踩坑记录
```

## 致谢

- [OpenViking](https://github.com/volcengine/OpenViking)：火山引擎开源的 AI Agent 上下文数据库，本方案的全部存储、检索、记忆提取和 Claude Code 插件都来自它。使用前请阅读其 [文档](https://docs.openviking.ai) 和许可证（主项目 AGPLv3）。
- [Ollama](https://ollama.com) 与 [BGE-M3](https://huggingface.co/BAAI/bge-m3)：本地 embedding。
