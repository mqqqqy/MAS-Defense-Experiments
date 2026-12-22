set -eu
dir=sentence-transformers/all-MiniLM-L6-v2
mkdir -p "$dir/1_Pooling"
for f in config.json config_sentence_transformers.json modules.json tokenizer.json tokenizer_config.json special_tokens_map.json vocab.txt 1_Pooling/config.json model.safetensors; do
 curl --retry 2 -fsSL "https://huggingface.co/$dir/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/$f" -o "$dir/$f"
done
