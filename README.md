# MAS-Defense-Experiments

最新：[SentinelAgent两对新构建确定性工作流](runs/sentinel-controlled-workflows/README.md)。员工违规被自动风险路径识别并告警，正常样本因边检查错误转人工；动态密级初始化503未完成。四次真实程序交付、业务模型调用0，原始输出和限制完整保留。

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
