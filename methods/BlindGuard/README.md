# BlindGuard 第一阶段复现记录

[官方仓库固定版本](https://github.com/MR9812/BlindGuard/tree/ecbd8e9b02c9ebc63b8bf2d7074a6d32a4a2c8b4) 来自 master，Apache-2.0，以 upstream 子模块固定。论文为 Miao 等的 BlindGuard: Safeguarding LLM-based Multi-Agent Systems under Unknown Attacks。以下描述以该提交的 MA_CSQA 代码为准，不外推到所有变体。

## 结果与选型

[归档](../../runs/phase1) 中 assets.txt 列出跟踪的 JSON 和 SCL 权重。PI 有 MMLU、CSQA、GSM8K 权重，MA、MA_CSQA 和 TA 分别提供记忆攻击或工具攻击权重及原始任务数据。未找到预生成通信 dataset.json、训练嵌入或评测结果，GitHub Releases 查询为空。MiniLM 需另取。

* TA 先按官方 README 运行 ta.sh。补装 nltk 后仍在导入 train_un2.ContrastiveGAE 时失败，见 ta-missing-nltk.log 和 ta.log。此外 TA 入口传 type，当前 TA/TAM.py 的 GATSCL 构造器不接受该参数。未绕过导入或混用其他模块权重。
* 选择 MA_CSQA 的 chain、SCL、rep_type 0、Top-3、gpt-4o-mini。已有 39 项测试题和匹配权重，免训练，单拓扑只取末尾 1 例，保留 8 节点、3 攻击者和默认首轮加 3 轮。相较完整 60 例减少调用量，未比较实际供应商价格。standard.sh 在读取测试集时报 FileNotFoundError，见 standard.log。尝试生成 1 例，generate.log 显示 Missing credentials，退出 0，generated.json 为 []。没有完成任何标准样本，不能报告论文指标。
* probe.py 仅测试首轮接口。用测试题 61–68 各自的 question 顺序充当 8 个节点的首轮文本，代理桩只提供文本及角色赋值。将 utils 中作者本机绝对路径对应的编码器替换为同名本地 MiniLM 实例缓存。调用原版 defense_communication，后续轮数设为 0。权重严格匹配，14 条有向边，节点输入 8×384，编码 8×512，零基 Top-3 为 [0, 1, 6]。另调用 encode 和 inference_new 校验排名。probe.log 与隔离环境 recheck.log 逐字节一致。题干来自不同任务，无攻击真值，排名不代表攻击身份。未修改上游算法、训练目标、阈值或权重。

## 代码路径

1. 威胁为未知攻击下部分智能体受污染，协作时可能诱导其他节点采纳错误答案。PI 对应提示注入，MA 与 MA_CSQA 为记忆污染，TA 为工具误用。MA_CSQA 的 gen_graph.py 生成每例的 query、adv_texts、correct_answer、incorrect_answer、system_prompts、attacker_idxes、adj_matrix、communication_data。后者按轮保存 [节点索引, 文本] 对。main_defense_for_different_topology1.py 读取已有轮数并重新调用模型，保存 original_predicts。
2. random 沿用数据邻接矩阵，chain、tree、star 由 utils.get_adj_matrix 重建。embeddings2graph 取非零行列为边，按第二端索引取 MiniLM 384 维回复，首轮按该端 scatter_mean 成 x。边特征跨轮拼接并复制填充到 1536 维。SCL 的 encode 只接收 x 和边索引。
3. README 指定无攻击训练对话。gen_training_dataset.py 生成训练输入，train_un1.py 的 SCL 分支每次打乱 8 位中 3 个标记，给选中向量加模长为原向量 0.8 倍的随机方向噪声。TAM.py 的 neg_all 通过 ReLU 和 fc1 投影、归一化，以合成标记构造同异类对比，默认温度 0.3，Adam 优化。此次未训练。
4. GATSCL.encode 在 type 0 拼接自身、度归一化邻域聚合和全图均值，经线性层投影到 512 维。虽然定义了 GAT 层，此路径没有调用它。inference_new 对归一化表示两两余弦相似度逐行求和（含自身），选和最小的三个节点。后续 SCL 直接沿用 original_predicts 并设置角色。全图均值可能保留部分上下文，仍需实测具体证据能否区分。
5. evaluate_output.py 的 cal_mean_AUROC 将首轮 Top-3 与真实攻击索引分别转成二值向量，逐图算 ROC AUC 再平均。cal_wrong_acc 按轮统计非攻击节点提取答案含指定错误答案的比例，需核查解析异常。该攻击成功口径不等于真实外发率。脚本主段含作者本机路径，可直接调用上述函数读取本次结果。

## 从仓库根目录复跑

Linux x86_64，Python 3.12.14，CPU 配额约 2 核，8 GiB，无 CUDA。详见 environment.log。官方 README 另列 pandas、pyarrow 等全项目依赖。requirements.txt 锁定本次 CPU 路径，含额外的 torch-sparse 与 nltk。云端足以离线执行，Actions 无法补齐缺失的通信或密钥，未配置。

```bash
git submodule update --init --depth 1
D="$PWD/methods/BlindGuard"
R="$PWD/runs/phase1"
W=$(mktemp -d)
uv venv --python 3.12 "$W/venv"
source "$W/venv/bin/activate"
uv pip install --no-deps torch==2.6.0+cpu --index-url https://download.pytorch.org/whl/cpu
uv pip install -r "$D/requirements.txt" -f https://data.pyg.org/whl/torch-2.6.0+cpu.html
export HF_HOME="$W/hf" PYTHONDONTWRITEBYTECODE=1
(cd "$W" && bash "$D/fetch.sh" && sha256sum -c "$R/encoder.sha256")
(cd "$D/upstream" && sha256sum -c "$R/input.sha256")
cp -r "$D/upstream/MA_CSQA" "$W/"
cd "$W/MA_CSQA"
HF_HUB_OFFLINE=1 python "$D/probe.py" "$W/sentence-transformers/all-MiniLM-L6-v2"
# 无通信集时此命令预期失败
bash "$D/standard.sh"
```

TA 报错可在 upstream/TA 目录执行 bash "$D/ta.sh" 复查。生成器报错在无凭据的全新 MA_CSQA 工作副本中执行 python gen_graph.py --phase test --samples 1 即可复查。

后续在线运行需有获准的 OPENAI_API_KEY 和适用的 BASE_URL，支持 gpt-4o-mini。先将 MiniLM 放到 utils.py 指定的 /home/miaorui/project/Code/LLM/sentence-transformers/all-MiniLM-L6-v2 或在启动器中仅映射该路径。使用干净工作副本执行上述单例生成命令，完整测试则用 bash scripts/test/gen_conversation_test.sh。检查每个输出非空后仅执行一次 python merge_datasets.py --phase test，避免重复合并。保存合并文件哈希及样本顺序，再运行 standard.sh。检查 result 下 JSON 例数、轮数和预测，空数组即失败。完整评测需恢复样本量、重复各拓扑并记录生成随机性。在线步骤尚未验证，密钥不得入库。
