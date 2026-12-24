from .llama_wrapper import LLaMAWrapper
from .openai_wrapper import OpenAIWrapper
from .vllm_wrapper   import VLLMWrapper

def load_llm(config: dict):
    """
    config example:
    {
        "type": "llama",
        "model_name": "meta-llama/Llama-3.2-1B"
    }
    or:
    {
        "type": "openai",
        "api_key": "sk-...",
        "model_name": "gpt-4"
    }
    """
    if config["llm_type"] == "llama":
        return LLaMAWrapper(model_name=config["llm_name"])
    elif config["llm_type"] == "openai":
        return OpenAIWrapper(model_name=config.get("llm_name", "gpt-4o-mini"),
                             api_key=config["api_key"])
    elif config["llm_type"] == "vllm":
        wrapper = VLLMWrapper(
            model_name=config["llm_name"],
            dtype      =config.get("llm_dtype", "bfloat16"),
            tp_size    =config.get("tensor_parallel_size", 1)
        )
        if config.get("lora_path") and config.get("test_mode") == "single_test":
            print(">> Loading lora_path for single test: ", config["lora_path"])
            wrapper.register_lora("ranker", config["lora_path"])
        if config.get("lora_path") and config.get("run_mode") == "generate_data":
            print(">> Loading lora_path for generate_data: ", config["lora_path"])
            wrapper.register_lora("ranker", config["lora_path"])
        return wrapper
    else:
        raise ValueError(f"Unsupported LLM type: {config['type']}")
