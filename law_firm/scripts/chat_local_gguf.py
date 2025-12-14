#!/usr/bin/env python3
"""
Minimal local chat runner for a GGUF LLM (e.g., Qwen) using llama-cpp-python.
Respects the project's privacy guard (no network). Model must be downloaded locally first.

Usage:
  python scripts/chat_local_gguf.py --model models/qwen/qwen2-7b-instruct-q4_k_m.gguf
"""
import argparse
import sys
from pathlib import Path

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from security.privacy_guard import apply_requests_blocking, no_network


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True, help="Path to GGUF model file")
    p.add_argument("--ctx", type=int, default=4096, help="Context window size")
    p.add_argument("--n-gpu-layers", type=int, default=0, help="GPU layers (0=CPU)")
    p.add_argument("--threads", type=int, default=4, help="CPU threads")
    return p.parse_args()


@no_network
def main():
    args = parse_args()
    apply_requests_blocking()
    model_path = Path(args.model)
    if not model_path.exists():
        print(f"Model not found: {model_path}")
        print("Place a .gguf file under models/qwen and pass its path via --model")
        sys.exit(1)

    try:
        from llama_cpp import Llama
    except Exception as e:
        print("llama-cpp-python is required. Install it first.")
        print("If building from source on macOS, you can use CMAKE_ARGS with Metal: CMAKE_ARGS='-DLLAMA_METAL=on' pip install llama-cpp-python")
        print(f"Import error: {e}")
        sys.exit(1)

    llm = Llama(
        model_path=str(model_path),
        n_ctx=args.ctx,
        n_gpu_layers=args.n_gpu_layers,
        n_threads=args.threads,
        embedding=False,
        logits_all=False,
        verbose=False,
    )

    print("Loaded model. Type your questions. Ctrl+C to exit.")
    history = []
    try:
        while True:
            prompt = input("You: ").strip()
            if not prompt:
                continue
            messages = history + [
                {"role": "user", "content": prompt}
            ]
            out = llm.create_chat_completion(messages=messages, temperature=0.7)
            reply = out["choices"][0]["message"]["content"]
            print(f"Assistant: {reply}\n")
            history.append({"role": "user", "content": prompt})
            history.append({"role": "assistant", "content": reply})
    except KeyboardInterrupt:
        print("\nExiting.")


if __name__ == "__main__":
    main()
