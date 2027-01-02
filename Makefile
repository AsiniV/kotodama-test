# =============================================================================
# KOTODAMA - Makefile (Windows-friendly, UTF-8, tabs only)
# =============================================================================
# Technical Specification v2.0 Final - All Phases 0-9
# Примечание: ANSI escape-коды цветов убраны (не работают в Windows PowerShell),
# все recipe-строки начинаются с НАСТОЯЩИХ табов.
# =============================================================================

.PHONY: test-ir3-rig test-ir3-rig-live test-ir3-style test-ir3-style-live test-ir3-model-cache test-ir3-model-cache-live test-ir3-model-pipeline test-ir3-model-pipeline-live test-ir3-geometry-live test-ir3-blender-worker test-ir3-blender-worker-live test-ir3-asset-recipe test-ir3-hybrid-loop test-ir3-hybrid-loop-live test-ir3-progression test-ir3-progression-live test-ir3-rebuild test-ir3-rebuild-live test-ir3-build test-ir3-build-live test-ir3-squad-combat test-ir3-squad-combat-live \
        test-ir3-group-order test-ir3-group-order-live test-ir3-selection test-ir3-selection-live test-ir3-cafe-loop test-ir3-cafe-loop-live test-ir3-save test-ir3-save-live test-ir3-rewards test-ir3-rewards-live test-ir3-brain test-ir3-brain-live test-ir3-navigation test-ir3-navigation-live test-ir3-melee test-ir3-melee-live test-ir3-order test-ir3-order-live \
        test-ir3-ledger test-ir3-ledger-live test-ir3-web test-ir3-web-live test-ir3-planner-live test-ir3-route test-ir3-route-live test-ir3-zone-change test-ir3-zone-change-live test-ir3-mode test-ir3-mode-live test-ir3-state test-ir3-state-live test-ir3-interact test-ir3-interact-live test-ir3-walk test-ir3-walk-live test-ir3-scene-live test-hybrid-baseline test-prompt-benchmark test-prompt-benchmark-live help setup dev dev-backend dev-frontend test build deploy backup clean lint migrate \
        test-one-prompt-ui test-one-prompt-ui-live test-wizard-lore test-wizard-lore-live test-auto-web-export test-auto-web-export-live test-stage-eta test-stage-eta-live test-durable-generation test-durable-generation-live test-reservation-recovery test-run-history test-run-history-live test-fastlane-workdir \
        docker-up docker-down docker-up-infra logs ollama-pull minio-create-buckets \
        test-offline smoke-agents test-workspace test-orchestration test-status-health test-ir-validator test-levelgen test-ir-assembler test-repo-hygiene test-agent-models test-level-validator test-auth test-ownership test-module-movement test-module-dialogue test-module-quest test-module-interactable test-module-combat test-integrator-geometry test-player-binding test-integrator-data test-orchestration-ir test-l10n-merge test-l10n-repair test-locale-output test-generation-integration test-generation-audio test-runtime-audio-map test-playtest-offline test-generation-integration-live test-generation-audio-live test-runtime-audio-map-live test-runtime-audio-map-web test-playtest-live test-golden-offline golden-games test-web-export-config test-web-export test-release-live test-preview-serving test-web-ui test-plans-ledger test-plan-enforcement test-billing-policy test-admin-api test-admin-ui test-audio-backends test-art-comfyui test-animation-assets test-animation-assets-live test-player-animation test-player-animation-live test-prompt-start test-scene-policy-live test-vlm-qa test-worker-sandbox test-worker-dispatch test-worker-dispatch-live type-check-frontend verify-offline

.PHONY: test-r045a test-r045a-n-live test-r045a-live
.PHONY: test-r044c test-r044c-live test-r044c-controls-live test-r044c-transport-live
.PHONY: test-r044b test-r044b-live
.PHONY: test-r044 test-r044-live test-r043 test-r043-transport-live
.PHONY: test-r042 test-r042-transport-live
.PHONY: test-r041 test-r041-transport-live
.PHONY: test-art-png test-art-png-live test-art-png-novel-live
.PHONY: test-kotodama-s08-live
.PHONY: test-ir3-pck test-ir3-pck-live
.PHONY: test-ir3-projectile test-ir3-projectile-live
.PHONY: test-ir3-acceptance test-ir3-flight test-ir3-flight-live test-ir3-first-person test-ir3-first-person-live
.PHONY: test-ir3-novel-inputs test-ir3-novel-inputs-live
.PHONY: test-ir3-benchmark test-ir3-benchmark-worker-live test-ir3-benchmark-live
.PHONY: test-ir3-targeted-repair test-ir3-targeted-repair-live
.PHONY: test-ir3-web-budget test-ir3-web-budget-live
.PHONY: test-ir3-feedback test-ir3-feedback-live
.PHONY: test-ir3-module-chain test-ir3-module-chain-live
.PHONY: test-ir3-module-rollback test-ir3-module-rollback-live
.PHONY: test-ir3-module-edit test-ir3-module-edit-live test-ir3-module-manifest test-ir3-module-api test-ir3-module-api-live
.PHONY: test-ir3-music test-ir3-music-live
.PHONY: test-ir3-sfx test-ir3-sfx-live
.PHONY: test-ir3-clip-control test-ir3-clip-control-live

# -----------------------------------------------------------------------------
# HELP
# -----------------------------------------------------------------------------
help:
	@echo "Kotodama - Modular Multi-Agent Game Generation Service"
	@echo ""
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@echo "  setup                Initial project setup (install deps, init DB)"
	@echo "  dev                  Start development environment (infra + backend)"
	@echo "  dev-backend          Start backend only (uvicorn --reload)"
	@echo "  dev-frontend         Start frontend dev server (npm run dev)"
	@echo "  test                 Run all tests"
	@echo "  build                Build production Docker images"
	@echo "  deploy               Deploy to production"
	@echo "  backup               Create database and storage backup"
	@echo "  clean                Clean build artifacts and caches"
	@echo "  lint                 Run linters (black, ruff, mypy)"
	@echo "  migrate              Run database migrations"
	@echo "  docker-up            Start all Docker services"
	@echo "  docker-up-infra      Start infrastructure only (postgres, minio, redis)"
	@echo "  docker-down          Stop all Docker services"
	@echo "  logs                 View service logs"
	@echo "  ollama-pull          Pull LLM models into native WSL2 Ollama (outside Docker)"
	@echo "  minio-create-buckets Create MinIO buckets (kotodama-assets, kotodama-builds)"
	@echo "  test-workspace       Phase 4 offline workspace paths/git tests"
	@echo "  test-orchestration   Phase 5 offline orchestrator dry-run tests (stub agents)"
	@echo "  test-status-health   Phase 7 offline real status/health endpoint tests"
	@echo "  test-ir-validator    Check GameIR v1/v2 compatibility, v3 schema, references and transitions offline"
	@echo "  test-levelgen        Phase 10 deterministic levelgen + agent wrapper offline tests"
	@echo "  test-ir-assembler    Phase 11 GameIR assembler + error attribution offline tests"
	@echo "  test-repo-hygiene    Check Git ignores and example credentials offline"
	@echo "  test-agent-models    Check per-role model selection with a mocked transport"
	@echo "  test-level-validator Check room references, overlap and connectivity offline"
	@echo "  test-auth            Check registration, JWT login and bearer authentication on SQLite"
	@echo "  test-ownership       Check project, export and lore ownership on SQLite"
	@echo "  test-module-movement Check the movement module manifest offline"
	@echo "  test-module-dialogue Validate a branching dialogue fixture offline"
	@echo "  test-module-quest    Check quest dependencies, cycles and reachability offline"
	@echo "  test-module-interactable Check interaction triggers, prompts and quest references offline"
	@echo "  test-module-combat   Check combat parameters and signal payloads offline"
	@echo "  test-integrator-geometry Check rooms, models, metric pivots and collisions offline"
	@echo "  test-ir3-acceptance    Replay separate H46 and Phase 41 evidence, budgets, saves and accounting offline"
	@echo "  test-ir3-novel-inputs   Check five held-out 3D games and a separate refusal offline"
	@echo "  test-ir3-novel-inputs-live  Measure H47 with local planner, X11 worker and hardware Chromium"
	@echo "  test-ir3-benchmark       Check the frozen ten-prompt 3D corpus and evidence offline"
	@echo "  test-ir3-benchmark-worker-live  Replay a control and disabled input via GODOT_WORKER_SOCKET"
	@echo "  test-ir3-benchmark-live  Run all ten new 3D projects with local planner, X11 worker and Chromium audio"
	@echo "  test-ir3-targeted-repair       Check scoped 3D repairs, route replay and token settlement offline"
	@echo "  test-ir3-targeted-repair-live  Repair a floor and a GLB with local planner, Chromium and isolated workers"
	@echo "  test-ir3-web-budget        Validate owner downloads, H27 replay and Web budgets offline"
	@echo "  test-ir3-web-budget-live   Profile ZIPs with local planner, Blender, isolated Godot and pinned Chromium (see tests/generation/ir3_web_budget.md)"
	@echo "  test-ir3-feedback           Check v3 action feedback, Web packaging and rejection evidence offline"
	@echo "  test-ir3-feedback-live      Check input, frames and operation IDs with GODOT_WORKER_SOCKET, Web templates, Chromium and PulseAudio"
	@echo "  test-ir3-module-chain       Check sequential 3D edits and a conflicting module offline"
	@echo "  test-ir3-module-chain-live  Play the published chain from old and new saves with local planner, Next.js, Chromium and isolated worker"
	@echo "  test-ir3-module-rollback      Check 3D publication, save migration gate and interrupted edits offline"
	@echo "  test-ir3-module-rollback-live Interrupt a real worker release and reopen both versions in Chromium"
	@echo "  test-ir3-module-edit        Check additive v3 edit, ownership and Web publication offline"
	@echo "  test-ir3-module-edit-live   Exercise a saved cafe in Chromium with local planner, Next.js and Godot worker"
	@echo "  test-ir3-module-manifest    Check v3 module ownership, dependencies and resources offline"
	@echo "  test-ir3-module-api         Check v3 extension commands, events and core_api.md offline"
	@echo "  test-ir3-module-api-live    Exercise guarded commands via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-music              Verify local PCM loops, v3 mode bindings and transitions offline"
	@echo "  test-ir3-music-live         Record Chromium transitions via PulseAudio with GODOT_WORKER_SOCKET"
	@echo "  test-ir3-sfx                Verify seeded PCM, v3 action sources and audio fallback offline"
	@echo "  test-ir3-sfx-live           Record Chromium via PulseAudio with GODOT_WORKER_SOCKET and Web templates"
	@echo "  test-ir3-clip-control       Check v3 action clips, contact and cancellation offline"
	@echo "  test-ir3-clip-control-live  Capture gameplay with BLENDER_DIR and GODOT_WORKER_SOCKET (Xvfb)"
	@echo "  test-ir3-rig                Check v3 character bindings and rotation clips offline"
	@echo "  test-ir3-rig-live           Play all four clips with BLENDER_DIR, GODOT_WORKER_SOCKET and Chromium"
	@echo "  test-ir3-style              Verify ink, natural materials and triplanar rock density and seams offline"
	@echo "  test-ir3-style-live         Check H33 player, H53 surfaces and H54 rock seams and p95 with BLENDER_DIR, GODOT_WORKER_SOCKET, KOTODAMA_PROMPT_UI_URL and IR3_WEB_GPU=8060S"
	@echo "  test-ir3-model-cache          Check GLB sharing, cache isolation, races and invalidation offline"
	@echo "  test-ir3-model-cache-live     Measure 20 chairs with BLENDER_DIR and GODOT_WORKER_SOCKET"
	@echo "  test-ir3-model-pipeline       Check prompt, GLBs, pickup identity and automatic Web export offline"
	@echo "  test-ir3-model-pipeline-live  Use BLENDER_DIR, GODOT_WORKER_SOCKET, KOTODAMA_IR3_PLANNER_PORT, KOTODAMA_PROMPT_UI_URL and Chromium"
	@echo "  test-ir3-geometry-live  Import Blender models and probe physics via BLENDER_DIR and GODOT_WORKER_SOCKET"
	@echo "  test-ir3-blender-worker       Check recipe dispatch, isolation and atomic GLB publication offline"
	@echo "  test-ir3-blender-worker-live  Set BLENDER_DIR for a real Fedora sandbox, Assimp import and SIGKILL"
	@echo "  test-ir3-asset-recipe     Validate 3D model recipes, ownership and local resources offline"
	@echo "  test-ir3-hybrid-loop       Verify the four-mode Web loop offline with recorded transport fixtures"
	@echo "  test-ir3-hybrid-loop-live  Profile local planner, Next.js, X11 worker, published ZIP and Chromium"
	@echo "  test-ir3-progression   Check hybrid quests, resource gates and bounded search offline"
	@echo "  test-ir3-progression-live  Probe the resource gate via GODOT_WORKER_SOCKET and the local planner via KOTODAMA_IR3_PLANNER_PORT"
	@echo "  test-ir3-rebuild       Check protected exits, detours and demolition refunds offline"
	@echo "  test-ir3-rebuild-live  Rebuild and replay physical paths via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-build         Check workbench plans, placement and debit evidence offline"
	@echo "  test-ir3-build-live    Place and reload workbenches via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-squad-combat     Check focused attacks, cafe work and reward evidence offline"
	@echo "  test-ir3-squad-combat-live  Fight and resume work via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-group-order       Check RTS move orders, worker bindings and recorded motion offline"
	@echo "  test-ir3-group-order-live  Move selected workers through a doorway via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-selection       Check RTS plans, input routing and selection evidence offline"
	@echo "  test-ir3-selection-live  Select allies in two real windows via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-cafe-loop       Check v3 prompt, cafe economy, combat, loot and reload traces offline"
	@echo "  test-ir3-cafe-loop-live  Run local planner, X11 worker, Next.js and Chromium through two cafe games"
	@echo "  test-ir3-save        Check v3 save contracts, migration and Web storage offline"
	@echo "  test-ir3-save-live   Reopen worker exports in a persistent Chromium profile via FastAPI"
	@echo "  test-ir3-rewards     Check v3 reward rules, prices and worker evidence offline"
	@echo "  test-ir3-rewards-live  Play the cafe and combat loop via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-brain       Check v3 worker orders, enemy targeting and motion evidence offline"
	@echo "  test-ir3-brain-live  Exercise work, orders, pursuit and target loss via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-navigation       Check v3 navigation assembly and recorded physical paths offline"
	@echo "  test-ir3-navigation-live  Test detours, disconnected floors and zone changes via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-melee       Check v3 combat plans, attack areas and worker evidence offline"
	@echo "  test-ir3-melee-live  Exercise melee, service and return trips via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-order       Check v3 cafe recipes, order plans, assembly and worker reports offline"
	@echo "  test-ir3-order-live  Cook and serve two v3 cafe orders via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-ledger      Check v3 inventory, exchange validation, plan admission and worker reports offline"
	@echo "  test-ir3-ledger-live Check atomic exchanges and HUD across doors via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-web         Check 3D prompt admission, worker route, billing and owner Web bundle offline"
	@echo "  test-ir3-web-live    Play two local 3D generations in Chromium and reject a broken door"
	@echo "  test-ir3-route       Check v3 input replay and independent route verdicts offline"
	@echo "  test-ir3-route-live  Run the H09 route and three negative scenes via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-zone-change       Check v3 doors, staged zones and rollback reports offline"
	@echo "  test-ir3-zone-change-live  Profile ten round trips and failures via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-mode        Check v3 mode routing, scene wiring and worker evidence offline"
	@echo "  test-ir3-mode-live   Switch v3 controls and camera 20 times via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-state       Check v3 session data, identity and worker reports offline"
	@echo "  test-ir3-state-live  Recreate v3 views and sessions via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-interact       Check v3 interaction bindings and token reports offline"
	@echo "  test-ir3-interact-live  Exercise v3 targets and HUD via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-pck                Check the trusted H40 floor pack and Web delivery offline"
	@echo "  test-ir3-pck-live           Compare full ZIP and PCK via GODOT_WORKER_SOCKET and local Chromium"
	@echo "  test-ir3-projectile         Check v3 weapon plans, pool wiring and shot reports offline"
	@echo "  test-ir3-projectile-live    Compare shots via GODOT_WORKER_SOCKET and Xvfb, optional Chromium with KOTODAMA_PROMPT_UI_URL"
	@echo "  test-ir3-first-person       Check v3 first-person routing and pointer lock recovery offline"
	@echo "  test-ir3-first-person-live  Play the Next.js iframe with GODOT_WORKER_SOCKET, KOTODAMA_PROMPT_UI_URL and Chromium"
	@echo "  test-ir3-flight       Check the two-island flight profile and replay worker evidence offline"
	@echo "  test-ir3-flight-live  Fly, land and fall in isolated Godot via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-walk        Check v3 walk bindings and worker reports offline"
	@echo "  test-ir3-walk-live   Measure v3 walking via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-ir3-scene-live  Import and capture 3D rooms via GODOT_WORKER_SOCKET and Xvfb"
	@echo "  test-player-binding  Check hero sprite and camera on new and historical GameIR offline"
	@echo "  test-integrator-data Check generated module bindings, runtime data, audio and translations offline"
	@echo "  test-orchestration-ir Validate orchestrator-produced GameIR v2 with stub agents"
	@echo "  test-l10n-repair     Check missing translation retries and rollback through the graph"
	@echo "  test-l10n-merge      Check final translations before integration with stub agents"
	@echo "  test-locale-output   Check locale filenames and project containment offline"
	@echo "  test-generation-integration       Check generated content, Godot assembly and rollback offline"
	@echo "  test-generation-audio            Check required audio, retries and rollback via POST /start offline"
	@echo "  test-generation-audio-live       Decode built audio with FFmpeg (set ACE_STEP_BASE_URL and STABLE_AUDIO_SFX_URL for local inference)"
	@echo "  test-runtime-audio-map           Check IR zone coordinates, streams and interaction wiring offline"
	@echo "  test-runtime-audio-map-live      Walk between music zones and interact in Godot 4"
	@echo "  test-runtime-audio-map-web       Check Chromium output with Web templates and KOTODAMA_AUDIO_MONITOR"
	@echo "  test-generation-integration-live  Verify the generated main scene in Godot 4 via POST /start"
	@echo "  test-playtest-offline Check scenario execution and report parsing with a mock process"
	@echo "  test-playtest-live   Run Godot on the assembled golden project (PNG capture with Xvfb)"
	@echo "  test-golden-offline  Check integrated golden projects and route evidence offline"
	@echo "  golden-games         Measure the golden IR playtest pass rate and save viewport PNGs"
	@echo "  test-web-export-config Check the Web preset and artifact contract offline"
	@echo "  test-web-export      Export the golden game with Godot and its Web templates"
	@echo "  test-release-live    Check release, private Web combat and tampering with an isolated Godot worker, Chromium, nginx and MinIO"
	@echo "  test-preview-serving Check private Web bundles, headers and plan presentation offline"
	@echo "  type-check-frontend  Check Next.js and TypeScript types offline"
	@echo "  test-web-ui          Type-check the studio and verify browser/API contracts offline"
	@echo "  test-plans-ledger    Check subscriptions, purchases and typed token balances on SQLite"
	@echo "  test-plan-enforcement Check token charges and owner download rights offline"
	@echo "  test-billing-policy  Check retry settlement and idempotent token charges offline"
	@echo "  test-admin-api       Check admin access, billing adjustments and generation views offline"
	@echo "  test-admin-ui        Check admin panel access, pagination and account actions offline"
	@echo "  test-audio-backends  Check music and SFX files with mocked inference and FFmpeg"
	@echo "  test-art-comfyui      Check the ComfyUI workflow and generated slot PNGs offline"
	@echo "  test-r045a           Check matched geometry, vetoes and receipts offline"
	@echo "  test-r045a-n-live    Measure frozen N on known controls (P, M, Q)"
	@echo "  test-r045a-live      Measure v5 and local geometry on shared pixels (P, M, Q)"
	@echo "  test-r044c           Check the independent v5 lock and scorer offline"
	@echo "  test-r044c-live      One-shot v5 measurement, refuses an existing run (P, M, Q)"
	@echo "  test-r044c-controls-live   Probe private v5 cache, worker exit and timeout (P, M, Q)"
	@echo "  test-r044c-transport-live  Trace three fresh private ComfyUI outputs with v5 (P, M, Q)"
	@echo "  test-r044b           Verify v5 decisions and frozen inputs offline"
	@echo "  test-r044b-live      Collect known v5 regressions and diagnostics locally (P, M, Q)"
	@echo "  test-r044            Check known v4 misses and paired stroke evidence offline"
	@echo "  test-r044-live       Measure N and one extra local stroke probe (M, Q, private P)"
	@echo "  test-r043            Verify v4 decisions, evidence and dataset isolation offline"
	@echo "  test-r043-transport-live  Trace three fresh items on isolated ComfyUI with diagnostic v4 (M, Q)"
	@echo "  test-r042            Check v3 features, receipts and split isolation offline"
	@echo "  test-r042-transport-live  Trace three fresh items on isolated ComfyUI with diagnostic v3 (M, Q)"
	@echo "  test-r041            Check v2 decisions, scoring and dataset separation offline"
	@echo "  test-r041-transport-live  Trace three fresh items on isolated ComfyUI with diagnostic v2 (M, Q)"
	@echo "  test-art-png          Check single PNG holds and approval reuse offline"
	@echo "  test-art-png-live     Trace two item PNGs on loopback ComfyUI with isolated Qwen3-VL (M, Q)"
	@echo "  test-art-png-novel-live  Check a separate accordion on the same closed R04 stand"
	@echo "  test-animation-assets      Check player atlases, local paths and PNG fallback offline"
	@echo "  test-animation-assets-live Render all three player clips with COMFYUI_URL and the configured checkpoint"
	@echo "  test-player-animation      Check player frames, state bindings and static fallback offline"
	@echo "  test-player-animation-live Capture idle, walk and attack in Godot 4 with Xvfb"
	@echo "  test-vlm-qa          Check screenshot requests and playtest verdicts with a mock VLM"
	@echo "  test-worker-dispatch  Check both Godot routes, timeout and isolation offline"
	@echo "  test-worker-dispatch-live  Start a Compose worker for HTTP generation, captures and Web download"
	@echo "  test-worker-sandbox  Validate Godot worker isolation and job limits offline"
	@echo "  test-kotodama-s08-live   Score S08 on disposable PostgreSQL and replay the choice with a private Godot worker, local Next.js and Chromium"
	@echo "  test-scene-policy-live  Check content and delivery on private HTTP and PostgreSQL sockets (pgserver)"
	@echo "  test-prompt-start    Check STANDARD_ONLY admission, 2D starts and 3D prompt planning offline"
	@echo "  test-ir3-planner-live  Check three v3 plans and unsupported mechanics via KOTODAMA_IR3_PLANNER_PORT"
	@echo "  test-one-prompt-ui   Check the single-description form and project status offline"
	@echo "  test-one-prompt-ui-live  Exercise the form in Chromium (KOTODAMA_PROMPT_UI_URL)"
	@echo "  test-wizard-lore     Check wizard drafts, Lore selection and ownership offline"
	@echo "  test-wizard-lore-live  Exercise wizard Lore in Chromium (KOTODAMA_WIZARD_UI_URL)"
	@echo "  test-auto-web-export  Check automatic Web builds, retry and Play offline"
	@echo "  test-auto-web-export-live  Play a generated Web game in Chromium (Godot + KOTODAMA_PROMPT_UI_URL)"
	@echo "  test-stage-eta       Check measured stage estimates and project status offline"
	@echo "  test-stage-eta-live  Check ETA in Chromium (KOTODAMA_PROMPT_UI_URL)"
	@echo "  test-durable-generation  Check generation restart, lease renewal and competing workers offline"
	@echo "  test-durable-generation-live  Repeat job tests on private PostgreSQL (optional pgserver)"
	@echo "  test-reservation-recovery  Check crash recovery, concurrent settlement and worker SIGKILL offline"
	@echo "  test-run-history     Check per-run snapshots, isolation and history views offline"
	@echo "  test-run-history-live  Inspect owner and admin history in Chromium (KOTODAMA_PROMPT_UI_URL)"
	@echo "  test-fastlane-workdir  Check private Android and iOS builds and publication offline"
	@echo "  test-prompt-benchmark  Check the ten prompt cases and evidence scoring offline"
	@echo "  test-hybrid-baseline  Recalculate both archived Phase 41d.18 series offline"
	@echo "  test-prompt-benchmark-live  Run all ten via the owner API and Godot worker (opt-in)"
	@echo "  verify-offline       Full offline verification (tests + smoke + workspace)"

# -----------------------------------------------------------------------------
# SETUP
# -----------------------------------------------------------------------------
setup:
	@echo "Setting up Kotodama..."
	@echo "Installing Python dependencies..."
	pip install -r requirements.txt
	@echo "Installing frontend dependencies..."
	cd frontend && npm install
	@echo "Creating .env file..."
	cp -n .env.example .env || true
	@echo "Starting infrastructure..."
	$(MAKE) docker-up-infra
	@echo "Waiting for services to be ready..."
	sleep 10
	@echo "Running database migrations..."
	$(MAKE) migrate
	@echo "Setup complete!"

# -----------------------------------------------------------------------------
# DEVELOPMENT
# -----------------------------------------------------------------------------
dev:
	@echo "Starting development environment..."
	docker compose up -d postgres minio redis
	@echo "Waiting for services..."
	sleep 5
	uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

dev-backend:
	uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && npm run dev

dev-full:
	docker compose up -d
	cd frontend && npm run dev

# -----------------------------------------------------------------------------
# TESTING
# -----------------------------------------------------------------------------
test:
	@echo "Running tests..."
	pytest tests/ -v --cov=backend --cov-report=html

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v

# Offline verification (Phase 1): no GPU, no LLM server, no network required.
test-offline: export KOTODAMA_TEST_POSTGRES_DSN :=
test-offline:
	@echo "Running offline unit tests (mocked LLM)..."
	python -m pytest tests/ -q -p no:libtmux

smoke-agents:
	@echo "Running offline agent smoke test (mocked LLM transport)..."
	python scripts/agent_smoke.py

# Phase 4: canonical workspace layout + git baseline/rollback/asset-preservation.
test-workspace:
	@echo "Running offline workspace paths tests (tmp_path + git only)..."
	python -m pytest tests/test_workspace_paths.py -v -p no:libtmux

# Phase 5: orchestrator graph dry-run with stub agents (no GPU/Godot/LLM/network).
test-orchestration:
	@echo "Running offline orchestrator dry-run tests (stub agents)..."
	python -m pytest tests/test_orchestration_dryrun.py -v -p no:libtmux

# Phase 7: real /status + /api/v1/health endpoint tests (mocked Redis/DB).
test-status-health:
	@echo "Running offline status/health API tests (mocked Redis/DB)..."
	python -m pytest tests/test_generation_status_health.py -v -p no:libtmux

# Phase 9 / H02–H03: GameIR versions, coordinates, references and mode graphs (offline).
test-ir-validator:
	@echo "Running offline GameIR schema and validator tests..."
	python -m pytest tests/test_ir_validator.py tests/test_ir3_schema.py tests/test_ir3_transitions.py -v -p no:libtmux

# Phase 10: deterministic levelgen (4 algorithms) + LevelGeneratorAgent wrapper.
test-levelgen:
	@echo "Running offline deterministic levelgen tests..."
	python -m pytest tests/test_levelgen.py -v -p no:libtmux

# Phase 11: GameIR v2 assembler + error attribution (offline).
test-ir-assembler:
	@echo "Running offline GameIR assembler tests..."
	python -m pytest tests/test_ir_assembler.py -v -p no:libtmux

test-repo-hygiene:
	python -m pytest tests/test_repo_hygiene.py -q -p no:libtmux

test-agent-models:
	python -m pytest tests/test_agent_models.py -q -p no:libtmux

test-level-validator:
	python -m pytest tests/test_levelgen.py::TestLevelValidator -q -p no:libtmux

test-auth:
	python -m pytest tests/test_auth.py -q -p no:libtmux

test-ownership:
	python -m pytest tests/test_ownership.py tests/test_orchestration_dryrun.py::test_concurrent_projects_keep_separate_progress -q -p no:libtmux

test-module-movement:
	python -m pytest tests/test_module_movement.py -q -p no:libtmux

test-module-dialogue:
	python -m pytest tests/test_module_dialogue.py -q -p no:libtmux

test-module-quest:
	python -m pytest tests/test_module_quest.py -q -p no:libtmux

test-module-interactable:
	python -m pytest tests/test_module_interactable.py -q -p no:libtmux

test-module-combat:
	python -m pytest tests/test_module_combat.py -q -p no:libtmux

test-integrator-geometry:
	python -m pytest tests/test_integrator_geometry.py tests/test_ir3_scene.py tests/test_ir3_geometry.py -q -p no:libtmux

verify-offline test-offline test-ir3-targeted-repair test-ir3-targeted-repair-live test-ir3-web-budget test-ir3-web-budget-live test-ir3-feedback test-ir3-feedback-live test-ir3-module-chain test-ir3-module-chain-live test-ir3-module-rollback test-ir3-module-rollback-live test-ir3-module-edit test-ir3-module-edit-live test-ir3-module-manifest test-ir3-module-api test-ir3-module-api-live test-ir3-music test-ir3-music-live test-ir3-sfx test-ir3-sfx-live: export IR3_SFX_PROVIDER := cpu

test-ir3-acceptance test-ir3-novel-inputs test-ir3-novel-inputs-live: export IR3_SFX_PROVIDER := cpu

test-ir3-acceptance:
	python -m pytest tests/generation/ir3_acceptance/ \
		tests/generation/ir3_benchmark/test_benchmark.py::test_http_series \
		tests/generation/prompt_benchmark/test_prompt_benchmark.py::test_start_prompt_through_web_and_worker -q -p no:libtmux

test-ir3-novel-inputs:
	python -m pytest tests/generation/ir3_novel_inputs/test_novel.py -q -p no:libtmux

test-ir3-novel-inputs-live:
	python -m pytest tests/generation/ir3_novel_inputs/live.py -q -s -rs -p no:libtmux

test-ir3-benchmark test-ir3-benchmark-worker-live test-ir3-benchmark-live: export IR3_SFX_PROVIDER := cpu

test-ir3-benchmark:
	python -m pytest tests/generation/ir3_benchmark/test_benchmark.py -q -p no:libtmux

test-ir3-benchmark-worker-live:
	python -m pytest tests/generation/ir3_benchmark/live.py::test_worker_control -q -s -rs -p no:libtmux

test-ir3-benchmark-live:
	python -m pytest tests/generation/ir3_benchmark/live.py::test_series -q -s -rs -p no:libtmux

test-ir3-targeted-repair:
	python -m pytest tests/generation/test_ir3_targeted_repair.py -q -p no:libtmux

test-ir3-targeted-repair-live:
	python -m pytest tests/generation/ir3_targeted_repair_live.py -q -s -rs -p no:libtmux

test-ir3-web-budget:
	python -m pytest tests/generation/test_ir3_web_budget.py -q -p no:libtmux

test-ir3-web-budget-live:
	python -m pytest tests/generation/ir3_web_budget_live.py -q -s -rs -p no:libtmux

test-ir3-feedback:
	python -m pytest tests/test_ir3_feedback.py -q -p no:libtmux

test-ir3-feedback-live:
	python -m pytest tests/live/ir3_feedback.py -q -s -rs -p no:libtmux

test-ir3-module-chain:
	python -m pytest tests/generation/test_ir3_module_chain.py -q -p no:libtmux

test-ir3-module-chain-live:
	python -m pytest tests/generation/ir3_module_chain_live.py -q -s -rs -p no:libtmux

test-ir3-module-rollback:
	python -m pytest tests/generation/test_ir3_module_rollback.py -q -p no:libtmux

test-ir3-module-rollback-live:
	python -m pytest tests/generation/ir3_module_rollback_live.py -q -s -rs -p no:libtmux

test-ir3-module-edit:
	python -m pytest tests/generation/test_ir3_module_edit.py -q -p no:libtmux

test-ir3-module-edit-live:
	python -m pytest tests/generation/ir3_module_edit_live.py -q -s -rs -p no:libtmux

test-ir3-module-manifest:
	python -m pytest tests/test_ir3_module_manifest.py -q -p no:libtmux

test-ir3-module-api:
	python -m scripts.ir3_module_api
	python -m pytest tests/test_ir3_module_api.py -q -p no:libtmux

test-ir3-module-api-live:
	python -m pytest tests/live/ir3_module_api.py -q -s -rs -p no:libtmux

test-ir3-music:
	python -m pytest tests/test_ir3_music.py -q -p no:libtmux

test-ir3-music-live:
	python -m pytest tests/live/ir3_music.py -q -s -rs -p no:libtmux

test-ir3-sfx:
	python -m pytest tests/test_ir3_sfx.py -q -p no:libtmux

test-ir3-sfx-live:
	python -m pytest tests/live/ir3_sfx.py -q -s -rs -p no:libtmux

test-ir3-clip-control:
	python -m pytest tests/test_ir3_clip_control.py -q -p no:libtmux

test-ir3-clip-control-live:
	python -m pytest tests/live/ir3_clip_control.py -q -s -rs -p no:libtmux

test-ir3-rig:
	python -m pytest tests/test_ir3_rig.py -q -p no:libtmux

test-ir3-rig-live:
	python -m pytest tests/live/ir3_rig.py -q -s -rs -p no:libtmux

test-ir3-style test-ir3-style-live: export IR3_SFX_PROVIDER := cpu

test-ir3-style:
	python -m pytest tests/test_ir3_style.py tests/test_ir3_materials.py tests/test_ir3_triplanar.py -q -p no:libtmux

test-ir3-style-live:
	python -m pytest tests/generation/ir3_style_live.py tests/generation/ir3_materials_live.py -q -s -rs -p no:libtmux

test-ir3-model-cache:
	python -m pytest tests/test_ir3_model_cache.py -q -p no:libtmux

test-ir3-model-cache-live:
	python -m pytest tests/live/ir3_model_cache.py -q -s -rs -p no:libtmux

test-ir3-model-pipeline:
	python -m pytest tests/generation/test_ir3_model_pipeline.py -q -p no:libtmux

test-ir3-model-pipeline-live:
	python -m pytest tests/generation/ir3_model_pipeline_live.py -q -s -rs -p no:libtmux

test-ir3-geometry-live:
	python -m pytest tests/live/ir3_geometry.py -q -s -rs -p no:libtmux

test-ir3-blender-worker:
	python -m pytest tests/test_ir3_blender_worker.py -q -p no:libtmux

test-ir3-blender-worker-live:
	python -m pytest tests/live/ir3_blender_worker.py -q -s -rs -p no:libtmux

test-ir3-asset-recipe:
	python -m pytest tests/test_ir3_asset_recipe.py tests/test_ir3_schema.py::test_legacy_reader_and_scene_positions -q -p no:libtmux

test-ir3-hybrid-loop:
	python -m pytest tests/generation/test_ir3_hybrid_loop.py -q -p no:libtmux

test-ir3-hybrid-loop-live:
	python -m pytest tests/generation/ir3_hybrid_loop_live.py -q -s -rs -p no:libtmux

test-ir3-progression:
	python -m pytest tests/test_ir3_progression.py -q -p no:libtmux

test-ir3-progression-live:
	python -m pytest tests/live/ir3_progression.py -q -s -rs -p no:libtmux

test-ir3-rebuild:
	python -m pytest tests/test_ir3_rebuild.py -q -p no:libtmux

test-ir3-rebuild-live:
	python -m pytest tests/live/ir3_rebuild.py -q -s -rs -p no:libtmux

test-ir3-build:
	python -m pytest tests/test_ir3_build.py -q -p no:libtmux

test-ir3-build-live:
	python -m pytest tests/live/ir3_build.py -q -s -rs -p no:libtmux

test-ir3-squad-combat:
	python -m pytest tests/test_ir3_squad_combat.py -q -p no:libtmux

test-ir3-squad-combat-live:
	python -m pytest tests/live/ir3_squad_combat.py -q -s -rs -p no:libtmux

test-ir3-group-order:
	python -m pytest tests/test_ir3_group_order.py -q -p no:libtmux

test-ir3-group-order-live:
	python -m pytest tests/live/ir3_group_order.py -q -s -rs -p no:libtmux

test-ir3-selection:
	python -m pytest tests/test_ir3_selection.py -q -p no:libtmux

test-ir3-selection-live:
	python -m pytest tests/live/ir3_selection.py -q -s -rs -p no:libtmux

test-ir3-cafe-loop:
	python -m pytest tests/generation/test_ir3_cafe_loop.py -q -p no:libtmux

test-ir3-cafe-loop-live:
	python -m pytest tests/generation/ir3_cafe_loop_live.py -q -s -rs -p no:libtmux

test-ir3-save:
	python -m pytest tests/test_ir3_save.py -q -p no:libtmux

test-ir3-save-live:
	python -m pytest tests/live/ir3_save.py -q -s -rs -p no:libtmux

test-ir3-rewards:
	python -m pytest tests/test_ir3_rewards.py -q -p no:libtmux

test-ir3-rewards-live:
	python -m pytest tests/live/ir3_rewards.py -q -s -rs -p no:libtmux

test-ir3-brain:
	python -m pytest tests/test_ir3_brain.py -q -p no:libtmux

test-ir3-brain-live:
	python -m pytest tests/live/ir3_brain.py -q -s -rs -p no:libtmux

test-ir3-navigation:
	python -m pytest tests/test_ir3_navigation.py -q -p no:libtmux

test-ir3-navigation-live:
	python -m pytest tests/live/ir3_navigation.py -q -s -rs -p no:libtmux

test-ir3-melee:
	python -m pytest tests/test_ir3_melee.py -q -p no:libtmux

test-ir3-melee-live:
	python -m pytest tests/live/ir3_melee.py -q -s -rs -p no:libtmux

test-ir3-order:
	python -m pytest tests/test_ir3_order.py -q -p no:libtmux

test-ir3-order-live:
	python -m pytest tests/live/ir3_order.py -q -s -rs -p no:libtmux

test-ir3-ledger:
	python -m pytest tests/test_ir3_ledger.py -q -p no:libtmux

test-ir3-ledger-live:
	python -m pytest tests/live/ir3_ledger.py -q -s -rs -p no:libtmux

test-ir3-web:
	python -m pytest tests/generation/test_ir3_web.py -q -p no:libtmux

test-ir3-web-live:
	python -m pytest tests/generation/ir3_web_live.py -q -s -rs -p no:libtmux

test-ir3-route:
	python -m pytest tests/test_ir3_route.py -q -p no:libtmux

test-ir3-route-live:
	python -m pytest tests/live/ir3_route.py -q -s -rs -p no:libtmux

test-ir3-zone-change:
	python -m pytest tests/test_ir3_zone_change.py -q -p no:libtmux

test-ir3-zone-change-live:
	python -m pytest tests/live/ir3_zone_change.py -q -s -rs -p no:libtmux

test-ir3-mode:
	python -m pytest tests/test_ir3_mode.py -q -p no:libtmux

test-ir3-mode-live:
	python -m pytest tests/live/ir3_mode.py -q -s -rs -p no:libtmux

test-ir3-state:
	python -m pytest tests/test_ir3_state.py -q -p no:libtmux

test-ir3-state-live:
	python -m pytest tests/live/ir3_state.py -q -s -rs -p no:libtmux

test-ir3-interact:
	python -m pytest tests/test_ir3_interact.py -q -p no:libtmux

test-ir3-interact-live:
	python -m pytest tests/live/ir3_interact.py -q -s -rs -p no:libtmux

test-ir3-pck test-ir3-pck-live: export IR3_SFX_PROVIDER := cpu

test-ir3-pck:
	python -m pytest tests/generation/test_ir3_pck.py -q -p no:libtmux

test-ir3-pck-live:
	python -m pytest tests/live/ir3_pck.py -q -s -rs -p no:libtmux

test-ir3-projectile test-ir3-projectile-live: export IR3_SFX_PROVIDER := cpu

test-ir3-projectile:
	python -m pytest tests/test_ir3_projectile.py -q -p no:libtmux

test-ir3-projectile-live:
	python -m pytest tests/live/ir3_projectile.py tests/live/ir3_projectile_web.py -q -s -rs -p no:libtmux

test-ir3-first-person test-ir3-first-person-live: export IR3_SFX_PROVIDER := cpu

test-ir3-first-person:
	python -m pytest tests/test_ir3_first_person.py -q -p no:libtmux
	node --test tests/ir3_pointer_lock.test.cjs

test-ir3-first-person-live:
	python -m pytest tests/live/ir3_first_person.py -q -s -rs -p no:libtmux

test-ir3-flight:
	python -m pytest tests/test_ir3_flight.py -q -p no:libtmux

test-ir3-flight-live:
	python -m pytest tests/live/ir3_flight.py -q -s -rs -p no:libtmux

test-ir3-walk:
	python -m pytest tests/test_ir3_walk.py -q -p no:libtmux

test-ir3-walk-live:
	python -m pytest tests/live/ir3_walk.py -q -s -rs -p no:libtmux

test-ir3-scene-live:
	python -m pytest tests/live/ir3_scene.py -q -s -rs -p no:libtmux

test-player-binding:
	python -m pytest tests/test_integrator_geometry.py tests/test_orchestration_dryrun.py::TestOrchestrationIR::test_full_v2_payload -k "player_binding or test_full_v2_payload" -q -p no:libtmux

test-integrator-data:
	python -m pytest tests/test_integrator_data.py -q -p no:libtmux

test-orchestration-ir:
	python -m pytest tests/test_orchestration_dryrun.py::TestOrchestrationIR -q -p no:libtmux

test-l10n-merge:
	python -m pytest tests/test_ir_assembler.py::TestLocalizationMerge -q -p no:libtmux

test-l10n-repair:
	python -m pytest tests/test_ir_assembler.py::TestLocalizationRepair tests/generation/test_integration.py::test_l10n_repair -q -p no:libtmux

test-locale-output:
	python -m pytest tests/test_orchestration_dryrun.py::TestLocaleOutput tests/test_integrator_data.py::TestLocaleOutput -q -p no:libtmux

test-generation-integration:
	python -m pytest tests/generation/test_integration.py tests/generation/test_generated_policy.py tests/generation/test_media_policy.py tests/generation/test_release_policy.py tests/generation/test_delivery.py -q -p no:libtmux

test-generation-audio:
	python -m pytest tests/generation/test_audio.py tests/test_ir_assembler.py::test_explicit_empty_audio -q -p no:libtmux

test-generation-audio-live:
	python -m pytest tests/generation/audio_live.py -q -s -rs -p no:libtmux

test-runtime-audio-map:
	python -m pytest tests/test_integrator_data.py::TestRuntimeAudioMap -q -p no:libtmux

test-runtime-audio-map-live:
	python -m pytest tests/live/runtime_audio_map.py::test_godot_playback -q -s -rs -p no:libtmux

test-runtime-audio-map-web:
	python -m pytest tests/live/runtime_audio_map.py::test_browser_output -q -s -rs -p no:libtmux

test-generation-integration-live:
	python -m pytest tests/generation/live.py -q -s -rs -p no:libtmux

test-playtest-offline:
	python -m pytest tests/test_playtest_runner.py -q -p no:libtmux

test-playtest-live:
	python -m pytest tests/live/playtest_runner.py -q -s -rs -p no:libtmux

test-golden-offline:
	python -m pytest tests/golden/test_preparation.py -q -p no:libtmux

golden-games:
	python -m pytest tests/golden/games.py -q -s -rs -p no:libtmux

test-web-export-config:
	python -m pytest tests/test_web_export_config.py -q -p no:libtmux

test-release-live:
	python -m pytest tests/generation/release_live.py tests/generation/storage_live.py -q -s -rs -p no:libtmux

test-web-export:
	python -m pytest tests/golden/web_export.py -q -s -rs -p no:libtmux

test-preview-serving:
	python -m pytest tests/test_preview_serving.py -q -p no:libtmux

type-check-frontend:
	cd frontend && npm run type-check -- --incremental false

test-web-ui: type-check-frontend
	cd frontend && node --test tests/game-client.test.mjs tests/billing-ui.test.mjs
	python -m pytest tests/test_ownership.py tests/test_preview_serving.py -q -p no:libtmux -k "library or thumbnail or download_without_bundle"

test-plans-ledger:
	python -m pytest tests/test_plans_ledger.py -q -p no:libtmux

test-plan-enforcement:
	python -m pytest tests/test_plan_enforcement.py -q -p no:libtmux

test-billing-policy:
	python -m pytest tests/test_billing_policy.py -q -p no:libtmux

test-admin-api:
	python -m pytest tests/test_admin_api.py -q -p no:libtmux

test-admin-ui: type-check-frontend
	cd frontend && node --test tests/admin-client.test.mjs

test-audio-backends:
	python -m pytest tests/test_audio_backends.py -q -p no:libtmux

test-art-comfyui:
	python -m pytest tests/test_art_comfyui.py -q -p no:libtmux

test-r045a:
	python -m pytest tests/live/r045/test_r045a.py -q -p no:libtmux

test-r045a-n-live:
	bash tests/live/r045/collect.sh N

test-r045a-live:
	bash tests/live/r045/collect.sh local

test-r044c:
	python -m pytest tests/live/r044/independent/test_r044c.py -q -p no:libtmux

test-r044c-live:
	bash tests/live/r044/independent/once.sh

test-r044c-controls-live:
	@set -eu; : "$${P:?}" "$${M:?}" "$${Q:?}"; umask 077; set -C; \
	  code=0; python -m tests.live.r044.independent.controls "$$P/panels" > "$$P/controls.jsonl" || code=$$?; \
	  echo "$$code" > "$$P/controls.exit"; exit "$$code"

test-r044c-transport-live:
	@set -eu; : "$${P:?}" "$${M:?}" "$${Q:?}"; umask 077; set -C; \
	  code=0; python -m pytest tests/live/r044/independent/transport.py -q -s -rs -p no:libtmux || code=$$?; \
	  echo "$$code" > "$$P/pytest.exit"; exit "$$code"

test-r044b:
	python -m pytest tests/live/r044/v5/test_r044b.py -q -p no:libtmux

test-r044b-live:
	@set -eu; : "$${P:?}" "$${M:?}" "$${Q:?}"; umask 077; \
	python -c 'from tests.live.r044.v5.known import validate; validate()'; \
	mkdir "$$P/v5"; \
	for split in first second third fourth stress contrasts development historical design transfer; do \
	  code=0; python -m tests.live.r044.v5.live "$$P/all" "tests/live/artifacts/r044/v5/$$split.sha256" \
	    > "$$P/v5/$$split.jsonl" || code=$$?; \
	  echo "$$split $$code" | tee -a "$$P/v5/exits.txt"; \
	  test "$$code" = 0 || exit "$$code"; \
	done

test-r044:
	python -m pytest tests/live/r044/test_r044_diagnostic.py -q -p no:libtmux

test-r044-live:
	@set -eu; : "$${P:?}" "$${M:?}" "$${Q:?}"; umask 077; \
	mkdir "$$P/observations"; \
	for split in fourth historical design transfer; do \
	  code=0; python -m tests.live.r044.live "$$P/all" "tests/live/artifacts/r044/frozen/$$split.sha256" \
	    > "$$P/observations/$$split.jsonl" || code=$$?; \
	  echo "$$split $$code" | tee -a "$$P/observations/exits.txt"; \
	  test "$$code" = 0 || exit "$$code"; \
	done

test-r043:
	python -m pytest tests/live/r043/test_r043_diagnostic.py -q -p no:libtmux

test-r043-transport-live:
	python -m pytest tests/live/r043/transport.py -q -s -rs -p no:libtmux

test-r042:
	python -m pytest tests/live/r042/test_diagnostic.py -q -p no:libtmux

test-r042-transport-live:
	python -m pytest tests/live/r042/transport.py -q -s -rs -p no:libtmux

test-r041:
	python -m pytest tests/generation/test_r041.py -q -p no:libtmux

test-r041-transport-live:
	python -m pytest tests/live/r041/transport.py -q -s -rs -p no:libtmux

test-art-png:
	python -m pytest tests/generation/test_single_png.py tests/generation/test_r04_diagnostic.py -q -p no:libtmux

test-art-png-live:
	python -m pytest tests/generation/single_png_live.py -q -s -rs -p no:libtmux

test-art-png-novel-live:
	python -m pytest tests/live/r04/novel.py -q -s -rs -p no:libtmux

test-animation-assets:
	python -m pytest tests/generation/test_animation_assets.py -q -p no:libtmux

test-animation-assets-live:
	python -m pytest tests/generation/animation_live.py -q -s -rs -p no:libtmux

test-player-animation:
	python -m pytest tests/test_player_animation.py tests/generation/test_animation_assets.py::test_player_animation_after_generation -q -p no:libtmux

test-player-animation-live:
	python -m pytest tests/live/player_animation.py -q -s -rs -p no:libtmux

test-scene-policy-live:
	python -m pytest tests/generation/scene_policy_live.py tests/generation/generated_policy_live.py tests/generation/media_policy_live.py tests/generation/release_policy_live.py tests/generation/delivery_live.py -q -s -rs -p no:libtmux

test-kotodama-s08-live:
	python -m pytest tests/generation/s08/admission_live.py tests/generation/s08/choice_live.py -q -s -rs -p no:libtmux

test-prompt-start:
	python -m pytest tests/generation/test_prompt_start.py tests/generation/test_ir3_planner.py tests/generation/test_standard_only.py tests/generation/test_scene_policy.py tests/generation/s08/test_acceptance.py tests/generation/test_s08_regression.py -q -p no:libtmux

test-ir3-planner-live:
	python -m pytest tests/live/ir3_planner.py -q -s -rs -p no:libtmux

test-one-prompt-ui: type-check-frontend
	cd frontend && node --test tests/one-prompt-ui.test.mjs

test-one-prompt-ui-live:
	python -m pytest tests/generation/one_prompt_ui.py tests/generation/safety_ui_live.py -q -s -rs -p no:libtmux

test-wizard-lore: type-check-frontend
	cd frontend && node --test tests/wizard-lore.test.mjs
	python -m pytest tests/generation/test_wizard_lore.py -q -p no:libtmux

test-wizard-lore-live:
	python -m pytest tests/generation/wizard_lore_live.py -q -s -rs -p no:libtmux

test-auto-web-export: type-check-frontend
	python -m pytest tests/generation/test_auto_web_export.py -q -p no:libtmux
	cd frontend && node --test tests/auto-web-export.test.mjs

test-auto-web-export-live:
	python -m pytest tests/generation/auto_web_live.py -q -s -rs -p no:libtmux

test-stage-eta: type-check-frontend
	python -m pytest tests/generation/test_stage_eta.py -q -p no:libtmux
	cd frontend && node --test tests/stage-eta.test.mjs

test-stage-eta-live:
	python -m pytest tests/generation/stage_eta_live.py -q -s -rs -p no:libtmux

test-durable-generation:
	python -m pytest tests/generation/test_durable_generation.py -q -p no:libtmux

test-durable-generation-live:
	python -m pytest tests/generation/durable_generation_live.py -v -s -rs -p no:libtmux

test-reservation-recovery:
	python -m pytest tests/generation/test_reservation_recovery.py -q -rs -p no:libtmux

test-run-history: type-check-frontend
	python -m pytest tests/generation/test_run_history.py tests/test_admin_api.py -q -rs -p no:libtmux
	cd frontend && node --test tests/run-history.test.mjs

test-run-history-live:
	python -m pytest tests/generation/run_history_live.py -q -s -rs -p no:libtmux

test-vlm-qa:
	python -m pytest tests/test_playtest_runner.py::TestVisualQA -q -p no:libtmux

test-worker-dispatch:
	python -m pytest tests/test_worker_dispatch.py \
		tests/generation/test_auto_web_export.py::test_worker_dispatch_through_start_and_manual_export -q -p no:libtmux

test-worker-dispatch-live:
	python -m pytest tests/generation/worker_live.py -q -s -rs -p no:libtmux

test-worker-sandbox:
	python -m pytest tests/test_worker_sandbox.py -q -p no:libtmux

test-fastlane-workdir:
	python -m pytest tests/test_fastlane_workdir.py -q -p no:libtmux

test-prompt-benchmark:
	python -m pytest tests/generation/prompt_benchmark/test_prompt_benchmark.py -q -p no:libtmux

test-hybrid-baseline:
	python -m pytest tests/generation/prompt_benchmark/test_hybrid_baseline.py -q -s -p no:libtmux

test-prompt-benchmark-live:
	python -m pytest tests/generation/prompt_benchmark/live.py -q -s -rs -p no:libtmux

verify-offline: test-r045a test-r044c test-r044b test-r044 test-r043 test-r042 test-r041 test-art-png test-ir3-pck test-ir3-projectile test-ir3-first-person test-ir3-flight test-ir3-acceptance test-ir3-novel-inputs test-ir3-benchmark test-ir3-targeted-repair test-ir3-web-budget test-ir3-feedback test-ir3-module-chain test-ir3-module-rollback test-ir3-module-edit test-ir3-module-manifest test-ir3-module-api test-ir3-music test-ir3-sfx test-ir3-clip-control test-ir3-rig test-ir3-style test-ir3-model-cache test-ir3-model-pipeline test-ir3-blender-worker test-ir3-asset-recipe test-ir3-hybrid-loop test-ir3-progression test-ir3-rebuild test-ir3-build test-ir3-squad-combat test-ir3-group-order test-ir3-selection test-ir3-cafe-loop test-ir3-save test-ir3-rewards test-ir3-brain test-ir3-navigation test-ir3-melee test-ir3-order test-ir3-ledger test-ir3-web test-ir3-route test-ir3-zone-change test-ir3-mode test-ir3-state test-ir3-interact test-ir3-walk test-prompt-benchmark test-hybrid-baseline test-plans-ledger test-repo-hygiene test-offline smoke-agents test-workspace test-orchestration test-status-health test-ir-validator test-levelgen test-ir-assembler test-agent-models test-level-validator test-auth test-ownership test-module-movement test-module-dialogue test-module-quest test-module-interactable test-module-combat test-integrator-geometry test-player-binding test-integrator-data test-orchestration-ir test-l10n-merge test-l10n-repair test-locale-output test-generation-integration test-generation-audio test-runtime-audio-map test-playtest-offline test-golden-offline test-web-export-config test-preview-serving test-web-ui test-plan-enforcement test-billing-policy test-admin-api test-admin-ui test-audio-backends test-art-comfyui test-animation-assets test-player-animation test-prompt-start test-one-prompt-ui test-wizard-lore test-auto-web-export test-vlm-qa test-worker-sandbox test-worker-dispatch test-stage-eta test-durable-generation test-reservation-recovery test-run-history test-fastlane-workdir
	@echo "Offline verification complete."

# -----------------------------------------------------------------------------
# BUILD & DEPLOY
# -----------------------------------------------------------------------------
build:
	@echo "Building production Docker images..."
	docker compose build backend godot-headless frontend nginx

deploy:
	@echo "Deploying to production..."
	docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build

backup:
	@echo "Creating backup..."
	docker exec kotodama-postgres pg_dump -U kotodama kotodama > backup_$(shell date +%Y%m%d_%H%M%S).sql
	docker compose run --rm --no-deps -T -v "$(PWD):/backup" --entrypoint sh minio \
		-c 'mc alias set local http://minio:9000 "$$MINIO_ROOT_USER" "$$MINIO_ROOT_PASSWORD" && mc cp --recursive local/kotodama-assets /backup/minio_backup/ || true'

clean:
	@echo "Cleaning build artifacts..."
	rm -rf frontend/.next frontend/node_modules/.cache
	rm -rf __pycache__ backend/**/__pycache__
	rm -rf .pytest_cache .mypy_cache .ruff_cache
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

lint:
	@echo "Running linters..."
	ruff check backend/ godot_core/
	black --check backend/ godot_core/
	mypy backend/

# -----------------------------------------------------------------------------
# DATABASE
# -----------------------------------------------------------------------------
migrate:
	@echo "Running database migrations..."
	python -m backend.db.billing

migrate-new:
	@echo "Creating new migration..."
	alembic revision --autogenerate -m "$(msg)"

# -----------------------------------------------------------------------------
# DOCKER
# -----------------------------------------------------------------------------
docker-up:
	docker compose up -d

docker-up-infra:
	docker compose up -d postgres minio redis

docker-down:
	docker compose down

logs:
	docker compose logs -f --tail=100

# -----------------------------------------------------------------------------
# AI MODELS / STORAGE
# -----------------------------------------------------------------------------
ollama-pull:
	@echo "Pulling models into native WSL2 Ollama (LLM runs outside Docker for AMD ROCm GPU access)..."
	ollama pull nomic-embed-text
	ollama pull qwen2.5-coder:32b
	ollama pull qwen2.5:32b
	@echo "Locally available models:"
	ollama list

minio-create-buckets:
	@echo "Creating MinIO buckets..."
	docker exec kotodama-minio sh -c 'mc alias set local http://localhost:9000 "$$MINIO_ROOT_USER" "$$MINIO_ROOT_PASSWORD" && mc mb -p local/kotodama-assets local/kotodama-builds || true'
