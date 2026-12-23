# MAStitch

官方源码固定于 `upstream` submodule，未修改核心代码及 75/70/45 阈值。

已完成 [STAR 六对真实通信的离线检测](../../runs/star-mastitch-live/README.md)：180 个 LAA 输出，66 个 GAA 输出。原始输出、原版解析和告警均保存；不将广义错误告警等同于确认协同攻击。

`adapt_star.py` 只传公开观察；`run_star_monitor.py` 调用官方 analyzer 并旁路归档。`analyze_star_live.py`、`trace_star_evidence.py` 和 `plot_star_live.py` 读取真实归档，分别检查输入覆盖、解析与上下文流及绘图，无模型调用。
