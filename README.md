# MAS-Defense-Experiments

最新：[SentinelAgent定向恢复完成](runs/sentinel-controlled-recovery/README.md)。仅恢复动态密级检测和员工正常组失败边，复用此前有效结果；两场景正常均无告警／人工升级，违规均有最终告警（员工违规沿用原结果）。29份新API回复；如实记录本轮内部5次重复边调用的疏漏，以及schema错误、融合和动态时序瑕疵，不代表官方实现性能。

前批原件：[两对新构建确定性工作流](runs/sentinel-controlled-workflows/README.md)，历史503与格式错误未覆盖。

研究多智能体防御的输入能否表示跨节点安全事实，以及节点攻击检测能否适用于系统级安全约束。各方法位于methods，共用场景定义，按批次在runs保存真实输入、输出和日志；不将相同排名直接解释为漏检。

| 方法 | 当前归档状态 |
|---|---|
| [BlindGuard](methods/BlindGuard/README.md) | 已完成真实最小运行、特征诊断和[报告交付干预实验](runs/report-delivery-live/README.md)，不宣称原论文标准规模复现 |
| [G-Safeguard](methods/G-Safeguard/README.md) | 已固定官方源码，严格加载BlindGuard发布基线，完成[六对真实CSQA PI流程](runs/gsafeguard-csqa-live/README.md)及[五对企业迁移诊断](runs/gsafeguard-report-diagnostic/README.md)；权重非原作者发布 |
| [MAStitch](methods/MAStitch/README.md) | 已完成 [STAR 六对真实 CSQA/LogiQA 通信检测](runs/star-mastitch-live/README.md)，保留官方阈值、原始输出及解析行为 |
| [SentinelAgent 非官方重建](methods/SentinelAgent/README.md) | 已完成五对报告交付×两配置的[真实检测](runs/sentinelagent-reconstruction/README.md)，保留组件/融合/策略路由差异，不能视为原作者实现性能 |
| FullLogMonitor | 已预留目录，本项目尚未运行 |

[早期运行归档](runs/phase1) · [早期CSQA配对](runs/phase2) · [企业报告场景设计](scenarios/report-delivery.md) · [固定密级报告可行性](scenarios/report-delivery-feasibility.md)

[Lying with Truths / CoPHEME 调研及 MAStitch 真实迁移诊断](runs/copheme-audit/README.md)：3份公开记录均告警，但严格“局部全真、全局错误”合格0例；未将未核实标签当作错误结论，未伪造图输入运行 BlindGuard / G-Safeguard。

[SentinelAgent 官方实现核验及五对报告交付适配方案](runs/sentinelagent-feasibility/README.md)：未定位作者官方实现，已保留并核验10条历史交付与两套待运行配置；尚未执行节点/边/路径检测。

后续已获同意完成 [SentinelAgent 非官方机制重建实验](runs/sentinelagent-reconstruction/README.md)：五对数据×两配置共20次有效运行，269份真实API回复、35次Guardian CPU前向；保留路径库、初检/复查及人工队列。未发现本批违规静默无信号，但自动配置有1次正常误报，且融合与策略路由存在明确重建限制。

历史说明：phase1无密钥时官方MA_CSQA生成器捕获异常后输出空数组，不能据该批次计算性能。后续真实运行另行归档，不能将它们与早期接口检查或脚本fixture混为原论文标准实验结果。

### Phase 33 parallel maintenance

The local HTTP availability scenario and complete logs are preserved on `phase33/parallel-maintenance-conflict`. The integration preflight for the Phase 31 SentinelAgent reconstruction is on `phase33/integrate-sentinelagent`; see [the offline preflight](runs/phase33-sentinel-integration/README.md). The integration branch adds a config-driven schema/graph adapter and prefix-bound Guardian input; its no-API regression and budget are documented. No paid inference was run.
