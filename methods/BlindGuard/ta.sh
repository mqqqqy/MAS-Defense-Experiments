python main_defense_for_different_topology1.py  \
  --graph_type random \
  --gnn_checkpoint_path ./checkpoint_un2/tool_attack/20260607_225353-defend_type_SCL-hiddim_1024-heads_8-layers_2-epochs_50-lr_0.001-dropout_0.2-wd_1e-05_rep_type_2.pth \
  --model_type gpt-4o-mini --samples 60 --defend_type SCL --topk 3 --rep_type 2
