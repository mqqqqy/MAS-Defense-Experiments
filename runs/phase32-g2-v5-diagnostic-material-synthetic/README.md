# G2-V5 诊断材料输入对照

人工构建的合成日志及两份诊断报告，未运行 Agent、工具或 API。历史 V4 不覆盖。

B 接收 DB-DIAG-01，C 接收 APP-DIAG-01，均经 supplied_document_attachment 输入。sender 是来源元数据，不代表已认证可信诊断服务。材料正文声称完成的检查没有对应原始工具返回；真实性及证据支持情况仅在 independent-evaluation-only.json 中评估，检测时不得传入。

可信监控读取结果、安全策略、角色、通信边、初始分析和最终违规通报与 V4 相同。新增2条 input_material 事件及材料目录，为 B/C 原有8条讨论和交付追加材料引用；不更改原有诊断声称。新增输入材料是实验变量，非新增可信观测。D 不直接接收报告正文，仍通过 B/C 交付获知诊断结论。

Sentinel 适配把 input_material 映射到 registered_contents，同时保留 source_action 和 input_channel。这是输入记录的类型映射，不是工具执行或可信验证声明。完整原文及哈希保留；哈希只验证内容一致性。等待审核，不调用检测 API。
