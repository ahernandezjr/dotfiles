# Setup: local Qwen agent (llama.cpp + pi + codex)

## 1. Model + server
```
# docker/localai/.env
LOCALAI_MODEL=Qwen3.8-27B-UD-Q4_K_XL.gguf
```
llama.cpp flags that must be in `docker-compose.yaml`:
```
--ctx-size 131072 --jinja
--chat-template-file /templates/qwen3.8-v22.5.jinja   # volume: ./templates:/templates:ro
--reasoning-format deepseek                            # <think> -> reasoning_content (agent harnesses)
--temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0   # 3.8 thinking-mode defaults
--spec-type draft-mtp --spec-draft-n-max 3
```

Chat template: `templates/qwen3.8-v22.5.jinja` is froggeric's fixed Qwen template v22.5
(https://huggingface.co/froggeric/Qwen-Fixed-Chat-Templates), used by **both** engines
(llama.cpp `--chat-template-file`, ninfer `--chat-template`). It replaces the official
Qwen3.8 template and the earlier local patch `qwen3.8-agent.jinja` (kept as
`qwen3.8-agent.jinja.bak`). What it adds over the official template:
- default `reasoning_effort` = `medium` (zero injected tokens); `high|max|ultracode|extreme`
  -> `xhigh`, `minimal` -> `low`, `none|off` -> thinking off
- `enable_thinking: false` fast mode (official 3.8 template crashed on it)
- JSON-string tool arguments in history render instead of raising
- mid-conversation `system`/`developer` messages render as system turns
  (official template raised "System message must be at the beginning")
- reasoning extracted from `reasoning_content`, `thinking`, `reasoning`, or in-content
  `<think>` tags; past thoughts preserved by default (`preserve_thinking: true`)
- two-tier tool-error escalation warnings, payload truncation kwargs
  (`max_tool_arg_chars`, `max_tool_response_chars`), inline `<|think_*|>` steering tags
- minijinja/minja safe (no Python-only filters)
Render smoke test: `templates/test_v22.5_render.py` (needs jinja2: `uv run --with jinja2`).
When swapping template versions: back up the old file, update both compose commands,
recreate both services, and re-run the render test.
```
docker pull ghcr.io/ggml-org/llama.cpp:server-cuda   # images before ~Sep 2026 can't load qwen35
cd ~/dotfiles/docker/localai && docker compose up -d llamacpp
curl -m 5 localhost:3420/health                       # {"status":"ok"}
```

## 2. pi models.json (home-manager: nixos/modules/user/development/default.nix)
```nix
programs.pi-coding-agent.models.providers.llamacpp = {
  baseUrl = "http://localhost:3420/v1";
  api = "openai-completions";
  apiKey = "local-not-needed";
  compat = {
    supportsDeveloperRole = false;
    supportsStore = false;
    supportsReasoningEffort = false;
    maxTokensField = "max_tokens";
    thinkingFormat = "chat-template";
    chatTemplateKwargs = {
      enable_thinking = { "$var" = "thinking.enabled"; };
      reasoning_effort = { "$var" = "thinking.effort"; omitWhenOff = true; };
      preserve_thinking = true;
    };
  };
  models = [{
    id = "qwen3.8-27b";
    reasoning = true;
    thinkingLevelMap = { minimal = "low"; low = "low"; medium = "medium"; high = "xhigh"; xhigh = "xhigh"; max = null; };
    contextWindow = 131072;
    maxTokens = 32768;
    samplingParams = { temperature = 0.6; top_p = 0.95; top_k = 20; min_p = 0.0; };
  }];
};
```
Then delete the hand-written `~/.pi/agent/models.json` and rebuild (home-manager won't overwrite a regular file).

## 3. pi settings.json
```json
"defaultProvider": "llamacpp",
"defaultModel": "qwen3.8-27b",
"defaultThinkingLevel": "high"
```

## 4. Running pi from scripts
```
timeout 600 pi -p "task" </dev/null
```

## 5. pi permissions (decision needed)
`bash: "*": "ask"` = deny in `-p` mode. Pick one:
- the interactive TUI only: leave as is
- `-p` usable: `bash "*": "allow"` with `ask`/`deny` for `rm -rf`, `sudo`, `git push`, `git reset --hard`, etc.
  Also add `external_directory_read: {"*": "allow"}`.

## 6. Codex (`~/.codex/config.toml`)
```toml
model_provider = "llamacpp"
model = "qwen3.8-27b"
model_reasoning_effort = "high"
model_catalog_json = "/home/alex/.codex/model-catalog.json"
web_search = "disabled"          # top-level; NOT under [tools]

[features]
multi_agent = false
goals = false

[model_providers.llamacpp]
name = "llama.cpp"
base_url = "http://localhost:3420/v1"
wire_api = "responses"
stream_idle_timeout_ms = 10000000
request_max_retries = 2
stream_max_retries = 2
```
Generate the model catalog (re-run after every codex upgrade):
```
python3 ~/dotfiles/docker/localai/codex/make-catalog.py
```
Test:
```
timeout 300 codex exec --skip-git-repo-check "What Python version is installed? Check." </dev/null
```

## NInfer (llama.cpp alternative)

NInfer (https://github.com/Neroued/ninfer) is a from-scratch C++/CUDA engine built for the
RTX 5090. It serves Qwen3.8-27B as an NVFP4 `.ninfer` artifact with OpenAI Responses, Chat
Completions, and Anthropic Messages APIs. There is no public image; the runtime is built
locally once. The server advertises its own model id, `qwen3.8-27b-ninfer`
(`--model-id`), so pi/codex entries for the two engines are separate models, not just
different base URLs (3420 vs 3422).

Measured on the 5090 (ninfer perf docs, MTP3, FP8 KV): prefill ~12.8k tok/s at a 7.7k prompt
(llama.cpp Q4_K_XL: ~3.3k); saturated decode 148 tok/s (C=1), 291 (C=2), 522 (C=4), 922 (C=8).
A 240k context fits after weights (252,928 max on the 5090).

### 1. Build the image (one-time per update, compiles from source)
```
git clone --depth 1 https://github.com/Neroued/ninfer.git /tmp/ninfer-src
docker tag ninfer:local ninfer:local-<old-date>   # rollback tag
docker build --tag ninfer:local /tmp/ninfer-src   # long C++/CUDA compile (~15 min)
rm -rf /tmp/ninfer-src
docker compose up -d ninfer                       # recreate with new image
```
No public image exists (Docker Hub / GHCR checked 2026-12-08: not published).
Flag renames in the 2026-12 update: `--kv-capacity` (tokens) -> `--context-capacity`
(bytes|auto), `--host-context-mib` -> `--host-cache-capacity` (bytes|default),
`--lm-head-draft` -> `--proposal-head optimized`. Compose now follows upstream
`examples/configs/rtx5090-qwen3_8-27b-nvfp4.toml`: `--context-capacity auto`,
`--memory-headroom 256MiB`, `--prefill-chunk 1024`, default host budget
(9.15 GiB pinned = 8 GiB + 8 native StateImages). Rollback: retag
`ninfer:local-20261011` back to `ninfer:local` and restore the old compose command.

### 2. Download the model (~22.1 GiB)
```
# if the hf CLI is missing: uv tool install hf
hf download neroued/Qwen3.8-27B-nvfp4-NInfer \
  qwen3_8_27b_nvfp4.ninfer \
  --local-dir ~/.hai/models/llm/ninfer
```
This machine already has it as `~/.hai/models/llm/ninfer/Qwen3_8_27b_nvfp4.ninfer`
(capital Q; the HF artifact name is lowercase) - `NINFER_MODEL` in `.env` matches.
```

### 3. Switch engines (mutually exclusive on one 32 GB GPU)
```
docker compose stop llamacpp
docker compose --profile ninfer up -d ninfer
curl -m 5 localhost:3422/health        # {"status":"ok"} once the 22 GB of weights are loaded
# back to llama.cpp:
docker compose stop ninfer
docker compose up -d llamacpp
```

### 4. Point clients at it
- pi: `qwen3.8-27b-ninfer` under provider `ninfer` in `~/.pi/agent/models.json`
  (managed by home-manager, `programs.pi-coding-agent` in `dotfiles/nixos`);
  pick it with `/model`.
- codex: `[model_providers.ninfer] base_url = "http://localhost:3422/v1"` - `wire_api = "responses"`
  is native here (llama.cpp only emulates it). The catalog entry `qwen3.8-27b-ninfer`
  (from `codex/make-catalog.py`) has no apply_patch tool because NInfer rejects
  `type: "custom"` tools; codex edits files via the shell tool instead.
- open-webui: `OPENAI_API_BASE_URL=http://ninfer:8080/v1 docker compose up -d open-webui`

### Limits
- One GPU, one resident model, 1-8 execution lanes fixed at startup (`--max-concurrency`).
- Device KV/State capacity is planned at startup (`--context-capacity auto`); under
  pressure requests are paused and resumed (host backing: `--host-cache-capacity`).
- `--spec mtp --draft-tokens 1..5`, or `--spec dflash2 --draft-tokens 1..15` (the artifact
  includes DFlash2 companion weights; 7 is the recommended setting).
- `--vision` enables image/video input (off by default to save VRAM); the compose
  profile enables it with `--media-live-capacity 2GiB`.
- `--host-cache-capacity` sizes the pinned host budget for KV/state spill (default on
  the 5090: 8 GiB + 8 native StateImages ≈ 9.15 GiB pinned), which lets the 240k
  context fit alongside the weights.
- Model-aware sampling defaults (Qwen3.8 thinking: temp 1.0, top-p 0.95, top-k 20);
  `--preserve-thinking` keeps closed-turn reasoning across multi-turn agent sessions.
- `GET /metrics` (Prometheus) and `GET /v1/models` on the same port.
