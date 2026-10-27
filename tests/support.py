"""Synthetic confirmation fixtures; never approve a real user's project."""
from contextlib import ExitStack, contextmanager
from unittest.mock import patch
from claw2.catalog import catalog
from claw2.design import DesignStore

CATALOG = catalog()
BOARD = "board-esp32-s3-devkitc-1"


@contextmanager
def project_context(root, project):
    with ExitStack() as stack:
        for module in ("design", "catalog", "agent", "specialists", "firmware", "confirmations"):
            stack.enter_context(patch("claw2." + module + ".ROOT", root))
        for module in ("design", "catalog", "agent"):
            stack.enter_context(patch("claw2." + module + ".project_path", return_value=project))
        stack.enter_context(patch("claw2.catalog.catalog", return_value=CATALOG))
        stack.enter_context(patch("claw2.specialists.catalog", return_value=CATALOG))
        yield DesignStore("test")


@contextmanager
def approved_design(root, project, requirement="change"):
    with project_context(root, project) as store:
        store.record_message("user", requirement)
        state = store.propose_hardware(BOARD, [], "Synthetic test fixture")
        store.confirm_hardware(state["revision"])
        state = store.propose_wiring([], "No external parts in this test")
        store.confirm_wiring(state["revision"])
        yield store
