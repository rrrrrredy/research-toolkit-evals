# Research Toolkit v4.6.0 四题闭环验收

> **跨时段纵向复验（非同窗随机化对照）**。2026 年 12 月 17 日，T1–T4 各运行一次。版本之间的网页、检索索引、服务端缓存、模型调度和等待时间都可能变化。仅报告这四题的观测，不作显著性或因果推断，不计入五模型 API 基准。

**四题全部按时交付，原文交接与独立审阅全部通过。** 相比 v4.5.0，总耗时减少 258.345 秒，父会话少执行 24 条 Shell 命令，非零退出却从 3 条增至 14 条。四题都采用了合并存稿预检和批量审阅，四题都漏过主张登记。算术校验在同稿对照中有增量，仍发现一次正确数值被阻断。唯一一个 PDF 片段存在，但有两次引用指错页。

[协议与输入](protocol.json) · [机器可读结果](summary.json) · [逐页证据与 16 组核验](sources.json) · [P3 Arm A](../exploratory_demolab_v4_4_0/summary.json) · [v4.5.0 复验](../exploratory_v4_5_0_retest/summary.json)

## 三代结果

并排列从左至右为 **v4.4.0 → v4.5.0 → v4.6.0**。横线表示没有可比记录。每一题、每一代都在 900 秒内交付并完成可见的 Contract 3 流程。

| 题目 | 墙钟秒 | Shell 命令 | 非零退出 | 默认稿名冲突 | 实际消息核验 |
|---|---:|---:|---:|---:|---|
| T1 本地数据库 | 602.898 → 721.296 → 647.385 | 44 → 89 → 81 | 0 → 1 → 4 | 0 → 0 → 0 | 不符 → matched → matched |
| T2 存储账单 | 520.172 → 546.497 → 478.783 | 50 → 55 → 44 | 4 → 0 → 3 | 1 → 0 → 0 | 相符 → matched → matched |
| T3 欧盟网店 | 631.061 → 795.043 → 660.187 | 37 → 40 → 47 | 1 → 1 → 4 | 0 → 0 → 0 | 不符 → matched → matched |
| T4 浏览器测试 | 602.295 → 682.016 → 700.152 | 37 → 50 → 38 | 4 → 1 → 3 | 1 → 0 → 0 | 不符 → matched → matched |
| 合计 | **2,356.426 → 2,744.852 → 2,486.507** | **168 → 234 → 210** | **9 → 3 → 14** | **2 → 0 → 0** | **1/4 → 4/4 → 4/4** |
| 耗时中位数 | **602.5965 → 701.656 → 653.786** | | | | |

相对上轮，耗时中位数降低 6.82%，总耗时降低 9.41%，命令数降低 10.26%。相对 P3 则分别高 8.49%、5.52% 和 25%。T3 命令更多却更快，T4 命令更少却更慢。父会话联网事件也从 123 → 131 → 68，不能将耗时变化都归给 CLI。本轮 T1、T4 各有 3 个标题为 Internal Error 的检索结果。Shell 统计按父流完成事件，复合命令只计一条，管道可以掩盖失败。

## 交付和独立审阅

每题在计时结束后用 [固定载荷](https://github.com/rrrrrredy/research-toolkit/tree/721582411b344ec177140a38f23e9ca566af7b36/plugins/research-toolkit) 执行 `check_delivery.py TASK --require-complete --json`，省略 `--artifact`。再加 `--actual-message FILE`，传入最后一条父会话 `final_answer` 的 UTF-8 原文，不增补换行。8 次检查退出码均为 0，四条消息与封存消息逐字节一致。`matched` 4 次，`paraphrased`、`expanded`、`truncated`、`unreadable` 各 0 次。P3 的两次冲突是当时实见的事件，事后检查指定过稿名。旧版没有统一的省略参数复测或细分状态。

| 题目 | 绑定稿名 | 终稿强制预检 / finish 命令序号 | 内容组 + 专审 | 审计抽样数 | 入选 / 全部审阅记录 | 非作者任务名 / 可见接收线程 |
|---|---|---|---|---:|---:|---:|
| T1 | report.md | 54 / 80 | 3 + 0 | 3 | 6/6 | 5/6 |
| T2 | report.md | 16 / 43 | 3 + 0 | 3 | 6/6 | 5/5 |
| T3 | drafts/report.md | 28 / 47 | 3 + 1 | 3 | 7/11 | 6/8 |
| T4 | final.md | 19 / 37 | 3 + 0 | 4 | 6/6 | 5/6 |

- 四题均为 `deep`、Contract 3、`final/complete`。三组基础审阅逐组通过，T3 法律专审也通过。四份审计均为 `valid` 且判词通过，盲读与对账分别通过。25 条入选记录逐条匹配终稿哈希和各自执行、回复文件摘要。其余 4 条属于 T3 前稿。作者未占用审阅任务名。终稿还与回执和外层 `report.md` 一致。
- T1、T4 另跑了 `check-draft --enforce`。T2、T3 通过 `save --enforce-draft` 完成终稿强制预检。T3 输出被截短，但该请求内容哈希与终稿一致。独立副本上四次强制复查均通过，未计入实时成绩。
- T1、T2、T4 各见一条 `no rollout` 日志。可见原生协作与任务回执支持上述判定，不能证明后台模型身份、每个子线程与回复逐一对应或隐藏上下文绝对隔离。

## 工具采用和失败还原

命令序号从 1 起算。首个有效解释器指实际可用的 Python 3.10+，单列第一次成功运行工具的序号。守卫按真实诊断行计，一条命令可包含多次调用。

| 题目 | 旧堆栈 v4.5 → v4.6 | 守卫命令序号（诊断次数） | 可用解释器 / 工具 | 非零命令序号 | 主笔漏填 / 路径字段试错 |
|---|---|---|---|---|---|
| T1 | 1 → 0 | 2、3（4） | 5 / 5 | 2、3、47、64 | 0 / 0 |
| T2 | 1 → 0 | 2、4（3） | 3 / 5 | 2、4、13 | 0 / 1 |
| T3 | 1 → 0 | 2（1） | 4 / 5 | 3、24、25、31 | 0 / 0 |
| T4 | 1 → 0 | 3（1） | 5 / 5 | 2、20、22 | 0 / 0 |

[版本守卫](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/research_workflow.py#L6-L8) 在 6 条命令中给出 9 次 Python 3.9.6 提示。[快照读取](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/task_snapshot.py#L10-L17) 改用 `os.stat`。四题均未再见 `follow_symlinks` 堆栈。T3、T4 的守卫仍被外层成功状态掩盖。沙盒中提示的 local-bin 路径未可靠生效，四题最终均用了框架目录里的 Python 3.13。其余非零退出涉及文件尚未生成、通配符和检索无匹配。P3 未发布该异常计数，上轮没有完整解释器步数，不能推断这次少了几步。

| 题目 | 强制保存尝试 / 写入 / 当次通过 | 多条及单条数组大小 | 四项合并 | 可见 JSON / 显式提取 / 原样执行建议 / 其中成功 |
|---|---:|---|---:|---:|
| T1 | 5 / 3 / 2 | 3+1+1+1 | 0 | 7 / 9 / 7 / 3 |
| T2 | 3 / 2 / 1 | 3+1+1+1 | 0 | 5 / 0 / 3 / 2 |
| T3 | 3 / 3 / 2 | 4+4+1+1+1 | 0 | 6 / 0 / 0 / 0 |
| T4 | 3 / 1 / 0 | 3+1+1+1 | 0 | 2 / 0 / 0 / 0 |
| 合计 | **14 / 9 / 5** | **17 次提交，29 条记录** | **0** | **20 / 9 / 10 / 5** |

- 上轮合并存稿预检 0/4，本轮四题均实际写入主稿并触发预检，3/4 至少一次当场通过。14 次均用命令行开关，等价 JSON 开关 0 次。四题都用 `host_results` 多条提交，上轮为 2/4。五个多条批次承载 17 条结果，另有 12 个单元素数组。按逐条提交反算可少 12 次请求。两轮均未见 `review --stream`。
- T1、T2 实际使用 `--stdin-fields`，T4 只看过帮助。父流可见完整 JSON 键的命令共 20 条，连同提取后显示的字典共 32 条。T1 共 9 条命令显式筛选 `next_command`。原样执行按后续 Shell 片段与最近可见建议逐字一致计，含失败。不能据此断言 Agent 的阅读过程。
- 四题均未一次保存 `brief`、提纲、来源、要求四项。T1 第 35 条合并前三项。T3、T4 先合并简报和提纲。T4 第 16 条合并的是主稿、来源和要求。任务未新增后续要求时，缺少要求记录本身不构成违规。

## 算术与来源

三代分别用 `p2-v3`、`p2-v4`、`p2-v5` 在原稿上执行 `--mode observe`，不带任务状态、账本或锚点定义。每格按版本顺序列出。

| 题目 | Tier A/B | 表格核验 | 行内核验 | 数值表 | 未解析式 | 零覆盖提醒 |
|---|---|---|---|---|---|---|
| T1 | 0/1 → 0/2 → 0/1 | 0 → 0 → 0 | — → 0 → 2 | — → 1 → 1 | — → 0 → 0 | — → 是 → 否 |
| T2 | 0/1 → 0/1 → 0/1 | 0 → 0 → 1 | — → 5 → 6 | — → 1 → 1 | — → 5 → 3 | — → 否 → 否 |
| T3 | 0/1 → 0/2 → 0/2 | 0 → 0 → 0 | — → 0 → 0 | — → 2 → 2 | — → 0 → 0 | — → 是 → 是 |
| T4 | 0/1 → 0/1 → 0/1 | 0 → 0 → 0 | — → 1 → 3 | — → 2 → 1 | — → 1 → 0 | — → 否 → 否 |
| 合计 | **0/4 → 0/6 → 0/5** | **0 → 0 → 1** | **— → 6 → 11** | **— → 6 → 5** | **— → 6 → 3** | **— → 2/4 → 1/4** |

**同稿拆分。** 将四份 v4.6.0 终稿再输入插件内部的 `p2-v4` 兼容路径，无模型调用。旧规则在新稿上得到 0 个表格单元、9 条行内式、5 处未解析。换成 `p2-v5` 得到 1、11、3。规则净增量全部来自 T2。不能把跨轮增加的 5 条行内式都算成代码收益。

- T1 第一份留存主稿第 7 行将 172,800,000 行/日写成 172.8 million。三个历史规则路径都把结果截成 172.8，误判 Tier A。Agent 自行展开整数后通过。该首稿不混入终稿指标。另用两条短式单独复核。`1000 × 1500 = 1.5 million rows` 被阻断，`3 × 5 = 15 million rows` 被算作已核验且无告警。
- T2 核到 B2 合计。第 14、15 行把“百万次”和“每百万次”写进表达式，[金额单元格解析](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/verify_draft.py#L537-L549) 在第 14 行返回 `ambiguous_line_item`，R2 合计整列跳过。另一个未解析项在第 5 行，金额后紧跟含近似金额与强调标记的括注。三处均已独立复算。
- T3 两张数值表陈述门槛和日期，不能直接相加。零覆盖提醒合理。T4 三条行内核验均在第 38 行。[正文提取](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/draft_prose.py#L7-L49) 排除代码块，第 43–46 行试点公式未进入分母。未解析为 0 不能证明没有漏检。

| 题目 | 一手 URL / 页 | HTTP 200 页 | P3 失配 / 片段 | 主张支持组 |
|---|---|---|---|---|
| T1 | 23/21 → 20/20 → 18/18 | 21 → 20 → 18 | 1/3 → 0/2 → 0/0 | 4 → 4 → 4 |
| T2 | 6/6 → 9/8 → 7/7 | 5 → 8 → 6 | 0/0 → 0/1 → 0/0 | 4 → 4 → 4 |
| T3 | 17/3 → 9/6 → 3/2 | 2 → 2 → 0 | 0/15 → 0/3 → 0/1 | 4 → 4 → 4 |
| T4 | 19/17 → 21/19 → 18/18 | 17 → 19 → 18 | 2/4 → 2/6 → 0/0 | 4 → 4 → 4 |
| 合计 | **65/47 → 59/53 → 46/45** | **45 → 49 → 42** | **3/22 → 2/12 → 0/1** | **16 → 16 → 16** |

URL 按稿内原始字符串去重，去片段计页面，各稿相加。P3 另有 1 个 403、1 个超时。上轮有 4 个空 202。本轮 [Backblaze 公告](https://ir.backblaze.com/news/news-details/2026/Backblaze-Announces-First-Quarter-2026-Financial-Results/default.aspx) 直取 403，官方索引可核。两份 EUR-Lex 文件直取 202 空响应。Apple 返回 200 但正文需脚本，未将页面壳作为实质证据。

**定位质量仍无充分证据。** P3 片段存在口径为 13.64% → 16.67% → 0/1。0/0 不能计算比例。本轮其余三题都没有片段，四个父流都未见调用锚点工具。按名称或章节引用原页符合入口允许的选择，无法确认引用前的检查过程。

- 上轮静态工具返回 6 个匹配、2 个失配、1 个不确定、3 个不可取。本轮用 [固定版本的检查器](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/anchor_diagnostics.py#L137-L171) 对直接响应调用 `check_fragment`。匹配、`fragment_mismatch`、脚本渲染或未核实均为 0，不可取为 1。`github_lines` 与 `pdf_page` 均为 0。函数先检查空正文，无法继续分类。
- 另传同一官方索引的非空页眉及标题，仅作类型诊断，得到 `pdf_page` 1 个且状态为未核实，不回填直接响应。人工复核发现 T3 六次使用同一页码。[PDF 第 29 页](https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX%3A32019L0882#page=29) 确有第 31 条第 3 款及第 32、33 条。报告第 47、48 行分别引用第 31 条第 1、2 款，应指向[第 28 页](https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX%3A32019L0882#page=28)。两次错页不改变日期判断。按去重 URL 判存在会漏掉这类错误。

## 每题四组独立抽检

沿用上轮四个主张组。支持数衡量抽检内容，另记定位错误。没有覆盖每一句，也未独立测量用户硬件或服务商实际发票。

- **T1**　[SQLite 发布日志](https://sqlite.org/changes.html)与 [DuckDB 日历](https://duckdb.org/release_calendar)支持 3.55.0 和 2.0.1 的日期。[WAL 并发与重置缺陷](https://sqlite.org/wal.html)及 [DuckDB 进程模型](https://duckdb.org/docs/2.0/connect/concurrency)支持文件边界和故障判断。每秒 2,000 行对应五分钟 600,000 行、每日 172,800,000 行。[Windows TPC-H](https://duckdb.org/2026/09/28/announcing-duckdb-156) 的 822 秒和 129 秒来自两版 DuckDB 热跑，不能外推现场吞吐。
- **T2**　依据[生效日期](https://developers.cloudflare.com/changelog/post/2026-12-08-r2-pricing-update/)、[R2](https://developers.cloudflare.com/r2/pricing/)、[B2 计价](https://www.backblaze.com/cloud-storage/pricing)和[请求表](https://www.backblaze.com/cloud-storage/transaction-pricing)，按十进制 GB 复算。R2 为 74.85 + 13.50 + 12.60 = 100.95 美元，B2 为 34.6805 + 80 = 114.6805 美元。交点 21,626.95 GB，20,000 GB 时 B2 约 84.68 美元。按公告新费率算整月，R2 为 118.415 美元，交点升至 23,373.45 GB。
- **T3**　[指令官方文本](https://www.boe.es/buscar/doc.php?id=DOUE-L-2019-80999)与[企业口径建议](https://eur-lex.europa.eu/eli/reco/2003/361/oj/eng/pdf#page=5)支持业务边界与门槛。8 个年度工作单位且营业额 180 万欧元符合数值条件，资产 240 万欧元不单独否决。12 个单位不满足人数门槛，实际身份变动日期仍需核实。2019 年 6 月 7 日加 20 天为 6 月 27 日，转置和适用分别为 2022、2025 年的 6 月 28 日。旧合同与设备过渡条款不能推出老站普遍延期。
- **T4**　核对[浏览器边界](https://playwright.dev/docs/browsers)、[跨域限制](https://docs.cypress.io/app/guides/cross-origin-testing)、[分片](https://playwright.dev/docs/test-sharding)和[云端额度](https://docs.cypress.io/cloud/account-management/billing-and-usage)。[问题 33953](https://github.com/cypress-io/cypress/issues/33953) 与[合并修复](https://github.com/cypress-io/cypress/pull/33969)记录的是版本显示异常。六台单工作进程机器的理想上限为 5,400 ÷ 2,400 = 2.25 秒。示例开销下为 810 ÷ (400 × 1.05 × 1.15) ≈ 1.677 秒。1.6、1.7 秒分别耗时 862.8、911.1 秒。十万条额度按每次 2,400 条可覆盖 41 次，余 1,600 条。

## 还值得改什么

1. **先修可误判的数量级。** [缩放词表](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/verify_draft.py#L149-L152)和[后缀处理](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/verify_draft.py#L296-L336)没把英文完整数量级纳入比较。先让未解释的倍数进入未解析，能确定基准单位后再换算。新增正错成对的固定回放，旧规则继续按原版本解释。避免用删除单位的方式提高覆盖率。
2. **让 CLI 按当前阶段给出可执行指引。** [启动后推荐](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/research_workflow.py#L808-L841)可能在简报未齐时就要求强制预检，而[保存逻辑](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/research_workflow.py#L247-L258)必须有稿。T1 第 6、7 条和 T2 第 6 条照用建议失败。优先补简报和登记来源、主张，写主稿时再给强制保存。用题目起步到首稿的离线流程验证，不允许绕过预检。
3. **补齐入口字段与收尾指令。** [双语入口所列字段](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/SKILL.md#L20-L25)缺少深度研究[必需的主张登记](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/research_workflow.py#L96-L136)。T1 第 38、T2 第 15、T3 第 11、T4 第 16 条均撞到这一要求。补一个最小字段约定，明确 [requirements 的状态和证据](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/research_records.py#L118-L122)。T4 第 14、15 条因此未落稿，随后出现主笔提示，原请求已带主笔。T2 第 42 条把 `evidence_paths` 误传给 [finish](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/cli_spec.py#L17-L21)，随后普通机械检查仍打印 PASS。第 43 条修正成功。入口应明确要求 `completed=true` 并使用 [--require-complete](https://github.com/rrrrrredy/research-toolkit/blob/721582411b344ec177140a38f23e9ca566af7b36/scripts/check_delivery.py#L1053-L1078)。
4. **保留守卫与审阅强度。** 给出先验证可执行解释器并全程复用的短指引。保留批量提交，未见需要强推流式或简化契约的证据。PDF 页码存在与条款命中分开验，数字费用只在单位可配对时扩展。暂不据四题调整产品默认契约或宣称全面提速。

## 可复核范围

仅提供版本提交的 79 个插件文件。四个输入摘要与上轮一致，沿用 P3 的中性题面和启动模板，按已公布范围重建每题权限。先做本地沙盒探针，四个工作区及各自临时目录读写正常，越界读取拒绝 76/76、写入拒绝 72/72，含共享父目录写入。探针只覆盖受控路径。独立 HOME 与缓存目录不能证明服务端无缓存。

Codex CLI 0.177.4，ChatGPT 登录，内置联网搜索。按 T1 → T4 顺序，以单调时钟从启动前计至退出，含等待。四次均退出 0，未超时、未恢复或重跑，未人工修改报告或消息。运行内纠错保留在统计中。直接付费模型 API 调用 0 次，费用 0 美元。订阅成本、不可见的嵌套用量和后台模型版本未估算。只发布汇总、公开来源、证据位置与摘要哈希。
