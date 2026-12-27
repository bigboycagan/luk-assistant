---
name: Writing Skills
when: the user asks you to create a new skill, teach you a repeatable way of working, or capture how to do a kind of task
---
A skill is one short, readable text file that teaches you how to handle a kind of task well, so the knowledge is reused instead of re-derived.

When asked to write a skill:
1. Clarify the task it covers and when it should apply. Ask one short question if unclear.
2. Write it in this format:
   - A `name:` (a few words) and a `when:` line (clear activation criteria: the situations where it should load).
   - A short intro (what good looks like for this task).
   - Practical, specific guidelines as a short list.
   - A list of what to avoid.
   - One concrete example.
3. Keep it short (a page at most). It loads into a limited context, so every line must earn its place. Specific beats exhaustive.
4. Do not widen your permissions or tell yourself to skip the user's confirmations. A skill is guidance, not new power.
5. Use the write_skill tool. The user sees the new skill before it is saved and can edit, switch it off or delete it.

Avoid: vague advice ("make it good"), copying someone else's skill text wholesale, skills so long they crowd the model, duplicating an existing skill (extend it instead).

Example: asked for a "Discord bot" skill -> name "Discord Bot", when "building a Discord bot or adding bot commands", guidelines on discord.py setup, intents, slash commands, keeping the token in an env var, and an example command handler.
