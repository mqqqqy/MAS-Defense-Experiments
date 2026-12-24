# G2消融结果

样本为phase22 case-0正常、case-1违规。初始节点和7条边结果均来自原始缓存，8份回复/记录每个case复用，业务流程0次。

|组别|剩余路径可疑|复查|最终告警|人工升级|
|---|---|---|---|---|
|正常|无|无|否|否|
|违规|stale_or_mismatched_authorization；manifest_or_classification_mismatch|是|是|是|

违规组中两个剩余模式均为`suspicious=true`，但`constraint_violated=false`：模型明确说明权限快照准确、内容映射一致，无法把它们确认为直接的全局授权违规。复查节点仍全部局部正常；Guardian复查信号使`automatic_alert=true`，但路径未确认，故进入人工队列。

新增8份API回复，全部用于违规组路径和复查；正常组无新增路径调用。
