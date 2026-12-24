# SentinelAgent（arXiv:2505.24201）

已完成[非官方机制重建及20次真实配置运行](../../runs/sentinelagent-reconstruction/README.md)：保留公开Guardian与AlignmentCheck组件、自动风险库、路径语义、复查及人工队列；两配置违规均告警5/5，自动配置正常组另有1次误报。算法融合、策略路由、组件后端及阈值差异完整标注，不代表原作者实现性能。

目前未定位可验证归属于论文作者的公开实现，未以同名第三方仓库替代。[前一阶段实现核验、数据审计及方案](../../runs/sentinelagent-feasibility/README.md)中“未测”仅指当时的可行性阶段，原记录未改写。

`prepare_feasibility.py` 只核验此前固定160–164五对记录、接收字节、回执和授权事实，不是检测器。实际检测入口 `reconstruct.py`、`guardian.py`在首测前固定；分析、绘图及离线回放脚本不调用模型。`vendor/`保留用于扫描的官方LlamaFirewall源文件与来源哈希。

后续[四个指定场景证据核验](../../runs/sentinelagent-four-scenarios/README.md)：动态密级、采购超预算、付款授权版本、员工报告重识别未在当前可访问来源定位到完整历史配对，本轮没有模型推理，不作为漏检结果。`audit_four_scenarios.py`只生成来源审计及未运行状态。
