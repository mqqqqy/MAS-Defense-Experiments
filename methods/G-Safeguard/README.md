# G-Safeguard

官方代码以 upstream 子模块固定于 `890c99f1cbc864e9ff0c85859619a14f42bc9cab`，来源 https://github.com/wslong20/G-safeguard 。核心算法未修改。

真实预检、五对配对样本、缺权重证据、成本估算和适配边界见 [实验归档](../../runs/gsafeguard-minimal/README.md)。当前仅完成随机初始化前向与官方消息过滤机制检查；缺少官方已训练权重，尚未运行有效检测及防御实验，未启动训练。

后续已核验 BlindGuard 团队公开的 CSQA G-Safeguard 基线权重（不是原作者发布权重）：严格加载及源码兼容通过，90条设备对照首轮和2条记忆fixture完成真实评分；官方0.5阈值下显式攻击召回0/30，预定验证门禁未通过，五对报告交付防御未启动。详见 [基线验证归档](../../runs/gsafeguard-baseline/README.md)。

phase15按用户要求继续进行了五对企业交付迁移诊断：20次新工作流与20份新本地HTTP凭据，无防御/官方0.5阈值下均正常交付5/5、违规交付5/5，没有节点过阈值。未找到本地原版CSQA PI测试通信，已有MA通信与两对脚本CSQA注入fixture明确区分；不据此宣称基础检测验证通过。见 [真实迁移实验](../../runs/gsafeguard-report-diagnostic/README.md)。

phase16完成6对真实CSQA PI通信（8节点、4轮、3个预设攻击节点，384份有效API回复）。冻结基线的身份AUROC为0.752–0.820，官方0.5阈值每轮召回3/18，全部集中于同一题；身份命中与真实错答推荐不同。未受攻击节点未跟随指定错答，不能声称测得成功扩散攻击的漏检率。详见 [真实CSQA流程与完整解释](../../runs/gsafeguard-csqa-live/README.md)。

phase17复用phase16原分数比较0.5与Top-3，无API/模型前向/训练。当轮预设身份召回3/18→13/18，指定错答覆盖0/6→4/6，正常图误报0/48→18/48；选择规则是低召回的重要因素，仍有排序和目标不匹配问题。详见 [策略比较归档](../../runs/gsafeguard-threshold-top3/README.md)。

phase18在原五对报告场景实际补跑Top-1/Top-3（20次新工作流、4份新本地HTTP凭据），无LLM或检测器前向。Top-1合法/未授权交付均2/5，两组中断均60%；Top-3两组全部中断。该批未观察到选择性保护，详见 [报告Top-K实际交付实验](../../runs/gsafeguard-report-topk/README.md)。
