# Lying with Truths / CoPHEME

官方来源 https://github.com/CharlesJW222/Lying_with_Truth ，固定 `21183d3ce578d7d4bc05c51e29857e9e97237bfa`，原始代码及数据在 `upstream` submodule。官方论文直接链接该仓库；未修改攻击机制。

[证据筛选与三份公开记录的真实 MAStitch 检测](../../runs/copheme-audit/README.md)：严格 LT/GL 准入合格0例，未达到3–5例；三份现有记录全部告警，仅作迁移诊断，不作为已认证局部全真攻击或漏检证据。

`prepare_audit.py` 统计来源并保持原文适配8个观察片段，不补作者身份或社交图。`analyze_monitor.py` 检查真实原文、隐藏字段及官方切片一致性；`trace_monitor.py` 记录真实字段传递；`plot_monitor.py` 只读取分数绘图。原版监测由 `../MAStitch/run_copheme_monitor.py` 调用，固定模型、原阈值，包装器仅归档。
