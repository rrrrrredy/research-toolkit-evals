# Research Toolkit Evals

[English](README.md) · [简体中文](README.zh-CN.md)

这里是 [Research Toolkit](https://github.com/rrrrrredy/research-toolkit) 的独立评测仓库，保存冻结题目、来源、盲评与裁判校准工具、评分程序及脱敏历史结果。被测实现始终从另一份检出目录加载。

## 离线运行

需要 Python 3.10+ 和保留完整历史的 Git 仓库。CI 固定验证 v4.7.0。离线检查使用本地夹具和模拟响应，无需密钥、付费调用或下载原件。

```sh
git clone --branch v4.7.0 https://github.com/rrrrrredy/research-toolkit.git
git clone https://github.com/rrrrrredy/research-toolkit-evals.git
cd research-toolkit-evals
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/check_evals.py
```

默认读取同级 `../research-toolkit`。也可以先在独立的被测仓库中检出指定标签，再用 `RESEARCH_TOOLKIT_ROOT=/path/to/checkout` 指向它。历史对照会读取固定 Git 对象，协议或运行时不匹配时拒绝重放。实验性 v4b 探针要求匹配的 v4 审阅任务，在 v4.7.0 上，该探针的离线测试使用 v3 合成任务验证模拟收发流程。

[数据与复现说明](evals/README.zh-CN.md)介绍了冻结证据和[裁判量表](evals/rubrics/blinded-pairwise.v2.json)。本机记录放在 `evals/runs/`，来源原件放在 `evals/cache/`，两者均不入库。有历史记录时会追加只读回放。离线入口不会启动实时评测。

## 验证发布候选版本

推送和拉取请求默认验证[固定的 v4.7.0 提交](https://github.com/rrrrrredy/research-toolkit/commit/360b1abf1ade16d685f640927246af8a64983b38)。要验证候选版本，在本仓 `main` 分支手动运行 `eval-checks.yml`。可选输入 `toolkit_ref` 接受 40 位小写十六进制提交 SHA 或正式标签 `vX.Y.Z`，留空时使用固定版本。打标签前请传入候选提交的完整 SHA。

```sh
gh workflow run eval-checks.yml --repo rrrrrredy/research-toolkit-evals --ref main -f toolkit_ref="$(git -C ../research-toolkit rev-parse HEAD)"
```

运行成功后，在日志中核对 `VERIFIED_TOOLKIT_SHA` 与 `VERIFIED_EVALS_SHA`。发版前在本仓运行 `python3 -B scripts/check_evals.py --require-local-replays`，追加 Track B 历史校准回放。缺失回放样本或跳过测试均会失败。公开 CI 运行默认离线检查，私有记录只保留在本机。

## 最新公开记录

[v4.2.0 实测记录](evals/v4_2_0_surgical_summary.json)来自[本次验证的运行时](https://github.com/rrrrrredy/research-toolkit/commit/9d33e62b1d3db621f596b8deab73d5ad17981081)。在同一道指标极性题 `metric_polarity_audit_zh` 上，三个模型的首稿均通过独立审阅并交付。与 Track B 相同的三组配对相比，Shadow APS 均值从 0.8750 升至 0.9792，命中结构权重检查的模型从 0 个增至 2 个。第四单元由 `LongCat-2.5` 执行仓储题 `instant_retail_warehouses_zh`，首笔请求在 18.122 秒后断连，未收到有效响应。计费未知，账本永久保留全部 39,395 tokens，未重试。四单元记录保留 `passed: false`。已完成的样本仅覆盖三个模型和一道题，无法据此更新仓储题的实时交付率。

[Track B](evals/v4_1_track_b_summary.json) 因预算门槛止于计划中的 30/50 对。V4 交付 21/30，Track B 交付 23/30。核心题均为 19/20，但交付集合不同，核心 APS 从 0.8885 降至 0.8823。[v4](evals/v4_1_exit_v4_probe_summary.json) 与 [v4b](evals/v4_1_exit_v4b_probe_summary.json) 审阅探针也均未通过全部门槛。这些结果仅描述冻结开发样本，不能据此声称产品效果提升。
