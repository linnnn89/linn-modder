import importlib

bl_info = {
    "name": "KKChara Live Tracing",
    "author": "KKChara project",
    "version": (0, 26, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > KKChara",
    "description": "Head, clothing P0-P5, and rendering/MMD workflows with fail-closed reproducibility contracts",
    "category": "3D View",
}


def register():
    from . import addon, core, p4_sb3, tutorial_clothing

    importlib.reload(core)
    importlib.reload(p4_sb3)
    importlib.reload(tutorial_clothing)
    importlib.reload(addon)
    addon.register()


def unregister():
    from . import addon

    addon.unregister()
