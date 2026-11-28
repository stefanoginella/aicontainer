// OpenCode 2 calls this root-managed plugin before it executes a tool.
// The shared shell hook owns the guardrail rules used by all three AI tools.
import { spawnSync } from "node:child_process"
import { resolve } from "node:path"

const HOOK = "/etc/aic/hooks/pre-tool-use.sh"
const NAMES = new Map([
  ["read", "Read"], ["edit", "Edit"], ["write", "Write"],
  ["grep", "Grep"], ["glob", "Glob"], ["shell", "Bash"],
])

function check(toolName, toolInput) {
  const result = spawnSync(HOOK, {
    input: JSON.stringify({ tool_name: toolName, tool_input: toolInput }),
    encoding: "utf8",
    timeout: 30000,
  })
  if (result.status === 2) throw new Error(result.stderr.trim() || "blocked by aicontainer guardrail")
  if (result.status !== 0) throw new Error("aicontainer could not apply the tool guardrail")
}

export default {
  id: "aic-guardrail",
  async setup(ctx) {
    await ctx.tool.hook("execute.before", ({ tool, input }) => {
      if (tool === "patch") {
        // V2 offers patch in place of edit/write to some models. Check each
        // affected path, including the destination when a file moves.
        const paths = input.patchText.matchAll(/^\*\*\* (?:Add File|Delete File|Update File|Move to): (.+)$/gm)
        for (const [, path] of paths) check("Edit", { file_path: resolve(ctx.location.directory, path.trim()) })
        return
      }
      const name = NAMES.get(tool)
      if (!name) return
      const target = typeof input.path === "string" ? resolve(ctx.location.directory, input.path) : undefined
      check(name, { command: input.command, file_path: target, path: target })
    })
  },
}
