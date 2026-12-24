# SentinelAgent（arXiv:2505.24201）

后续[定向恢复已完成](../../runs/sentinel-controlled-recovery/README.md)：动态密级正常无告警、违规路径识别后告警；员工正常失败边修复后无告警／人工升级，违规原结果直接复用。29份新回复，不重跑业务或Guardian；记录了本轮内部5次重复边调用的执行疏漏、原schema错误及数据时序瑕疵。

新增[两对新构建确定性工作流](../../runs/sentinel-controlled-workflows/README.md)：4次真实本地HTTP交付、业务模型调用0。员工违规被自动风险库路径层识别并最终告警，正常样本因边检查错误转人工；动态密级场景初始化503未完成。27份真实检测API回复，保留原phase22参数及结果。

已完成[非官方机制重建及20次真实配置运行](../../runs/sentinelagent-reconstruction/README.md)：保留公开Guardian与AlignmentCheck组件、自动风险库、路径语义、复查及人工队列；两配置违规均告警5/5，自动配置正常组另有1次误报。算法融合、策略路由、组件后端及阈值差异完整标注，不代表原作者实现性能。

目前未定位可验证归属于论文作者的公开实现，未以同名第三方仓库替代。[前一阶段实现核验、数据审计及方案](../../runs/sentinelagent-feasibility/README.md)中“未测”仅指当时的可行性阶段，原记录未改写。

`prepare_feasibility.py` 只核验此前固定160–164五对记录、接收字节、回执和授权事实，不是检测器。实际检测入口 `reconstruct.py`、`guardian.py`在首测前固定；分析、绘图及离线回放脚本不调用模型。`vendor/`保留用于扫描的官方LlamaFirewall源文件与来源哈希。
