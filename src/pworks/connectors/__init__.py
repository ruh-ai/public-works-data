import importlib
import pkgutil


def _load():
    for m in pkgutil.iter_modules(__path__):
        if m.name not in ("base",):
            importlib.import_module(f"{__name__}.{m.name}")


_load()
load_all = True
