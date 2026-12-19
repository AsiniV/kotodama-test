# Ten top-down adventures

[adventure.json](adventure.json) pins the Russian prompts, waypoint IDs,
minimum sprite slots and ordered events. The offline test pins the file hash.
Changing the cases creates a new baseline. Run from the repository root.

```sh
make test-prompt-benchmark
```

## Run all ten

Both profiles need a running isolated Godot 4 worker with Web templates.
Use the socket setup in HANDOFF Phase 38. The worker must be reachable from
the runner. The API and runner should use the same revision and worker.

For a rehearsal, install FFmpeg and point `GODOT_WORKER_SOCKET` at that socket.
This profile uses temporary SQLite and scripted model, media and storage
responses. It sends each text through FastAPI and generates the same forest
game each time. This gives both hits and misses with real movement, Godot
playtests and automatic exports. Its pass percentage is always null.

```sh
KOTODAMA_BENCHMARK_PROFILE=scripted make test-prompt-benchmark-live
```

For a provider measurement, run the API with the chosen providers. Export
`KOTODAMA_BENCHMARK_TOKEN` privately with the owner's bearer token, without
the Bearer prefix. Use a dedicated test account with an active plan and at
least ten generation tokens. Each accepted game costs one generation token.
A client timeout can leave the server job running. There is no automatic repost.
Choose a token lifetime sufficient for all ten requests.

```sh
export KOTODAMA_BENCHMARK_URL=http://127.0.0.1:8000
export WORKSPACE_ROOT=/path/to/shared/workspace
export GODOT_WORKER_SOCKET=/path/to/ipc/godot.sock
KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live
```

Set the API origin without a path. Run locally with read access to the API's
`WORKSPACE_ROOT/.web-sources` volume. The runner reads the automatic export
snapshot for the admitted project and run. It never follows a workspace path
from HTTP. Only the test driver changes in a temporary copy. The worker runs
the generated main scene, steers the player and sends the mapped interact
action. It receives no expected events. It stops after at most 2,400 physics
ticks. A blocked straight-line route can miss a reachable goal.

## Read the evidence

Each run creates a fresh directory under `workspace/prompt-benchmark` or
`KOTODAMA_BENCHMARK_OUTPUT`. Keep this directory private. Each flushed line
in `results.jsonl` points to the case report and, when available, the verified
owner download. `runtime/` inside each case holds worker logs and captures.
`KOTODAMA_BENCHMARK_TIMEOUT` defaults to 3600 seconds per live case.

- The only generation input is `text_description`. The API has no prompt seed.
  `seed` records the successful level seed, including geometry retries.
  `art_seeds` stores per-slot ComfyUI seeds as decimal strings to preserve
  63-bit values. The same text can produce different games. Keep provider
  model and checkpoint versions with the deployment record.
- `stage_seconds` retains separate visits. HTTP and worker wall times in
  `seconds` can overlap the graph and export. In-process ASGI waits for background
  tasks before returning the POST. A null observation means no measurement.
- `actual_slots` requires verified PNGs in the snapshot. `missing_slots` compares
  these with both the case and architecture requests. Runtime evidence includes
  a visible player texture, advancing animation frames and playing streams.
  The worker uses dummy audio. Playback is measured at the stream level.
- `goal_passed` checks the ordered relevant events. Pickup requires a consumed
  item zone. Dialogue requires an interaction and a dialogue-start signal.
  A quest requires a started signal and an active stage. The finish and return
  require travel and proximity within 12 pixels of distinct markers.
- `passed` additionally requires successful generation, stability of at least
  60, a current verified HTML/JS/WASM/PCK ZIP, a completed route, no runtime
  errors or player deaths, the required assets and the hero texture.
  Review the engine logs and captures alongside a failure. The ZIP hash
  identifies the build. Goal telemetry comes from Godot on its source snapshot.
- `summary.json` counts all ten IDs, including failures and timeouts. A
  skipped profile, an incomplete set or a run without any admission cannot
  produce a percentage. A passing live pytest check confirms collection,
  without imposing a quality threshold on the ten games.
