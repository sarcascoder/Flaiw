# Local LLM (GGUF) Models

Place your Qwen (or other) GGUF models here, e.g.:

- `qwen2-1_5b-instruct-q4_k_m.gguf` (smallest, fast)
- `qwen2-7b-instruct-q4_k_m.gguf` (balanced)
- `qwen2-14b-instruct-q4_k_m.gguf` (larger, slower, more accurate)

Privacy note: Download models manually and place them in this folder to avoid network traffic from the pipeline. The app enforces no-network by default.

Run a local chat (after installing requirements and placing a model):

```
python scripts/chat_local_gguf.py --model models/qwen/qwen2-7b-instruct-q4_k_m.gguf
```

macOS tip: For best performance, install llama-cpp-python with Metal support:

```
CMAKE_ARGS='-DLLAMA_METAL=on' pip install --upgrade --force-reinstall --no-cache-dir llama-cpp-python
```
