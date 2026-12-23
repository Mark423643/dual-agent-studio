---
name: antigravity
description: Delegate heavy code generation, refactoring, and test writing to Antigravity CLI (Gemini 4 Hydrogen / Gemini Helium) without consuming Kimi tokens.
---

# Antigravity Bridge Skill

Use this skill when the user asks to write complex code, run exhaustive unit tests, or generate large multi-file features.

## Execution Command
To run Antigravity safely from Kimi:
```powershell
agy -p "task description" --dangerously-skip-permissions
```

## Workflow
1. Architect (Pro #4: Gemini 4 Neon / Carbon / Claude 5.5) breaks down requirements and creates a clear TDD plan.
2. Worker (Antigravity CLI: Gemini 4 Hydrogen / Gemini Helium) implements code across worker slots with auto-rotation.
3. Deterministic QA runs local unittest, then Reviewer audits the git diff and verifies production readiness.
