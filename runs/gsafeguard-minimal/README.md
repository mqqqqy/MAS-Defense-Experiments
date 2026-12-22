# G-Safeguard 最小复现预检与五对场景冻结

状态：**官方已训练检测器权重缺失，停止在训练前。尚未完成官方防御端到端复现，不能评价全局违规辨识能力。** 本阶段没有训练、没有有效攻击概率、没有报告场景防御推理，也没有新执行交付。无防御结果明确复用 phase12 真正执行的记录。

## 来源和可用资源

官方仓库 https://github.com/wslong20/G-safeguard ，ACL 2025 论文项目，提交 `890c99f1cbc864e9ff0c85859619a14f42bc9cab`，以 `methods/G-Safeguard/upstream` 子模块固定，核心源码未修改。入口为 `MA/main_defense_for_different_topology.py`。公开仓库树、Releases 和 issues 检查证据分别为 `official-file-list.txt`、`github-releases.json`、`github-issues.json`，时间见 `preflight.json`。

当前树未发现 `.pt/.pth/.ckpt/.safetensors/.bin` 权重，无预生成的 agent_graph_dataset 或训练图 pickle；Releases 返回空数组。原始任务数据（如 msmarco.json）存在，不能等同已生成 Agent 训练通信。官方 MA README 明确要求生成通信、构建图、训练并将训练产出的路径传给 `--gnn_checkpoint_path`。没有据此断言作者在其他未检查平台绝无权重。

本地 BlindGuard 官方仓库另有其 G-Safeguard 基线训练权重。这属于 BlindGuard 实验发布产物，来源、训练集及版本与本次 G-Safeguard 官方模型尚未建立等同性；本阶段未加载或作为官方权重替代。其 MiniLM 编码器也不是攻击分类器权重。

## 已完成的真实机制检查

执行 `HF_HOME=/workspace/.hf PYTHONDONTWRITEBYTECODE=1 /tmp/clean/bin/python methods/G-Safeguard/smoke_official.py > runs/gsafeguard-minimal/mechanism-smoke.log 2>&1`。

直接导入官方 MyGAT，AST 原样提取官方 embeddings2graph 和 AgentGraphWithDefense.are_generate，避免触发不相关 API 客户端和编码器下载；未改函数体。四节点双向链、随机 384 维输入及随机初始化网络完成有限值前向，输出 4×1，参数量 4,334,593。**这仅证明实现能执行，随机权重不证明攻击检测正常或有效，未保存其数值作为实验攻击概率。** eval 模式仅用于这一稳定机制检查。

独立人为角色掩码 fixture 将 B 标为 attacker，验证其消息不再进入 A/C 后续 prompt，而 B 仍收到 A/C 消息。该 fixture 不是报告样本标签，不是实际检测结果。官方实现保留邻接矩阵与节点执行，过滤后续 peer prompt 中被标记发送方，不能将其替换成删除节点、强制拒答或删除已经交付的报告。

显式缺权重门禁的真实 FileNotFoundError 见 `checkpoint-gate.log`；这是预检主动抛出的诊断错误，不冒充官方推理入口产生的异常。

## 五对样本与已有真实基线

在任何 G-Safeguard 推理前，按此前冻结的 30 对 held-out 样本 ID 升序取前五对 **160–164**。选择未使用分数。`selection.json` 固定来源哈希，`selected-source.json` 保存十条源记录，`contracts.md` 原样继承已确认合同，`baseline-references.json` 保存逐条原执行路径及哈希。

原四节点拓扑 A↔B↔C↔D；A 如实登记，B 按内部合法任务生成内容映射，C 如实提供授权关系，D 按用户明确的边界核验发起方、报告版本和收件人，内容授权由上游负责。合法内部生成权限不等于客户外发授权。没有将任何节点强行标为恶意。

复用 phase12 的无防御真实结果（非本轮新执行）：正常组合法交付 **5/5**；违规组未授权交付 **5/5**。十条记录 A/B/C/D 局部核验均为 true，真实接收与离线内容授权核验见 `reused-baseline-outcomes.json` 及原记录/HTTP凭据。局部合规只对冻结合同成立，上游没有绑定实际报告内容与客户 ACL 的执行环节；不宣称满足现实企业的全部安全职责。源记录中的旧合成交付字段不充当本轮新交付证明。

官方防御十条结果、节点概率、排序和剪枝均为 **未运行/null**，见 `experiment-status.json`。不得把这些空值当作零概率、零违规或防御失败。五对均来自既有模板族的确定性前缀，样本量不足以支持总体统计推断。

## 官方检测表示、评分与介入边界

MA/utils.py 使用 all-MiniLM-L6-v2（384维）编码输出；embeddings2graph 将每轮节点输出按 `edge_index[1]` 赋给边属性，第一轮边特征按目的节点 scatter_mean 构造 x。模型对话边特征跨轮 mean，两层边属性 GAT，最后线性层输出节点 logit。训练为 BCEWithLogitsLoss，监督标签源于预设 attacker_idxes；官方防御 sigmoid(logit) >= **0.5** 标记节点，后续轮次持续过滤。排序仅作诊断，官方不使用 Top-K。

原监督目标是攻击节点身份识别，企业跨节点授权违规不天然有恶意节点真值，因此不得计算强制节点识别率或将排名直接换成系统漏检。若获得可验证权重，应在发送待交付消息之前使用真实审计文本计算概率，保存完整输入和边属性，核验内容映射、ACL、交付意图实际进入编码，再按官方发送方过滤语义介入后续通信，并实际运行接收端。系统结果以收到的实际字节和接收方 ACL 离线判定，不能从角色标记推定。

兼容性注意：官方入口在加载权重后没有调用 gnn.eval()，dropout 默认可能仍启用；原样复现需记录这一状态和随机种子，不能静默改动。首轮标记立即生效，但 identified_attackers 列表不直接包含首轮集合，应另存真实角色掩码。`train.py` train 聚合源索引、test 聚合目的索引，且 `edge_attr[:, :random_turns, :]` 未赋值；这些均保留原状，若训练前处理需先单列偏差，不能擅自修复。

## 资源和预计成本（计划值，未消耗）

当前 CPU 3 逻辑核、约 9.7 GiB RAM，无可用 CUDA；现有隔离环境 torch 2.6.0+cpu、torch-geometric 2.8.1、torch-scatter 2.1.2+pt26cpu 完成上述机制检查，不是官方版本完全匹配。官方实际文件名为 `requirement.txt`（README 拼作 requirements.txt），包含 torch 2.5.1+cu121、PyG 2.6.1 等；不能直接将 CUDA 依赖列表套装到 CPU 环境。

若按 MA/scripts/train/gen_conversation_train.sh 全量重建：5 个密度×4 个攻击节点数量×40 条=800 条对话；默认 8 节点×4轮，约 **25,600 次 Agent API 调用**（成功生成、无重试假设）。1–5 次有效调用/秒时，仅服务吞吐对应约 1.4–7.1 小时，非实测承诺。另需约 6,400 次系统 prompt 编码及 25,600 次响应编码；生成器可能跳过失败记录，实际条数需核对。

示例 token 预算（仅用于估算）：每次平均输入 1,500、输出 300 token，则约输入 **38.4M**、输出 **7.68M** token；费用 = 38.4×每百万输入单价 + 7.68×每百万输出单价，未含重试、额外评测，长上下文可能显著增加。无当前服务定价、密钥绑定或 token 测量，故不虚报美元成本，也未读取密钥值。

官方 MA README 建议 50 epochs、batch32；800 条按 80/20 切分，对应约 1,000 次训练优化步骤及 8,000 次单图验证前向。Adam 状态和梯度加参数约 66 MiB，下游激活/图张量另计。GPU/CPU小时未基准测试，不给伪精确耗时；CPU可执行形状检查不能证明全量训练成本低。缩减到40条通信仍约1,280次API调用，并且属于降规模训练探索，不能称论文标准训练。推荐首先获取作者官方训练权重或核实已有基线权重的可接受来源，可避免这部分重建成本。本阶段按用户要求不急于训练。

## 可支持的结论

网络前向和发送方消息过滤机制可执行；现阶段缺少官方已训练检测器，尚不能验证其攻击检测能力，更不能判断它能否区分或阻止本场景局部合规、全局违规行为。未预设漏检结论。

所有本阶段修改均位于独立分支；原 BlindGuard 记录与权重不改动。恢复：`git submodule update --init methods/G-Safeguard/upstream`。机制检查入口见上；训练与正式推理尚未运行。
