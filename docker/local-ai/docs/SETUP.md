# Setup: local AI stack (engines + apps + MCP)

Three compose files in `docker/local-ai/`, split by role:

| File | Role | Start with |
|---|---|---|
| `docker-compose.yaml` | LLM inference engines (basalt, ninfer) | auto-started by the systemd unit `docker-compose-local-ai` |
| `docker-compose.apps.yaml` | web UI + image gen (open-webui, comfyui, n8n) | `docker compose -f docker-compose.apps.yaml up -d` |
| `docker-compose.mcp.yaml` | knowledge servers (cognee, cognee-mcp) | `docker compose -f docker-compose.mcp.yaml up -d` |

All three share the external network `hai-network`. The models file is
GPU-exclusive: exactly one engine runs at a time on the 32 GB RTX 5090.

## 1. Engines (docker-compose.yaml)

Two live engines, mutually exclusive:

- **Basalt / Qwen4-35B-A3B** — port **3423**, the always-on daily driver.
  Unprofiled service `basalt` (container `hai-basalt`), so it starts with the
  default compose file / systemd unit and on boot. Slim image built from the
  official prebuilt release archive (`docker build -t basalt:local -f
  basalt/Dockerfile basalt/`). Model pack lives under `~/.hai/models/llm/basalt`,
  writable config/data under `~/.hai/data/basalt`. Engine config is JSON
  (`basalt_config.json`, v2 schema; validate with `basalt config check`), not
  CLI flags. Tuning follows upstream `docs/models/qwen4-35b-a3b.md` and field
  report jesdga95/basalt#1384 (262144 ctx, KV int8 with an elastic pool,
  `kv-resident` 0 — not held fully VRAM-resident).
- **NInfer / Qwen3.8-27B** — port **3422**, profile `ninfer` (container
  `hai-ninfer`). From-scratch C++/CUDA engine (https://github.com/Neroued/ninfer)
  serving the NVFP4 `.ninfer` artifact with OpenAI Responses, Chat Completions,
  and Anthropic Messages APIs. No public image; build once with
  `docker build --tag ninfer:local <src>` (see §5). RTX 5090 server profile:
  240k context, FP8 KV, MTP3 speculative decode with the optimized proposal
  head, `--model-id qwen3.8-27b-ninfer`.

llamacpp was deprecated and removed from the compose file (2026-12-28); it is
no longer a running service. vllm was removed earlier (dead sleep-infinity stub).

Health checks: `curl -m 5 localhost:3423/health` (basalt),
`curl -m 5 localhost:3422/health` (ninfer, once the 22 GB of weights are loaded).

## 2. Switching engines: `hai`

`~/dotfiles/scripts/hai` (installed from the dotfiles via
`nixos/modules/user/development/hai.nix`) is the only supported way to flip
engines. It stops the other engine (including killing an orphan that survived
SIGTERM and still holds VRAM), starts the selected one, flips pi's
`settings.json` defaults, and can regenerate the codex catalog:

```
hai qwen4     # or: hai basalt  -> Basalt/Qwen4-35B-A3B on 3423, pi default basalt/qwen4-35b-a3b
hai ninfer    # or: hai qwen38  -> NInfer/Qwen3.8-27B on 3422,  pi default ninfer/qwen3.8-27b-ninfer
hai status    # current pi default + health of both ports
hai catalog   # regenerate ~/.codex/model-catalog.json (see §6)
```

Environment overrides: `HAI_STACK_DIR` (stack dir, default
`$HOME/dotfiles/docker/local-ai`) and `HAI_SETTINGS` (pi settings.json).

## 3. Apps (docker-compose.apps.yaml)

```
docker compose -f docker-compose.apps.yaml up -d
```

- **open-webui** — port 3430. Points at the always-on Basalt engine via
  `OPENAI_API_BASE_URL` (default `http://host.docker.internal:3423/v1`);
  switch it when NInfer is the active engine.
- **comfyui** — port 3431, GPU node-based image generation; models under
  `~/.hai/models/sd`, outputs to `~/Pictures/hai.outputs`.
- **n8n** — port 3432, workflow automation; disabled by default (profile
  `donotstart`): `docker compose -f docker-compose.apps.yaml --profile donotstart up -d n8n`.

## 4. MCP / knowledge servers (docker-compose.mcp.yaml)

```
docker compose -f docker-compose.mcp.yaml up -d
```

- **cognee** — knowledge engine, port 3440 (profiles `cognee` + `donotstart`).
- **cognee-mcp** — SSE MCP server for IDE integration (cursor, claude desktop,
  vscode), port 3441 (profiles `cognee-mcp` + `donotstart`).

Both were repointed from the deprecated llamacpp to the always-on Basalt
engine: `LLM_API_BASE=http://host.docker.internal:3423/v1`,
`LLM_MODEL=qwen4-35b-a3b`. Start with the profiles:
`docker compose -f docker-compose.mcp.yaml --profile cognee --profile cognee-mcp up -d`.

## 5. NInfer specifics

### Build the image (one-time per update, compiles from source)
```
git clone --depth 1 https://github.com/Neroued/ninfer.git /tmp/ninfer-src
docker tag ninfer:local ninfer:local-<old-date>   # rollback tag
docker build --tag ninfer:local /tmp/ninfer-src   # long C++/CUDA compile (~15 min)
rm -rf /tmp/ninfer-src
hai ninfer                                        # recreate with the new image
```
No public image exists (Docker Hub / GHCR checked 2026-12-08: not published).
Flag renames in the 2026-12 update: `--kv-capacity` (tokens) -> `--context-capacity`
(bytes|auto), `--host-context-mib` -> `--host-cache-capacity` (bytes|default),
`--lm-head-draft` -> `--proposal-head optimized`. Compose follows upstream
`examples/configs/rtx5090-qwen3_8-27b-nvfp4.toml`: `--context-capacity auto`,
`--memory-headroom 256MiB`, `--prefill-chunk 1024`, default host budget
(9.15 GiB pinned = 8 GiB + 8 native StateImages). Rollback: retag
`ninfer:local-20261011` back to `ninfer:local` and restore the old compose command.

### Download the model (~22.1 GiB)
```
# if the hf CLI is missing: uv tool install hf
hf download neroued/Qwen3.8-27B-nvfp4-NInfer \
  qwen3_8_27b_nvfp4.ninfer \
  --local-dir ~/.hai/models/llm/ninfer
```
This machine already has it as `~/.hai/models/llm/ninfer/Qwen3_8_27b_nvfp4.ninfer`
(capital Q; the HF artifact name is lowercase) - `NINFER_MODEL` in `.env` matches.

### Limits
- One GPU, one resident model, 1-8 execution lanes fixed at startup (`--max-concurrency`;
  compose uses 2).
- Device KV/State capacity is planned at startup (`--context-capacity auto`); under
  pressure requests are paused and resumed (host backing: `--host-cache-capacity`).
- `--spec mtp --draft-tokens 1..5`, or `--spec dflash2 --draft-tokens 1..15` (the artifact
  includes DFlash2 companion weights; 7 is the recommended setting).
- `--vision` enables image/video input (off by default to save VRAM).
- `--host-cache-capacity` sizes the pinned host budget for KV/state spill (default on
  the 5090: 8 GiB + 8 native StateImages ≈ 9.15 GiB pinned), which lets the 240k
  context fit alongside the weights.
- Model-aware sampling defaults (Qwen3.8 thinking: temp 1.0, top-p 0.95, top-k 20);
  `--preserve-thinking` keeps closed-turn reasoning across multi-turn agent sessions.
- `GET /metrics` (Prometheus) and `GET /v1/models` on the same port.

Measured on the 5090 (ninfer perf docs, MTP3, FP8 KV): prefill ~12.8k tok/s at a 7.7k prompt;
saturated decode 148 tok/s (C=1), 291 (C=2), 522 (C=4), 922 (C=8). A 240k context fits
after weights (252,928 max on the 5090).

## 6. pi config

### models.json (home-manager: nixos/modules/user/development/default.nix)
Home-manager owns `~/.pi/agent/models.json` from `programs.pi-coding-agent`.
Two providers, one per engine:

- `providers.basalt` — `baseUrl = "http://localhost:3423/v1"`, model
  `qwen4-35b-a3b`, `thinkingFormat = "openai"` (native `reasoning_effort`;
  omitted when thinking is off, so the server default `reasoning-effort none`
  in `basalt_config.json` covers off). Level map: off->none, minimal->low,
  low->low, medium->medium, high->high, xhigh->xhigh, max->xhigh. Context 262144.
- `providers.ninfer` — `baseUrl = "http://localhost:3422/v1"`, model
  `qwen3.8-27b-ninfer`, `thinkingFormat = "chat-template"` with
  `chatTemplateKwargs` (`enable_thinking`, `reasoning_effort` omitWhenOff,
  `preserve_thinking`). Level map: minimal/low->low, medium->medium,
  high/xhigh->xhigh, max->null. Context 240000, image input enabled.

If you ever hand-edited `~/.pi/agent/models.json`, delete it and rebuild
(home-manager won't overwrite a regular file; backup kept as `models.json.bak`).

### settings.json
`hai qwen4` / `hai ninfer` rewrites `defaultProvider`/`defaultModel`
(`~/.pi/agent/settings.json`). `defaultThinkingLevel` is yours to set
(currently `high`).

### Running pi from scripts
```
timeout 600 pi -p "task" </dev/null
```

### pi permissions (decision needed)
`bash: "*": "ask"` = deny in `-p` mode. Pick one:
- the interactive TUI only: leave as is
- `-p` usable: `bash "*": "allow"` with `ask`/`deny` for `rm -rf`, `sudo`, `git push`, `git reset --hard`, etc.
  Also add `external_directory_read: {"*": "allow"}`.

## 7. Codex (`~/.codex/config.toml`)
```toml
model_provider = "basalt"
model = "qwen4-35b-a3b"
model_reasoning_effort = "high"
model_catalog_json = "/home/alex/.codex/model-catalog.json"
web_search = "disabled"          # top-level; NOT under [tools]

[features]
multi_agent = false
goals = false

[model_providers.basalt]
name = "basalt"
base_url = "http://localhost:3423/v1"
wire_api = "responses"
stream_idle_timeout_ms = 10000000
request_max_retries = 2
stream_max_retries = 2
```
For NInfer sessions use `[model_providers.ninfer] base_url = "http://localhost:3422/v1"`
with `model = "qwen3.8-27b-ninfer"`; `wire_api = "responses"` is native there.

Catalog: `codex/make-catalog.py` builds `~/.codex/model-catalog.json` = codex's
bundled catalog plus three local entries:
- `qwen3.8-27b` — legacy GGUF entry kept for compatibility (llamacpp deprecated;
  entry stays usable), apply_patch as freeform tool.
- `qwen3.8-27b-ninfer` — port 3422, `apply_patch_tool_type: null` (NInfer
  rejects Responses `type: "custom"` tools; codex edits files via the shell
  tool), 240k context.
- `qwen4-35b-a3b` — port 3423, `apply_patch_tool_type: null` (basalt uses XML
  tool framing; editing goes through the shell tool), 262144 context.

Regenerate after every codex upgrade, or via the switcher:
```
hai catalog            # or: uv run python ~/dotfiles/docker/local-ai/codex/make-catalog.py
codex debug models | grep -c qwen
```
Test:
```
timeout 300 codex exec --skip-git-repo-check "What Python version is installed? Check." </dev/null
```

## 8. Chat template (v22.5)

`templates/qwen3.8-v22.5.jinja` is froggeric's fixed Qwen template v22.5
(https://huggingface.co/froggeric/Qwen-Fixed-Chat-Templates), mounted read-only
into ninfer (`--chat-template /templates/qwen3.8-v22.5.jinja`). It replaces the
official Qwen3.8 template and the earlier local patch `qwen3.8-agent.jinja`
(still in `templates/`). What it adds over the official template:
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
Basalt does not use the jinja template — its thinking control rides the native
OpenAI `reasoning_effort` field (see §6). When swapping template versions: back up
the old file, update the ninfer compose command if needed, recreate ninfer, and
re-run the render test.