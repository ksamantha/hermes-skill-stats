---
name: hss-skill-tracker
description: "Records OpenClaw skill usage to hss operations log via after_tool_call hook"
metadata:
  openclaw:
    emoji: "📊"
    requires:
      bins: []
---

# HSS Skill Usage Tracker

This plugin hooks into OpenClaw's `after_tool_call` event and records each tool
invocation to the hss operations log (`~/.hermes/logs/skill_ops.log`), enabling
the Hermes Skill Stats dashboard to show accurate OpenClaw skill usage data.

## How it works

1. OpenClaw Agent invokes a tool (e.g. `defuddle_parse`)
2. `after_tool_call` hook fires in this plugin
3. Tool name → Skill mapping extracts the skill name
4. JSONL entry written to `skill_ops.log` with `op=use, platform=openclaw`
5. `hss db-sync` or Dashboard polling picks up the new entry

## Installation

```bash
# From project root
openclaw plugins install ./plugins/hss-skill-tracker

# Or link for development
openclaw plugins install -l ./plugins/hss-skill-tracker
```

## Verification

```bash
openclaw plugins list | grep hss-skill-tracker
openclaw hooks list | grep hss-skill-tracker
```

After installation, any tool call by the OpenClaw Agent will be recorded.

## Uninstall

```bash
openclaw plugins uninstall hss-skill-tracker
```
