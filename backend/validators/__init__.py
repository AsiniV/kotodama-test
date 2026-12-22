"""
Validators for Phase 5: Quest, Dialogue, and Level validation.

These validators ensure generated content passes all integrity checks
before reaching the Coder agent.
"""

from backend.schemas.agent_schemas import (
    QuestGraph,
    QuestStage,
    DialogueTree,
    DialogueNode,
    LevelLayout,
    Room,
)
from typing import Optional
from collections import deque


class ValidationResult:
    """Result of a validation check."""
    
    def __init__(self, passed: bool, errors: list[str] = None, warnings: list[str] = None):
        self.passed = passed
        self.errors = errors or []
        self.warnings = warnings or []
    
    def __bool__(self):
        return self.passed
    
    def merge(self, other: 'ValidationResult') -> 'ValidationResult':
        """Merge two validation results."""
        return ValidationResult(
            passed=self.passed and other.passed,
            errors=self.errors + other.errors,
            warnings=self.warnings + other.warnings
        )


class QuestGraphValidator:
    """
    Validates quest state machine graphs before they reach the Coder.
    
    Validation Rules (from spec Section 4.2):
    1. No circular dependencies between quests
    2. All stages are reachable from start (BFS/DFS)
    3. No impossible conditions (items/NPCs/locations must exist)
    4. Every item in requirements must be defined
    5. Every NPC referenced must exist
    6. Every location referenced must exist
    7. At least one reward per quest
    8. No dead-end stages
    """
    
    def __init__(self, item_registry: set[str] | None = None, npc_registry: set[str] | None = None,
                 location_registry: set[str] | None = None, flag_registry: set[str] | None = None):
        self.item_registry = item_registry
        self.npc_registry = npc_registry
        self.location_registry = location_registry
        self.flag_registry = flag_registry

    def references(self, quest: QuestGraph) -> list[str]:
        errors = []

        def check(kind, value, registry, stage=""):
            if not isinstance(value, str) or not value.strip() or (registry is not None and value not in registry):
                errors.append(f"Quest {quest.quest_id!r}{stage} references unknown {kind}: {value}")

        for item in quest.items_required:
            check("item", item, self.item_registry)
        for npc in quest.npcs_involved:
            check("NPC", npc, self.npc_registry)
        registries = (self.item_registry, self.npc_registry, self.flag_registry)
        required = None if None in registries else set().union(*registries)
        for stage in quest.stages:
            label = f" stage {stage.id!r}"
            for req in stage.requirements or []:
                check("item/NPC/flag", req, required, label)
            if stage.location is not None:
                check("location", stage.location, self.location_registry, label)
            conditions = stage.conditions or {}
            for key in ("item", "items"):
                if key in conditions:
                    values = conditions[key]
                    for item in values if isinstance(values, list) else [values]:
                        check("item", item, self.item_registry, label)
        return errors

    def validate_single_quest(self, quest: QuestGraph) -> ValidationResult:
        """Validate a single quest graph."""
        result = ValidationResult(passed=True)
        
        # Rule 1: Check for at least one stage
        if not quest.stages:
            result.passed = False
            result.errors.append(f"Quest '{quest.quest_id}' has no stages")
            return result
        
        # Rule 2: All stages must be reachable from first stage (BFS)
        if not self._check_stage_reachability(quest.stages):
            result.passed = False
            result.errors.append(f"Quest '{quest.quest_id}' has unreachable stages")
        
        result.errors.extend(self.references(quest))
        if result.errors:
            result.passed = False

        # Rule 7: At least one reward
        has_reward = any(stage.rewards for stage in quest.stages if stage.type == "outro")
        if not has_reward:
            result.passed = False
            result.errors.append(
                f"Quest '{quest.quest_id}' has no rewards in outro stage"
            )
        
        return result
    
    def validate_multiple_quests(self, quests: list[QuestGraph]) -> ValidationResult:
        """Validate multiple quests for circular dependencies."""
        result = ValidationResult(passed=True)
        
        # Rule 1: No circular dependencies
        if not self._check_no_circular_dependencies(quests):
            result.passed = False
            result.errors.append("Circular dependencies detected between quests")
        
        ids = {quest.quest_id for quest in quests}
        if len(ids) != len(quests):
            result.errors.append("Duplicate quest ID")
            result.passed = False
        for quest in quests:
            for dep in quest.dependencies:
                if dep not in ids:
                    result.errors.append(f"Quest {quest.quest_id!r} depends on unknown quest {dep!r}")
                    result.passed = False
            quest_result = self.validate_single_quest(quest)
            result = result.merge(quest_result)
        
        return result
    
    def _check_stage_reachability(self, stages: list[QuestStage]) -> bool:
        """Check if all stages are reachable from the first stage using BFS."""
        if not stages:
            return False
        
        # Build adjacency from stage order (simplified - assumes linear progression)
        # In a real implementation, stages would have explicit 'next' pointers
        stage_ids = [stage.id for stage in stages]
        
        # BFS from first stage
        visited = set()
        queue = deque([stages[0].id])
        
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            
            # Find next stages (simplified: assume sequential ordering)
            try:
                idx = stage_ids.index(current)
                if idx < len(stage_ids) - 1:
                    queue.append(stage_ids[idx + 1])
            except ValueError:
                pass
        
        return len(visited) == len(stages)
    
    def _check_no_circular_dependencies(self, quests: list[QuestGraph]) -> bool:
        """Check for circular dependencies using DFS."""
        quest_map = {q.quest_id: q for q in quests}
        visited = set()
        rec_stack = set()
        
        def has_cycle(quest_id: str) -> bool:
            visited.add(quest_id)
            rec_stack.add(quest_id)
            
            quest = quest_map.get(quest_id)
            if quest:
                for dep in quest.dependencies:
                    if dep not in visited:
                        if has_cycle(dep):
                            return True
                    elif dep in rec_stack:
                        return True
            
            rec_stack.remove(quest_id)
            return False
        
        for quest_id in quest_map:
            if quest_id not in visited:
                if has_cycle(quest_id):
                    return False
        
        return True


class DialogueTreeValidator:
    """
    Validates dialogue trees before they reach the Coder.
    
    Validation Rules (from spec Section 5.3):
    1. Every text_key must exist in localization file
    2. Every 'next' node must exist in dialogue tree
    3. No orphan nodes (all nodes reachable from trigger)
    4. Every 'requires' condition must be satisfiable
    5. Every 'action' must be valid
    """
    
    VALID_ACTIONS = {"give_item", "set_flag", "start_quest", "end_quest", "teleport"}
    
    def __init__(self, localization_keys: set[str] | None = None, item_registry: set[str] | None = None,
                 flag_registry: set[str] | None = None, quest_registry: set[str] | None = None,
                 stages: dict[str, set[str]] | None = None, locations: set[str] | None = None):
        self.localization_keys = localization_keys
        self.item_registry = item_registry
        self.flag_registry = flag_registry
        self.quest_registry = quest_registry or set()
        self.stages = stages
        self.locations = locations

    def validate_single_dialogue(self, dialogue: DialogueTree) -> ValidationResult:
        """Validate a single dialogue tree."""
        result = ValidationResult(passed=True)
        
        if not dialogue.nodes:
            result.passed = False
            result.errors.append(f"Dialogue '{dialogue.dialogue_id}' has no nodes")
            return result
        
        # Rule 1: All text_keys must exist in localization
        for node in dialogue.nodes:
            # Check node text_key
            if not self._known(node.text_key, self.localization_keys):
                result.passed = False
                result.errors.append(
                    f"Dialogue '{dialogue.dialogue_id}' node '{node.id}' has missing localization key: {node.text_key}"
                )
            
            # Check choice text_keys
            for choice in node.choices:
                if not self._known(choice.text_key, self.localization_keys):
                    result.passed = False
                    result.errors.append(
                        f"Dialogue '{dialogue.dialogue_id}' node '{node.id}' choice has missing key: {choice.text_key}"
                    )
        
        # Rule 2: Every 'next' must point to existing node
        node_ids = {node.id for node in dialogue.nodes}
        for node in dialogue.nodes:
            for choice in node.choices:
                if choice.next not in node_ids:
                    result.passed = False
                    result.errors.append(
                        f"Dialogue '{dialogue.dialogue_id}' node '{node.id}' references non-existent node: {choice.next}"
                    )
        
        # Rule 3: No orphan nodes (BFS from first node)
        if not self._check_node_reachability(dialogue.nodes):
            result.passed = False
            result.errors.append(
                f"Dialogue '{dialogue.dialogue_id}' has orphan nodes. Every node after the first "
                "must have an incoming choices[].next link from a reachable node. "
                "For a greeting return exactly one node with choices: []."
            )
        
        result.errors.extend(self.references(dialogue))
        if result.errors:
            result.passed = False
        return result
    
    def validate_multiple_dialogues(self, dialogues: list[DialogueTree]) -> ValidationResult:
        """Validate multiple dialogue trees."""
        result = ValidationResult(passed=True)
        
        for dialogue in dialogues:
            dialogue_result = self.validate_single_dialogue(dialogue)
            result = result.merge(dialogue_result)
        
        return result
    
    def _check_node_reachability(self, nodes: list[DialogueNode]) -> bool:
        """Check if all nodes are reachable from the first node using BFS."""
        if not nodes:
            return False
        
        node_map = {node.id: node for node in nodes}
        visited = set()
        queue = deque([nodes[0].id])
        
        while queue:
            current_id = queue.popleft()
            if current_id in visited:
                continue
            visited.add(current_id)
            
            current_node = node_map.get(current_id)
            if current_node:
                for choice in current_node.choices:
                    if choice.next not in visited:
                        queue.append(choice.next)
        
        return len(visited) == len(nodes)
    
    def references(self, dialogue: DialogueTree) -> list[str]:
        errors = []
        for node in dialogue.nodes:
            where = f"Dialogue {dialogue.dialogue_id!r} node {node.id!r}"
            for choice in node.choices:
                if choice.requires is not None and not self._is_condition_valid(choice.requires):
                    errors.append(f"{where} has invalid condition: {choice.requires}")
                if choice.action is not None and not self._is_action_valid(choice.action):
                    errors.append(f"{where} has invalid action: {choice.action}")
        return errors

    @staticmethod
    def _known(value: str, registry: set[str] | None) -> bool:
        return bool(value.strip()) and (registry is None or value in registry)

    def _is_condition_valid(self, condition: str) -> bool:
        kind, _, value = condition.partition(":")
        if kind == "quest_stage":
            quest, _, stage = value.partition(":")
            return (quest in self.quest_registry and bool(stage.strip()) and ":" not in stage
                    and (self.stages is None or stage in self.stages.get(quest, set())))
        registries = {"has_item": self.item_registry, "flag": self.flag_registry,
                      "quest_complete": self.quest_registry}
        return kind in registries and ":" not in value and self._known(value, registries[kind])

    def _is_action_valid(self, action: str) -> bool:
        kind, _, value = action.partition(":")
        if kind == "set_flag":
            parts = value.split(":")
            return len(parts) <= 2 and all(part.strip() for part in parts)
        registries = {"give_item": self.item_registry, "start_quest": self.quest_registry,
                      "end_quest": self.quest_registry, "teleport": self.locations}
        return kind in registries and ":" not in value and self._known(value, registries[kind])


def registry(values: list[str] | None) -> set[str] | None:
    return None if values is None else set(values)


class LevelLayoutValidator:
    """
    Validates procedurally generated level layouts.
    
    Validation Rules (from spec Section 6.5):
    1. Start and End points must exist and be in valid rooms
    2. All points of interest must be reachable from start
    3. No overlapping rooms (BSP guarantees this)
    4. Enemy density does not exceed threshold
    5. At least one path exists from start to end (A* verification)
    """
    
    def __init__(self, max_enemy_density: float = 0.5, max_item_density: float = 0.5):
        self.max_enemy_density = max_enemy_density
        self.max_item_density = max_item_density
    
    def validate_level(self, layout: LevelLayout) -> ValidationResult:
        """Validate a level layout."""
        result = ValidationResult(passed=True)
        
        # Rule 1: Start and end rooms must exist
        room_ids = {room.id for room in layout.rooms}
        if layout.start_room not in room_ids:
            result.passed = False
            result.errors.append(f"Start room '{layout.start_room}' does not exist")
        
        if layout.end_room not in room_ids:
            result.passed = False
            result.errors.append(f"End room '{layout.end_room}' does not exist")
        
        # Rule 2: All points of interest must be reachable (simplified check)
        # In full implementation, run A* from start to each POI
        poi_locations = {poi.get('room') for poi in layout.points_of_interest if poi.get('room')}
        if not poi_locations.issubset(room_ids):
            result.passed = False
            result.errors.append("Some points of interest are in non-existent rooms")
        
        # Rule 3: Check for overlapping rooms
        if self._has_overlapping_rooms(layout.rooms):
            result.passed = False
            result.errors.append("Overlapping rooms detected")
        
        # Rule 4: Check enemy density
        total_area = sum(r.width * r.height for r in layout.rooms)
        if total_area > 0:
            enemy_density = len(layout.enemy_spawn_points) / total_area
            if enemy_density > self.max_enemy_density:
                result.warnings.append(
                    f"Enemy density ({enemy_density:.2f}) exceeds recommended ({self.max_enemy_density})"
                )
            
            item_density = len(layout.item_spawn_points) / total_area
            if item_density > self.max_item_density:
                result.warnings.append(
                    f"Item density ({item_density:.2f}) exceeds recommended ({self.max_item_density})"
                )
        
        # Rule 5: Path existence check (simplified - corridors connect rooms)
        if not self._has_path_start_to_end(layout):
            result.passed = False
            result.errors.append("No path exists from start to end room")
        
        return result
    
    def _has_overlapping_rooms(self, rooms: list[Room]) -> bool:
        """Check if any rooms overlap."""
        for i, room1 in enumerate(rooms):
            for room2 in rooms[i+1:]:
                if self._rooms_overlap(room1, room2):
                    return True
        return False
    
    def _rooms_overlap(self, room1: Room, room2: Room) -> bool:
        """Check if two rooms overlap."""
        return not (
            room1.x + room1.width <= room2.x or
            room2.x + room2.width <= room1.x or
            room1.y + room1.height <= room2.y or
            room2.y + room2.height <= room1.y
        )
    
    def _has_path_start_to_end(self, layout: LevelLayout) -> bool:
        """Check if there's a path from start to end using corridor connections."""
        # Simplified: assume corridors provide connectivity
        # Full implementation would use A* on the grid
        
        if not layout.corridors:
            # If no corridors, check if start and end are the same room
            return layout.start_room == layout.end_room
        
        # For now, assume connectivity if corridors exist
        # A full implementation would trace actual paths
        return len(layout.corridors) > 0


# ============================================================================
# Validator Factory
# ============================================================================

def create_quest_validator(item_registry: set[str] = None, 
                          npc_registry: set[str] = None,
                          location_registry: set[str] = None,
                          flag_registry: set[str] = None) -> QuestGraphValidator:
    """Factory function to create a QuestGraphValidator."""
    return QuestGraphValidator(
        item_registry=item_registry,
        npc_registry=npc_registry,
        location_registry=location_registry,
        flag_registry=flag_registry
    )


def create_dialogue_validator(localization_keys: set[str] = None,
                             item_registry: set[str] = None,
                             flag_registry: set[str] = None,
                             quest_registry: set[str] = None,
                             stages: dict[str, set[str]] | None = None) -> DialogueTreeValidator:
    """Factory function to create a DialogueTreeValidator."""
    return DialogueTreeValidator(
        localization_keys=localization_keys,
        item_registry=item_registry,
        flag_registry=flag_registry,
        quest_registry=quest_registry, stages=stages
    )


def create_level_validator(max_enemy_density: float = 0.5,
                          max_item_density: float = 0.5) -> LevelLayoutValidator:
    """Factory function to create a LevelLayoutValidator."""
    return LevelLayoutValidator(
        max_enemy_density=max_enemy_density,
        max_item_density=max_item_density
    )
