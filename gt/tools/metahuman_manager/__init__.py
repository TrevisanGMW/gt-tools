"""
MetaHuman Manager - Sets up Epic's MetaHuman for Maya package, turns a MetaHuman Creator "DCC Export" into a
character package (face and body rigs), fits the face to custom head meshes, and exports an auto rigger biped
project that drives the MetaHuman body.

Where things live:
    __init__.py                         Entry point (launch_tool).
    metahuman_manager_view.py           Widgets only (Setup, Character, Custom Face Mesh, Body Rig and Report tabs).
    metahuman_manager_controller.py     Wiring, background work (copies, assembly) and package actions.
    metahuman_manager_fit.py            Custom Face Mesh tab actions (landmarks, guide pictures, apply).
    metahuman_manager_biped.py          Biped rig project export aligned to the MetaHuman skeleton.
    metahuman_manager_model.py          Settings, project context, custom mesh list (pure Python).
    metahuman_manager_constants.py      Defaults and help text.
Shared logic lives in gt.core.metahuman.
"""

import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Tool Version
__version_tuple__ = (1, 0, 0)
__version_suffix__ = ""
__version__ = ".".join(str(number) for number in __version_tuple__) + __version_suffix__


def launch_tool(project_dir="", package_dir="", on_package_ready=None, start_tab=None):
    """Launches MetaHuman Manager (entry point used by the menu and the auto rigger).

    Args:
        project_dir (str, optional): Rig project folder (new packages are suggested inside it).
        package_dir (str, optional): Character package to open.
        on_package_ready (callable, optional): Called with the package folder when a package is built or sent.
        start_tab (int, optional): Tab to show first (see metahuman_manager_constants TAB_*).

    Returns:
        MetaHumanManagerController: Controller of the launched tool.
    """
    from gt.tools.metahuman_manager import metahuman_manager_controller
    from gt.tools.metahuman_manager import metahuman_manager_model
    from gt.tools.metahuman_manager import metahuman_manager_view
    from gt.ui import qt_utils

    with qt_utils.QtApplicationContext() as context:
        view = metahuman_manager_view.MetaHumanManagerView(parent=context.get_parent(), version=__version__)
        model = metahuman_manager_model.MetaHumanManagerModel(project_dir=project_dir, package_dir=package_dir)
        controller = metahuman_manager_controller.MetaHumanManagerController(
            model=model, view=view, on_package_ready=on_package_ready)
        if start_tab is not None:
            view.tabs.setCurrentIndex(start_tab)
        return controller


if __name__ == "__main__":
    launch_tool()
