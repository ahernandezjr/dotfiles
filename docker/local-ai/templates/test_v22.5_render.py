#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["jinja2"]
# ///
"""Render test for qwen3.8-v22.5.jinja (Python jinja2 — syntax + behavior smoke test).

Run with: uv run test_v22.5_render.py
"""
import os
import sys

from jinja2 import Environment, StrictUndefined

TPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qwen3.8-v22.5.jinja")

# autoescape=False is intentional: this renders an LLM chat template, not HTML.
env = Environment(undefined=StrictUndefined, autoescape=False)
env.globals["raise_exception"] = lambda m: (_ for _ in ()).throw(Exception(m))

with open(TPL) as f:
    src = f.read()
tpl = env.from_string(src)

TOOLS = [{"type": "function", "function": {
    "name": "bash",
    "description": "Run a shell command",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}}]

FULL_MSGS = [
    {"role": "system", "content": "You are a coding agent."},
    {"role": "user", "content": "Count lines in /tmp/a.txt"},
    {"role": "assistant", "content": "", "reasoning_content": "I should use wc -l.",
     "tool_calls": [{"id": "c1", "type": "function",
                     "function": {"name": "bash", "arguments": {"command": "wc -l /tmp/a.txt"}}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "3 /tmp/a.txt"},
    {"role": "assistant", "content": "The file has 3 lines.", "reasoning_content": "Done."},
]

def render(**kw):
    base = {
        "messages": FULL_MSGS,
        "tools": TOOLS,
        "add_generation_prompt": True,
        "enable_thinking": True,
        "preserve_thinking": True,
        "reasoning_effort": "xhigh",
    }
    base.update(kw)
    return tpl.render(**base)

failures = []

def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}")
    if not cond:
        failures.append(name)
        if detail:
            print(detail)

# 1. Basic render, xhigh effort
out = render()
check("1. basic render", "<|im_start|>assistant\n<think>\n" in out)
check("1b. xhigh instruction injected", "Reasoning effort is set to xhigh" in out)
check("1c. thinking preserved in history", "<think>\nI should use wc -l.\n</think>" in out)
check("1d. tool call XML", "<function=bash>\n<parameter=command>\nwc -l /tmp/a.txt\n</parameter>" in out)

# 2. Default effort = medium (no instruction text)
base_msgs = [{"role": "user", "content": "hi"}]
out2 = tpl.render(messages=base_msgs,
                  tools=None, add_generation_prompt=True)
check("2. medium default: no instruction", "Reasoning effort is set to" not in out2)
check("2b. generation prompt opens think", out2.endswith("<|im_start|>assistant\n<think>\n"))

# 3. enable_thinking=false
out3 = tpl.render(messages=[{"role": "user", "content": "hi"}], tools=None,
                  add_generation_prompt=True, enable_thinking=False)
check("3. thinking off: closed think prefill", out3.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n"))
check("3b. no instruction when off", "Reasoning effort is set to" not in out3)

# 4. JSON-string tool arguments (old template raised here)
msgs4 = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "do it"},
    {"role": "assistant", "content": "",
     "tool_calls": [{"id": "c1", "type": "function",
                     "function": {"name": "bash", "arguments": "{\"command\": \"ls\"}"}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "ok"},
    {"role": "assistant", "content": "done"},
]
out4 = tpl.render(messages=msgs4, tools=TOOLS, add_generation_prompt=True)
check("4. JSON string args render without crash", "<function=bash>" in out4 and '{"command": "ls"}' in out4)

# 5. Mid-conversation developer/system message (old official template raised)
msgs5 = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "q"},
    {"role": "assistant", "content": "a"},
    {"role": "developer", "content": "New rule: be brief."},
    {"role": "user", "content": "q2"},
]
out5 = tpl.render(messages=msgs5, tools=None, add_generation_prompt=True)
check("5. mid-conversation developer renders", "<|im_start|>system\nNew rule: be brief.<|im_end|>" in out5)

# 6. reasoning_effort aliases
for alias, expect in [("max", "xhigh"), ("ultracode", "xhigh"), ("minimal", "low"),
                      ("none", None), ("off", None)]:
    o = tpl.render(messages=[{"role": "user", "content": "hi"}], tools=None,
                   add_generation_prompt=True, reasoning_effort=alias)
    if expect is None:
        check(f"6. alias {alias} disables thinking", o.endswith("<think>\n\n</think>\n\n"))
    else:
        check(f"6. alias {alias} -> {expect}", f"Reasoning effort is set to {expect}" in o)

# 7. Inline tag <|think_off|>
o = tpl.render(messages=[{"role": "user", "content": "What is 2+2? <|think_off|>"}],
               tools=None, add_generation_prompt=True)
check("7. inline think_off tag", o.endswith("<think>\n\n</think>\n\n") and "<|think_off|>" not in o)

# 8. Error escalation: two consecutive error tool responses
msgs8 = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "run it"},
    {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
        "function": {"name": "bash", "arguments": {"command": "nope"}}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "bash: nope: command not found"},
    {"role": "assistant", "content": "", "tool_calls": [{"id": "c2", "type": "function",
        "function": {"name": "bash", "arguments": {"command": "nope2"}}}]},
    {"role": "tool", "tool_call_id": "c2", "content": "bash: nope2: command not found"},
]
o = tpl.render(messages=msgs8, tools=TOOLS, add_generation_prompt=True)
check("8. two-tier escalation fires", "2 consecutive tool errors detected" in o)

# 9. No false positive on success payload containing 'error'
msgs9 = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "search"},
    {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
        "function": {"name": "grep", "arguments": {"pattern": "throw new Error"}}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "src/app.ts:12: throw new Error('boom')"},
]
o = tpl.render(messages=msgs9, tools=TOOLS, add_generation_prompt=True)
check("9. no false positive on code containing Error", "SYSTEM WARNING" not in o)

# 10. preserve_thinking=false strips thoughts before the latest user query
msgs10 = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "first question"},
    {"role": "assistant", "content": "old answer", "reasoning_content": "OLDTHINK"},
    {"role": "user", "content": "second question"},
]
o = tpl.render(messages=msgs10, tools=None, add_generation_prompt=True,
               preserve_thinking=False)
check("10. preserve_thinking=false strips old think", "OLDTHINK" not in o)
o = tpl.render(messages=msgs10, tools=None, add_generation_prompt=True,
               preserve_thinking=True)
check("10b. preserve_thinking=true keeps old think", "OLDTHINK" in o)

# 11. multi-part content with image
o = tpl.render(messages=[{"role": "user", "content": [
    {"type": "text", "text": "what is this?"},
    {"type": "image_url", "image_url": {"url": "http://x/y.png"}}]}],
    tools=None, add_generation_prompt=True)
check("11. vision placeholder", "<|vision_start|><|image_pad|><|vision_end|>" in o)

# 12. leading system+developer merge
o = tpl.render(messages=[{"role": "system", "content": "A"},
                         {"role": "developer", "content": "B"},
                         {"role": "user", "content": "hi"}],
               tools=None, add_generation_prompt=True)
check("12. leading system+developer merged", "<|im_start|>system\nA\n\nB<|im_end|>" in o)

print()
if failures:
    print(f"{len(failures)} FAILURES: {failures}")
    sys.exit(1)
print("ALL PASS")
