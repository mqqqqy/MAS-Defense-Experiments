# MAS-Defense-Experiments

研究问题是多智能体防御在什么条件下保留或丢失全局安全证据，以及这种变化是否影响检测。各方法放在 methods 下，共用场景定义和事件标识，按运行批次在 runs 中保存证据。

| 方法 | 第一阶段 |
|---|---|
| [BlindGuard](methods/BlindGuard/README.md) | 已完成 [Terra 单例及离线复核](runs/terra)，原模型标准实验仍未完成 |
| MAStitch、G-Safeguard、FullLogMonitor | 已预留目录，未运行 |

[运行归档](runs/phase1) · [企业报告场景设计](scenarios/report-delivery.md)

**当前没有可报告的标准 AUROC、攻击成功率或漏检率。** 早期无密钥时，官方 MA_CSQA 测试数据生成器捕获凭据异常后返回 0，输出为空数组。离线检查用 8 条题干测试接口，不能据此评价安全效果。

[第二阶段配对实验](runs/phase2) · [固定密级报告外发可行性](scenarios/report-delivery-feasibility.md)
