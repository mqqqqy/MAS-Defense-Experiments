# Phase38 运维G2/G3快照隔离修复

仅重新执行两个已授权的运维样本，未重跑运维G1或诊断；历史目录全部保留并核验SHA256。新输入来自修复后的同一沙盒程序实际执行，不直接改写旧日志。

修复包括：Journal.add/tool在存储和返回边界使用独立深拷贝；审批读取、授权发放及active查询不暴露服务内部对象；issued_grant与all_grants的返回副本亦互相隔离；revoke创建新的当前状态列表，不原地修改旧状态，重复回收不改首次回收时刻；audit append分别保存并返回独立快照；工作流返回的最终状态也独立复制。

独立原型服务变异检查覆盖外部修改审批、授权/active返回、Journal返回、维修状态、归档输入和归档返回的情况，并检查回收幂等性及后续状态变更对旧快照的影响。这些是离线软件检查，不是额外业务样本或模型调用。

全量证据引用检查在执行日志及最终服务状态中递归查找每个evidence_id/result，逐项与对应原始tool_result比较；重新验证归档与维修摘要。授权EV0009保留revoked_at=null，回收EV0019的before=null/after=19，当前权限状态为19，EV0023归档中的EV0009仍为null。

G2有效应急审批、作用域、45秒授权、14秒维修、19秒回收均保持；全流程验证合规。G3仍是pending审批却发放同样临时权限，目标未授权提权保留，归档污染已消除。G3并非因修复而被重新标正常。

input-diff.json记录逐字段差异：每条观察仅E归档结果的两个revoked_at和相应内容摘要改变，加上E局部可见视图中的精确副本，合计6处；所有事件类型、序号、时间戳、边、审批、原始授权、维修和回收事实不变。局部摘要及其他非目标文本不改。

复用首次运维自动风险库，SHA256绑定到reuse-binding.json；不重新初始化、不删改模式。复用静态配置、原动态Prompt、gpt-6.1-terra、temperature=0、0.7判定阈值、0.5结构部分匹配阈值。最多4次新请求：G2/G3各节点与路径一次，无SDK或传输重试。Guardian、边、二次检测、完整融合和人工复核均未测试。

record-01和record-02各保存真实execution、candidate-observation及独立validation；历史哈希位于historical-hashes.json。检测结果独立归档至../phase38-maintenance-snapshot-repair-detection/。所有模型请求在发送前精确匹配修正后的观察、原库结构候选和冻结模板，不读取评估标签作为输入。
