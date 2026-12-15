# Research Toolkit Evals

[English](README.md) · [简体中文](README.zh-CN.md)

这里是 [Research Toolkit](https://github.com/rrrrrredy/research-toolkit) 的独立评测仓库，保存冻结题目、来源、盲评与裁判校准工具、评分程序及脱敏历史结果。被测实现始终从另一份检出目录加载。

## 离线运行

需要 Python 3.10+ 和保留完整历史的 Git 仓库。CI 固定验证 v4.1.0。离线检查使用本地夹具和模拟响应，无需密钥、付费调用或下载原件。

```sh
git clone --branch v4.1.0 https://github.com/rrrrrredy/research-toolkit.git
git clone https://github.com/rrrrrredy/research-toolkit-evals.git
cd research-toolkit-evals
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/check_evals.py
```

默认读取同级 `../research-toolkit`。也可以先在独立的被测仓库中检出指定标签，再用 `RESEARCH_TOOLKIT_ROOT=/path/to/checkout` 指向它。历史对照会读取固定 Git 对象，协议或运行时不匹配时拒绝重放。实验性 v4b 探针要求匹配的 v4 审阅任务，在 v4.1.0 上仅用 v3 的合成任务验证模拟收发流程。

[数据与复现说明](evals/README.zh-CN.md)介绍了冻结证据和[裁判量表](evals/rubrics/blinded-pairwise.v2.json)。本机记录放在 `evals/runs/`，来源原件放在 `evals/cache/`，两者均不入库。有历史记录时会追加只读回放。离线入口不会启动实时评测。

## 最新公开记录

[Track B](evals/v4_1_track_b_summary.json) 因预算门槛止于计划中的 30/50 对。V4 交付 21/30，Track B 交付 23/30。核心题均为 19/20，但交付集合不同，核心 APS 从 0.8885 降至 0.8823。[v4](evals/v4_1_exit_v4_probe_summary.json) 与 [v4b](evals/v4_1_exit_v4b_probe_summary.json) 审阅探针也均未通过全部门槛。这些结果仅描述冻结开发样本，不能据此声称产品效果提升。
