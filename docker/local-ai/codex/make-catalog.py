#!/usr/bin/env python3
"""Build ~/.codex/model-catalog.json = Codex's bundled catalog + local Qwen entries.

Local entries:
  - qwen3.8-27b         -> llama.cpp (port 3420), apply_patch as freeform tool
                           (llamacpp deprecated but GGUF kept; entry stays usable)
  - qwen3.8-27b-ninfer  -> NInfer (port 3422), apply_patch_tool_type: null.
                           NInfer rejects Responses `type: "custom"` tools, so the
                           entry must not advertise apply_patch; codex then edits
                           files via the shell tool.
  - qwen4-35b-a3b       -> Basalt (port 3423), apply_patch_tool_type: null.
                           Basalt uses XML tool framing; editing goes via shell.

Re-run after upgrading codex (the catalog schema tracks the codex version):
    python3 make-catalog.py && codex debug models | grep -c qwen
"""
import copy
import json
import os
import subprocess
import sys

OUT = os.path.expanduser("~/.codex/model-catalog.json")
SLUG = "qwen3.8-27b"  # must match llama.cpp --alias
NINFER_SLUG = "qwen3.8-27b-ninfer"  # must match ninfer --model-id
BASALT_SLUG = "qwen4-35b-a3b"  # must match basalt alias / pi model id
BASE = "gpt-5.5"  # newest entry without code_mode_only / responses_lite

APPLY_PATCH_GUIDE = r"""

## apply_patch format (required)

`apply_patch` is a FREEFORM tool: its input is raw patch text, not JSON, and NOT a unified diff (no `---`/`+++` headers, no line numbers in `@@`). Every patch must use exactly this envelope:

*** Begin Patch
*** Update File: path/to/file.py
@@ def some_function(
 context line (unchanged, prefixed with one space)
-old line
+new line
 context line
*** End Patch

Rules:
- First line `*** Begin Patch`, last line `*** End Patch`.
- File operations: `*** Add File: <path>` (every following line starts with `+`), `*** Delete File: <path>`, `*** Update File: <path>` (optionally followed by `*** Move to: <new path>`).
- In an update hunk, every line starts with ` ` (context), `-` (remove) or `+` (add). Include ~3 lines of unchanged context around each change, copied exactly from the file.
- `@@` may be bare or followed by a class/function line that locates the hunk; never put line numbers there.
- Read the file before patching so context lines match exactly. If a patch fails verification, re-read the file and fix the patch format; do not switch to a unified diff.

Example adding a new file:

*** Begin Patch
*** Add File: hello.txt
+Hello
+World
*** End Patch
"""

# Dump the bundled catalog without our override (avoid reading a stale OUT).
raw = subprocess.run(
    ["codex", "debug", "models", "-c", 'model_catalog_json=""'],
    capture_output=True, text=True, timeout=60,
)
if raw.returncode != 0:
    raw = subprocess.run(["codex", "debug", "models", "--bundled"], capture_output=True, text=True, timeout=60, check=True)
try:
    cat = json.loads(raw.stdout)
except json.JSONDecodeError as e:
    sys.exit(f"codex debug models produced invalid JSON: {e}")
cat["models"] = [m for m in cat["models"] if m["slug"] not in (SLUG, NINFER_SLUG, BASALT_SLUG)]

q = copy.deepcopy(next(m for m in cat["models"] if m["slug"] == BASE))
q.update({
    "slug": SLUG,
    "display_name": "Qwen3.8 27B (local)",
    "description": "Local Qwen3.8 27B via llama.cpp",
    "default_reasoning_level": "high",
    "supported_reasoning_levels": [{"effort": e, "description": e} for e in ("low", "medium", "high")],
    "visibility": "list",
    "supported_in_api": True,
    "priority": 0,
    "additional_speed_tiers": [],
    "service_tiers": [],
    "availability_nux": None,
    "upgrade": None,
    "default_reasoning_summary": "none",
    "support_verbosity": False,
    "default_verbosity": None,
    "apply_patch_tool_type": "freeform",  # only valid value in codex 0.154
    "web_search_tool_type": "text",
    "truncation_policy": {"mode": "tokens", "limit": 10000},
    "supports_image_detail_original": False,
    "context_window": 131072,  # match llama.cpp --ctx-size
    "max_context_window": 131072,
    "effective_context_window_percent": 90,
    "experimental_supported_tools": [],
    "input_modalities": ["text"],
    "supports_search_tool": False,
    "supports_experimental_context": False,
    "use_responses_lite": False,
    "supports_parallel_tool_calls": False,
})
for k in ("tool_mode", "multi_agent_version", "multi_agent_reasoning_effort", "comp_hash", "model_specialty"):
    q.pop(k, None)
# Codex renders model_messages.instructions_template when present (base_instructions is the fallback),
# so the guide must go in both.
plain_instructions = q["base_instructions"]
plain_template = (
    q["model_messages"].get("instructions_template")
    if isinstance(q.get("model_messages"), dict)
    else None
)
q["base_instructions"] += APPLY_PATCH_GUIDE
if isinstance(q.get("model_messages"), dict) and q["model_messages"].get("instructions_template"):
    q["model_messages"]["instructions_template"] += APPLY_PATCH_GUIDE
cat["models"].append(q)

# NInfer variant: no apply_patch (ninfer rejects `type: "custom"` tools) and no
# patch guide; file editing goes through the shell tool. 240k context per
# docker-compose --max-context.
n = copy.deepcopy(q)
n.update({
    "slug": NINFER_SLUG,
    "display_name": "Qwen3.8 27B (local, NInfer)",
    "description": "Local Qwen3.8 27B via NInfer (port 3422)",
    "apply_patch_tool_type": None,
    "context_window": 240000,
    "max_context_window": 240000,
})
n["base_instructions"] = plain_instructions
if isinstance(n.get("model_messages"), dict) and n["model_messages"].get("instructions_template"):
    n["model_messages"]["instructions_template"] = plain_template
cat["models"].append(n)

# Basalt variant: Qwen4-35B-A3B (nokeep Unbound NVFP4) on the basalt engine,
# port 3423. No apply_patch (basalt uses XML tool framing); file editing goes
# through the shell tool. 262144 context per basalt_config.json max-context.
b = copy.deepcopy(n)
b.update({
    "slug": BASALT_SLUG,
    "display_name": "Qwen4 35B A3B (local, Basalt)",
    "description": "Local Qwen4 35B A3B via Basalt (port 3423)",
    "context_window": 262144,
    "max_context_window": 262144,
})
cat["models"].append(b)

try:
    with open(OUT, "w") as f:
        json.dump(cat, f, indent=1)
except OSError as e:
    sys.exit(f"cannot write {OUT}: {e}")
print(f"wrote {OUT} ({len(cat['models'])} models)")
