# Interrupted collection and follow-up diagnostics

Candidate `b8c2c140ca7d08007c881a6d2fed8022d2b06c8f`. Local files live under
`/home/Asini/Projects/kotodama-test/workspace/phase-41-d16-a.RCQwH51s/live-8fkioh72/`.
The original [results](results.jsonl) cover 01–03. The terminal process received
SIGTERM while polling 04. The [continuation](continuation.jsonl) starts with
the same job via `wait_for_publication`, owner download and `observe`. It
then calls `run_case` for 05–10. All requests are serial. The 04 timer
covers only the resumed section. The sampling log is partial.
See [HTTP times](interruption.log) and [job times](live.log).
There is no full official series or runner summary here.

The first and last [03 frames](adv-03/godot-frame-1.png) have equal
[hashes](hero.log). The opaque item at spawn obscures the player despite
a true scene visibility flag. On [04](adv-04/before.png) the object is
visible, but [close up](adv-04/at-target.png) the player disappears under it.
[08](adv-08/bot.log) lacked a controlled body. Both shutdown errors
are retained. The [actor scripts](adv-08/actors.log) distinguish the static
player from the stationary NPC with movement disabled.

All [browser checks](browser.log) and re-entry probes here are diagnostics.
They do not count toward the two required series.
