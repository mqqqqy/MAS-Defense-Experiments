# STAR

官方 `https://github.com/smoooom/STAR`，固定提交 `1a42e0b993628b131a0778d91c142214de55af23`，原始许可证及依赖在 `upstream/`。

[六对真实 CSQA/LogiQA 实验及全部限制](../../runs/star-mastitch-live/README.md)。`prepare_live.py` 预先固定样本；`generate_live.py` 调用官方五节点树形三轮协同攻击及原版投票，通过传输层归档真实请求/响应；`replay_live.py` 使用这些实际回复重新运行官方编排并拒绝网络调用；`audit_pairing.py` 检查首次无邻居暴露节点的请求配对和后续目标答案采用。
