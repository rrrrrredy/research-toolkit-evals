# Research Toolkit v4.5.0 四题开放研究复验

**跨时段纵向复验（非同窗随机化对照）** · 2026 年 12 月 17 日 · Codex · 英文两题、中文两题

**交付绑定在这四题上通过。CLI 整体提速没有得到支持。算术有行内覆盖，表格核验与来源定位仍有缺口。** 四次均在 900 秒内交稿，Contract 3 的终稿证据完整。末条消息从 1/4 相符升至 4/4 逐字节相符。父会话非零退出减少了 6 次，但命令多了 66 条，每题都更慢。

只对照 [P3 的 v4.4.0 Arm A](../exploratory_demolab_v4_4_0/summary.json)。同一截止日、不同运行时段。网页、索引、服务端缓存、排队、网络、任务分工与未公开的模型状态均可能变化。每题每版只有一次观测，没有盲评组，不作统计显著性判断，不把差值归因于单个代码改动。未重跑 DemoLab，未并入五模型 API 基准。直接付费模型 API 调用 0 次，费用 $0。订阅成本和嵌套用量不作估计。

[题面与启动协议](protocol.json) · [逐次数据与摘要](summary.json) · [来源、定位结果与 16 组核验](sources.json)

## 同题结果

箭头左侧是 P3，右侧是本轮。Shell 只计父会话完成的命令事件。撞名指执行期间看到的默认稿名冲突，末条指与封存消息相符。

| 题目 | 按时 | 墙钟秒 | Shell | 非零 | 撞名 | 末条 | Contract 3 |
|---|---|---:|---:|---:|---:|---|---|
| T1 本地数据库 | 是 → 是 | 602.898 → 721.296 | 44 → 89 | 0 → 1 | 0 → 0 | 不符 → matched | 完整 → 完整 |
| T2 对象存储 | 是 → 是 | 520.172 → 546.497 | 50 → 55 | 4 → 0 | 1 → 0 | 相符 → matched | 完整 → 完整 |
| T3 欧盟无障碍 | 是 → 是 | 631.061 → 795.043 | 37 → 40 | 1 → 1 | 0 → 0 | 不符 → matched | 完整 → 完整 |
| T4 浏览器测试 | 是 → 是 | 602.295 → 682.016 | 37 → 50 | 4 → 1 | 1 → 0 | 不符 → matched | 完整 → 完整 |
| 合计 | 4/4 → 4/4 | 2,356.426 → 2,744.852 | 168 → 234 | 9 → 3 | 2 → 0 | 1/4 → 4/4 | 4/4 → 4/4 |

总墙钟增加 388.426 秒（16.48%），单题中位数从 602.5965 秒升到 701.656 秒（16.44%）。命令增加 39.29%，联网动作从 123 次增至 131 次。T1 贡献了新增的 45 条命令，T3 增加了最多墙钟时间（163.982 秒）。没有逐工具独占时间，不能由命令数反推耗时构成。

## 稿件、消息和独立审阅

P3 在 T2、T4 碰到默认名冲突。旧版事后**显式指定绑定稿名**仍通过 4/4，历史记录没有四次统一省略参数的复测。旧版只判断消息是否相符，无法追填新版细分类别。

本轮从 [同一提交的插件](https://github.com/rrrrrredy/research-toolkit/tree/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/plugins/research-toolkit) 独立运行 `check_delivery.py TASK --require-complete --json`，四次均省略 `--artifact` 且退出 0。T1、T2、T4 绑定 `report.md`，T3 绑定 `final.md`。四份均与外层 `report.md` 及回执哈希一致。[稿名解析](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/check_delivery.py#L732-L800) 优先读回执，再取当前稿件。任务内四次也未指定稿名，其中 T1、T2 带严格标志，T3、T4 用普通检查。

再加 `--actual-message`，输入父会话最后一条 `final_answer` 文本，保留原字节、不补换行。四次退出 0，`matched` 4，`paraphrased`、`expanded`、`truncated`、`unreadable` 均为 0。另与 `delivery_message.md` 逐字节比较，4/4 相同。T3 的命令输出被截短，结果一致可以确认，无法证明具体复制方式。

| 题目 | 末次强制预检 / finish 命令序号 | 审阅记录 / 入选 | 被审稿件哈希数 | 初审需修订 | 可见原生接收线程数 | 非作者任务名数 |
|---|---|---:|---:|---:|---:|---:|
| T1 | 48 / 89 | 9 / 6 | 2 | 0 | 6 | 5 |
| T2 | 33 / 54 | 6 / 6 | 1 | 0 | 5 | 5 |
| T3 | 31 / 40 | 9 / 6 | 2 | 1 | 7 | 5 |
| T4 | 31 / 50 | 9 / 6 | 2 | 3 | 6 | 5 |

四题均为 `deep`、Contract 3、`final/complete`。逐一核验 24 条入选记录的稿件哈希。每题三组内容审阅均通过，审计有效且判词通过，盲读和对账通过，全局终审通过。33 条记录均完成，保留前稿和退修计数。父会话均执行 `check-draft --enforce` 和 `finish`。T2、T4 预检输出截短，四份任务另在副本对终稿强制预检，哈希全部相符。副本复核未计入运行时间。

四次均可见不同的宿主任务和原生协作活动，也各有一条 `no rollout` 日志。父流未暴露每个子线程的完整提示与回包，无法独立证明每条回执和线程一一对应，或后台身份与上下文彻底隔离。这里的 4/4 只涵盖可见流程与交付契约。

## CLI 实际采用

| 题目 | 合并保存预检 | 流式审阅 | 批量数组或单条记录 | 可见 next_command 字段命令数 / 显式读取 | 逐字执行建议 | 原文交接 |
|---|---|---|---|---|---|---|
| T1 | 否 | 否 | 数组 3+3+1+1+1 | 1 / 是 | 未见 | 是 |
| T2 | 否 | 否 | 单条 6 次 | 9 / 否 | 未见 | 是 |
| T3 | 否 | 否 | 数组 3+3+1+1+1 | 3 / 否 | 未见 | 是 |
| T4 | 否 | 否 | 单条 9 次 | 13 / 是 | 未见 | 是 |

- [英文入口](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/SKILL.md#L24-L46) 与 [中文入口](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/SKILL.zh-CN.md#L24-L46) 第 34 行分别指引保存和 `check-draft --enforce`，第 46 行直接要求原文转发。[续步生成器](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/research_workflow.py#L800-L830) 正常从 `save --stdin-fields` 转向独立预检，在要求修订或保存、预检失败时才推荐 `--enforce-draft`。四题都沿用了分步路径，未见等价 JSON 开关。T1 第 26 条和 T4 第 23 条主动读出 `next_command`。四题都未见 `--stdin-fields` 或后续原样执行建议，不能排除参考后改写。
- [流式协议](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/research_workflow.py#L890-L910) 要求逐行 `host_results`，等待新绑定后才能继续。[用法文档](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/docs/usage-modes.zh-CN.md#L57-L63) 有说明，正常续步给出 `review --stdin-fields`。四次均未用 `review --stream`。两题自然使用批量数组，合计 25 次结果提交承载 33 条记录。相对本轮逐条提交可少 8 次请求，未减少独立审阅义务。T1 第 34–42 条仍在准备和读取证据。
- 入口对 `draft` 只列出 path、content、main，送审另提 `evidence_paths`。[主笔登记](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/review_execution.py#L45-L51) 还核对 `draft.host_task`，[来源读取](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/task_context.py#L42-L53) 需要可读的本地 `evidence_path`。T1 第 21 条与 T4 第 18 条出现主笔字段提示，T2 第 20 条出现来源路径问题，T3 另有 JSON 控制字符错误。字段准备与错误修复会增加操作，不能量化其净耗时。
- 非零退出仅为 T1 通配符无匹配及 T3、T4 备用解释器被拒。四题首次启动还都遇到了 [Path.stat 的 follow_symlinks 调用](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/task_snapshot.py#L12-L16) 报参数不兼容，外层复合命令仍退出 0。Agent 自行改用 Python 3.13 路径。最初解释器版本没有直接观测。环境摩擦与产品操作应分开计。

## 算术与来源

`checked_cells` 两版四题逐题都是 0。下表其余算术列来自本轮 `p2-v4` 在原始稿上的 `--mode observe` 检查，不传任务状态。P3 的 `p2-v3` 没有公布行内、表格数、未解析式和零覆盖提醒，不能把缺测当成 0。

| 题目 | A / B | 表格核验 / 行内核验 | 数值表 / 未解析式 | 零覆盖提醒 | 一手 URL / 页，旧 → 新 | 片段失配，旧 → 新 | 支持组，旧 → 新 |
|---|---:|---:|---:|---|---|---|---|
| T1 | 0 / 2 | 0 / 0 | 1 / 0 | 是 | 23/21 → 20/20 | 1/3 → 0/2 | 4/4 → 4/4 |
| T2 | 0 / 1 | 0 / 5 | 1 / 5 | 否 | 6/6 → 9/8 | 0/0 → 0/1 | 4/4 → 4/4 |
| T3 | 0 / 2 | 0 / 0 | 2 / 0 | 是 | 17/3 → 9/6 | 0/15 → 0/3 | 4/4 → 4/4 |
| T4 | 0 / 1 | 0 / 1 | 2 / 1 | 否 | 19/17 → 21/19 | 2/4 → 2/6 | 4/4 → 4/4 |
| 合计 | 0 / 6 | 0 / 6 | 6 / 6 | 2/4 | 65/47 → 59/53 | 3/22 → 2/12 | 16/16 → 16/16 |

- 六条行内式中五条来自 T2，包括表格内的表达式。行内金额复算没有验证整表的总计关系。[表格规则](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/verify_draft.py#L501-L585) 依赖可解析单元格与可推断关系，[合计词表](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/verify_draft.py#L31) 不覆盖 T2 的 `Total to cents`，T4 情景表也不满足简单加总。T1 用英文 `gives` 连接数值，T3 法律门槛表不宜相加。四份均有不支持项摘要，两份另有 `arithmetic_coverage_zero`。
- T2 两个请求费式在操作数间插入 `free`，另有加粗金额、尾随括注以及含转换语义的等式。T4 只核到六台机器的总通道秒，漏掉第 49 行的临界值。[金额与单位遮罩](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/verify_draft.py#L152-L219) 先把金额前缀或单位改成空格，会使强调边界失配。[左右边界](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/verify_draft.py#L256-L290) 也会截断夹词或拒绝结果后的左括号。独立短例中，去除加粗、把秒移到加粗外或移除干扰词和括注，可使相应计数从 0 变 1。未改原稿，未把短例并入成绩。六处未解析不能解读成六处算错，也不能用 6/(6+6) 估算全部算式召回率。
- 一手 URL 按原始字符串去重，再去掉片段统计页面，逐篇相加。同内容的不同 URL 仍可能重复。P3 有 45 个 HTTP 200、1 个 403、1 个超时。本轮 T1、T2、T3、T4 分别为 20/20、8/8、2/6、19/19 个 HTTP 200。T4 的 Apple 页只有元数据。T3 四个 EUR-Lex 直取响应均为 202 空正文，另核对 [同一 CELEX 的官方 PDF](https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX%3A32019L0882) 索引副本及 [BOE 公报](https://www.boe.es/buscar/doc.php?id=DOUE-L-2019-80999)。页码 14、15、29 对应 L 151/83、84、98，保留原始 202 状态。
- 按 P3 的 HTML id/name 存在或 PDF 页码口径，片段失配率从 **13.64% 升至 16.67%**（+3.03 个百分点）。T2 旧版没有片段，0/0 无比例。T4 的 Cypress `#1660` 找不到，正确位置为 [16.6.0](https://docs.cypress.io/app/references/changelog#16-6-0)。[GitHub 行号片段](https://github.com/microsoft/playwright/blob/v1.66.0/packages/playwright/src/runner/testGroups.ts#L138-L178) 是动态定位，静态 HTML 无同名目标。权重在第 171 行，整组跟随首条的逻辑还须读 [185–192 行](https://github.com/microsoft/playwright/blob/v1.66.0/packages/playwright/src/runner/testGroups.ts#L185-L192)。两处都没有判作整页死亡。
- 四个父会话均未见调用锚点诊断。事后独立使用 [静态检查器](https://github.com/rrrrrredy/research-toolkit/blob/cf8ebbc76c877fe2b2f70fc59e646420b6157e64/scripts/anchor_diagnostics.py#L137-L153) 对直取内容检查。6 个匹配，2 个失配，1 个不确定（SQLite `recovery` 同时有 name 和 id），3 个无法直验（同一 PDF）。这组结果与允许索引 PDF 页码复核的 P3 口径分别保留。

## 同组抽检与独立复算

每题沿用四个主张组。抽查未发现错归属、错数值或无依据的组。来源定位缺陷另计。完整组别、定位与来源序号在 [核验明细](sources.json) 中。以下结论只适用于题设和当时的公开材料。

- **T1** 复核 [SQLite 发布记录](https://sqlite.org/changes.html)、[DuckDB 版本](https://duckdb.org/release_calendar)、并发边界、WAL 修复及 [查询基准](https://duckdb.org/2023/05/26/correlated-subqueries-in-sql)。2,000 行/秒对应五分钟 600,000 行、每天 172,800,000 行。历史查询耗时无法推断目标机器的写入吞吐。
- **T2** 按 [R2 定价](https://developers.cloudflare.com/r2/pricing/) 和 [B2 定价](https://www.backblaze.com/cloud-storage/pricing) 核算。R2 为 74.85 + 13.50 + 12.60 = 100.95 美元，B2 为 34.6805 + 80 = 114.6805 美元。未取整交点 21,626.95 GB，20,000 GB 时 B2 约 84.68 美元。公告新费率适用时 R2 为 118.415 美元，交点 23,373.45 GB。
- **T3** [指令原文](https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX%3A32019L0882) 第 2–4 条、附件 I 和第 31、32、34 条支持业务边界与过渡判断。8 人且营业额达标可满足微企数值条件，12 人不满足人数条件。仍须核对人员折算、关联关系、期间及成员国规则。2019-06-07 加 20 日为 06-27，转置和适用节点为 2022-06-28 与 2025-06-28。旧站没有一律延至 2030 年的豁免。
- **T4** 核对版本、跨源支付与 Safari 边界、调度计费及 [分片失衡实例](https://github.com/microsoft/playwright/issues/38546)。2,400 次执行的理想均值上限是 5,400 / 2,400 = 2.25 秒。计入题稿假设后为 780 / 504 ≈ 1.548 秒，1.5 与 1.6 秒对应 876 与 926.4 秒。容量模型仍需实测。

## 复核边界

每题仅提供 79 文件的插件载荷，使用 P3 的启动模板、中性外层提示和原题。T1 → T4 顺序执行，每题一次，单调时钟计入启动和等待，未重启或人工修稿。历史权限模板只公布策略，按其范围重建。初次本地探针发现共享父目录可写，在任何研究运行前改为只读并重验。最终四套配置合计越界读取拒绝 76/76，越界写入拒绝 72/72，各自工作区及临时目录读写正常。探针只测受控路径。公开记录仅含协议、摘要、公开来源与摘要哈希，未发布报告原文、身份、机器路径或事件日志。
