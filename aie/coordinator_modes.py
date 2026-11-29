"""How much of the system an investigation uses. Shared by the coordinator, API and evaluation."""
MODES = {
    "full": {"lab": True, "attacker": True},
    "full_no_lab": {"lab": False, "attacker": True},
    "full_no_attacker": {"lab": True, "attacker": False},
    "agent": {"lab": False, "attacker": False},
    "agent_lab": {"lab": True, "attacker": False},
}
