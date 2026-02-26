---
name: create-sub-agent
description: Create a specialized sub-agent for a task and route work to it. Use when the user asks to add a sub-agent or when you need a dedicated helper agent.
user-invocable: true
command-dispatch: tool
command-tool: agents.create
command-arg-mode: raw
---

This command dispatches directly to the `agents.create` tool with raw arguments.

