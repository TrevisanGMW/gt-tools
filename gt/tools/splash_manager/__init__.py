"""Manage the native Maya startup splash across interactive Maya versions."""

__version__ = "1.8.0"


def launch_tool():
    """Opens the shared splash library in Maya."""
    from gt.tools.splash_manager.splash_manager_controller import SplashManagerController
    from gt.tools.splash_manager.splash_manager_runtime import maya_model
    from gt.tools.splash_manager.splash_manager_view import SplashManagerView
    from gt.ui.qt_utils import QtApplicationContext

    with QtApplicationContext() as context:
        view = SplashManagerView(parent=context.get_parent())
        SplashManagerController(maya_model(), view)
