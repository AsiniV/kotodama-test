# GameIR v3 extension API 1.0

<!-- Generated from backend/services/godot_v3/module_api.json by python -m scripts.ir3_module_api --write -->

Only GameIR v3 and the exact string `api_version="1.0"` are compatible.
The API version is independent of the save format. Core and WorldState remain private.

## IDs

WorldId is case-sensitive, 1–64 characters matching `^[A-Za-z0-9_][A-Za-z0-9_-]*$`.

- `PlayerId` (WorldId) — The implicit player of this world.
- `OwnerId` (WorldId) — An entity bound to a token, exchange, station or customer.
- `EntityId` (WorldId) — A world entity, including the player.
- `TokenId` (WorldId) — The token bound to the owner.
- `OperationId` — opaque journal string issued by WorldState, read only.

## Player commands

Send a data dictionary and an empty result dictionary via SignalBus `module_command_3d(request, result)`.

```json
{"api_version":"1.0","action":"attack","params":{"actor_id":"player"}}
```

All fields are required. Extra fields are rejected. Only the active character mode can authorize its actions.
Check `result.accepted` or the rejected field in `result.error`. An accepted swing can still be interrupted.

- `interact(owner_id: OwnerId, actor_id: PlayerId)` — Living player and owner in reach in the active zone. Respect one-shot flags, full price, locks and order stage. Events `module_token_granted`, `module_exchanged_3d`, `module_order_action_3d`.
- `attack(actor_id: PlayerId)` — Living player with melee ready and an opposing body in range. Recheck a rigged swing at contact. Events `module_damaged_3d`, `module_defeated_3d`.

## Read-only SignalBus events

Observe committed effects. Never emit events or supply state, prices, damage or operation IDs.

- `module_token_granted(owner_id: OwnerId, actor_id: PlayerId, action: String, token_id: TokenId, operation_id: OperationId)`
- `module_exchanged_3d(owner_id: OwnerId, actor_id: PlayerId, operation_id: OperationId)`
- `module_order_action_3d(owner_id: OwnerId, actor_id: PlayerId, operation_id: OperationId)`
- `module_damaged_3d(target_id: EntityId, actor_id: EntityId, damage: int, health: int)`
- `module_defeated_3d(target_id: EntityId, actor_id: EntityId, operation_id: OperationId)`

## Planner visibility

The general 3D planner receives only this API projection alongside its existing catalog.
Dedicated workshop and model-set prompts retain their own schemas.

```json
{"api_version":"1.0","plan_fields":{"interact":["actions","ledger.exchanges","ledger.order"],"attack":["player_combat.melee","combat_zones"]}}
```
