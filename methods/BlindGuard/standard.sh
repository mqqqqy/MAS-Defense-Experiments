set -eu
python main_defense_for_different_topology1.py --graph_type chain \
 --gnn_checkpoint_path ./checkpoint_un2/memory_attack/*SCL*.pth \
 --model_type gpt-4o-mini --samples 1 --defend_type SCL --topk 3 --rep_type 0
