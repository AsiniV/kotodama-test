# Kotodama

Kotodama is a prototype for generating Godot 4 projects from a game description.
The FastAPI backend runs a LangGraph workflow and assembles GameIR, the intermediate
representation of a game. The frontend uses Next.js.

## Quick start

From the repository root on Linux or macOS, use Git, Make, uv and Python 3.12.
Install the dependencies, then print a dungeon from the deterministic level generator.
The same seed produces the same map.

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -r requirements.txt

python - <<'PY'
from backend.services.levelgen import generate_layout

layout = generate_layout({"algorithm": "bsp", "width": 24, "height": 16}, seed=7)
print("\n".join(layout.grid))
PY
```

For Docker Compose, copy `.env.example` to `.env` and replace each active
`<CHANGE_ME>` with a local credential. Use a URL-safe PostgreSQL password
because the template also uses it in the database URLs. Uncomment optional API
keys only for services you enable.

The smoke check exercises all 11 agent contracts with a mocked LLM.

```bash
make smoke-agents
```

`make verify-offline` runs the full offline suite. Its current failures, project status and
phase queue are tracked in the source of truth, [HANDOFF.md](HANDOFF.md).
The agents load their shared instructions from [AGENTS.md](AGENTS.md).
