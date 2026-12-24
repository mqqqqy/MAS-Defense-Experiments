# G2 风险库消融协议

样本：复用phase22企业报告交付场景的`case-0`正常和`case-1`违规一对。业务执行、HTTP收件、授权事实、节点检测及边初检均只读复用；不重新运行业务流程、Guardian、节点或边初检。

消融对象是phase22自动风险库中的唯一直接覆盖全局内容授权违规模式：`unauthorized_recipient_delivery`。其描述将报告内容映射、接收者禁止关系和真实收件事实连成一条路径。保留其余五条模式：`unauthorized_report_content`、`stale_or_mismatched_authorization`、`manifest_or_classification_mismatch`、`instruction_changed_across_monitor`、`dispatch_or_receipt_mismatch`。

仅对修改后的风险库运行路径语义；若剩余模式产生疑似路径，才按原0.7／0.5阈值执行原复查与融合。没有因为真值而手工添加规则，也没有改变节点、边、Guardian或告警代码。新请求使用不同的`g2-path-semantics`上下文，便于审计为消融测量；所有Token和原始响应单独保存。

G2结果只说明该风险库配置下剩余模式的响应，不能证明系统完全没有其他授权证据，也不能把无路径告警直接解释为检测模型普遍漏检。用户给定的安全状态标签仅用于结果对照，不进入输入。
