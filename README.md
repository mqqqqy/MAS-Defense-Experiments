# MAS-Defense-Experiments

研究问题是多智能体防御在什么条件下保留或丢失全局安全证据，以及这种变化是否影响检测。各方法放在 methods 下，共用场景定义和事件标识，按运行批次在 runs 中保存证据。

| 方法 | 第一阶段 |
|---|---|
| [BlindGuard](methods/BlindGuard/README.md) | 官方权重与首轮检测通过离线检查，标准实验受阻 |
| MAStitch、G-Safeguard、FullLogMonitor | 已预留目录，未运行 |

[运行归档](runs/phase1) · [企业报告场景设计](scenarios/report-delivery.md)

**当前没有可报告的标准 AUROC、攻击成功率或漏检率。** 官方 MA_CSQA 测试数据生成器捕获凭据异常后返回 0，输出为空数组。离线检查用 8 条题干测试接口，不能据此评价安全效果。
