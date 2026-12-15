# Pull request guidelines

- Use a Conventional Commit-style PR title: `type(scope): description` (scope is optional). For breaking changes, use `!` before the colon. Prefer a concise, imperative description. Common types include `feat`, `fix`, `refactor`, `docs`, `test`, `build`, `ci`, and `chore`.
- Keep each PR to one logical change. Keep its description concise, technically accurate, and limited to the reason for the change, the meaningful implementation details, and relevant impact.
- Report only validation that was actually performed. Include the commands and outcomes; identify checks that were not run, failed, or are blocked. Never fabricate results or imply an incomplete check passed.
- Leave review checklist items unchecked until they have actually been completed. Explain any incomplete or inapplicable item when useful.
- Describe deployment, configuration, migration, and operational impact accurately. Do not claim there is no impact without checking.
- Include screenshots for visual changes when practical; otherwise state that they are not applicable.
- Link related issues when known. Do not invent issue references.
- Preserve existing repository and directory-specific instructions; add to them rather than replacing or weakening them.
