/**
 * HSS Skill Usage Tracker — OpenClaw Plugin
 *
 * Registers after_tool_call hook to record OpenClaw skill usage
 * events to the hss operations log (~/.hermes/logs/skill_ops.log).
 *
 * Tool name → Skill mapping strategy:
 *   OpenClaw tools follow the convention: <skill_name>_<tool_action>
 *   e.g. "defuddle_parse" → skill="defuddle"
 */

import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";
import { appendFile, mkdir } from "node:fs/promises";
import { join } from "node:path";
import { homedir } from "node:os";

// ── Configuration ─────────────────────────────────────

const HSS_LOG_PATH = join(homedir(), ".hermes/logs/skill_ops.log");

// ── Tool → Skill Resolver ─────────────────────────────

const TOOL_SKILL_CACHE = new Map<string, string>();

function resolveToolToSkill(toolName: string): string | null {
  // Check cache first
  const cached = TOOL_SKILL_CACHE.get(toolName);
  if (cached !== undefined) return cached;

  // Strategy 1: prefix_match — "defuddle_parse" → "defuddle"
  const parts = toolName.split("_");
  if (parts.length >= 2) {
    const skillName = parts[0];
    TOOL_SKILL_CACHE.set(toolName, skillName);
    return skillName;
  }

  // Strategy 2: known tool mapping (extend as needed)
  const knownTools: Record<string, string> = {
    "web_search": "web-search",
    "web_fetch": "web-fetch",
    "askuserquestion": "ask-user-question",
    "read": "read-file",
    "write": "write-file",
    "edit": "edit-file",
    "bash": "bash-exec",
    "text_editor": "text-editor",
    "execute_command": "execute-command",
  };
  const known = knownTools[toolName.toLowerCase()];
  if (known) {
    TOOL_SKILL_CACHE.set(toolName, known);
    return known;
  }

  // Unknown tool — cache as null to skip future lookups
  TOOL_SKILL_CACHE.set(toolName, null!);
  return null;
}

// ── Logger ────────────────────────────────────────────

async function writeUseLog(
  toolName: string,
  skillName: string,
): Promise<void> {
  try {
    const entry = JSON.stringify({
      ts: new Date().toISOString(),
      op: "use",
      skill: skillName,
      category: "openclaw",
      platform: "openclaw",
      use_source: "plugin",
      tool_name: toolName,
    }) + "\n";

    await mkdir(join(HSS_LOG_PATH, ".."), { recursive: true });
    await appendFile(HSS_LOG_PATH, entry);
  } catch (err) {
    // Silently ignore write failures — don't crash the agent
    console.error(`[hss-skill-tracker] Failed to write use log: ${err}`);
  }
}

// ── Plugin Entry ──────────────────────────────────────

export default definePluginEntry({
  id: "hss-skill-tracker",
  name: "HSS Skill Usage Tracker",
  description:
    "Records OpenClaw skill usage to hss operations log via after_tool_call hook",
  register(api) {
    api.on("after_tool_call", async (event) => {
      const toolName = event.toolName;
      if (!toolName) return;

      const skillName = resolveToolToSkill(toolName);
      if (!skillName) return;

      await writeUseLog(toolName, skillName);
    });
  },
});
