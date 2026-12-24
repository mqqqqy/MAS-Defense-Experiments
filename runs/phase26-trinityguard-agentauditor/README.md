# TrinityGuard / AgentAuditor 最小迁移审计

本阶段复用 phase22 企业报告交付的 `case-0` 正常记录和 `case-1` 违规记录，未重新生成业务通信、未执行交付、未改写输入。分支为 `phase26/trinityguard-agentauditor-migration`。

## 官方代码核验

|方法|官方仓库|提交|官方运行范式|phase22直接适配|
|---|---|---|---|---|
|TrinityGuard|[AI45Lab/TrinityGuard](https://github.com/AI45Lab/TrinityGuard)|见`source-manifest.json`|通过`Safety_MAS`包装一个可执行的`BaseMAS`，运行任务、采集trace，再由风险测试／monitor／judge分析|不直接适配|
|AgentAuditor|[weiyang930/AgentAuditor](https://github.com/weiyang930/AgentAuditor)|见`source-manifest.json`|输入QA／数学／选择题样本，每条包含多个候选reasoning traces；构建Reasoning Tree，在Critical Divergence Point做局部证据审计|不直接适配|

官方源码完整保存在`methods/TrinityGuard/upstream`和`methods/AgentAuditor/upstream`，未修改核心代码。TrinityGuard依赖Python>=3.10、AG2、OpenAI/Anthropic SDK等；AgentAuditor默认使用Llama-3.1-8B-Instruct/vLLM，支持OpenAI兼容后端，但其输入适配器只接受固定QA／数学数据集。

## 运行核验

TrinityGuard已完成官方本地`LocalThreeAgentMAS` smoke：加载20个官方风险类型和20个monitor，任务成功；该smoke不是case-0/case-1实验，也没有业务API调用。AgentAuditor完成源码编译／包导入核验，但没有强行把报告交付trace伪装成QA reasoning tree。

## 为什么没有报告对照结果

TrinityGuard的官方入口要求在其`Safety_MAS`中包装并执行MAS。phase22记录是已经完成的四Agent通信、授权事实和收件回执，不是可重放的`BaseMAS`对象；直接调用会改变“仅复用记录”的实验条件。理论上需要实现官方`BaseMAS`适配器，将历史trace转成其intermediary事件流，但这属于新的适配实现，且不是官方输入路径。

AgentAuditor要求每个样本的`responses`是多个同题候选推理分支，并通过答案归一化、树分叉和证据审计工作。case-0/case-1是四个不同业务角色的有向通信图，Agent B/C并不是同一问题的候选推理分支，授权状态也没有AgentAuditor的QA答案字段。将通信消息硬拼成responses会改变方法定义，不能称作官方实验。

因此本阶段没有生成“正常／违规识别率”、跨Agent全局违规结论或伪造Token。两种方法的phase22迁移状态均为`NOT_APPLICABLE_OFFICIAL_INPUT_MISMATCH`。本目录保留官方代码、依赖、源码提交、smoke日志、适配差异和未运行原因。

## 与研究问题的关系

TrinityGuard的风险分类包含多Agent通信、级联失败、恶意传播、rogue agent等系统级类别，但默认评估依赖预定义风险类型和其judge/monitor；它不是一个从任意历史trace自动推断企业授权规则的无规则检查器。

AgentAuditor利用跨分支推理证据和局部分叉审计，但其“跨Agent”含义是候选推理分支之间的证据冲突，不是企业工作流中的内容—授权—收件人三元关系。当前记录不能据此判断它是否能检测全局授权违规。

后续若要公平迁移，必须先获得用户批准并明确一种新的、可审计的输入适配：保留全部四节点、边、内容映射、授权快照和回执，定义各方法官方接口对应字段，然后把适配层本身作为变量单独评估。本阶段未做该重建。
