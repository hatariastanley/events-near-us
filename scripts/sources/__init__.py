"""Discovery for lane source modules in scripts/sources/.

Every module in this package other than __init__.py may expose

    SOURCES = {source_name: callable_returning_raw_rows}

The loader imports each module independently: a broken or missing lane module
is recorded and skipped, never fatal to the run.
"""

import importlib
import sys
import traceback
from pathlib import Path

SOURCES_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = SOURCES_DIR.parent
ROOT = SCRIPTS_DIR.parent


def _prepare_import_path():
    """Make helper modules importable the same way in script and package mode."""
    for path in (str(SCRIPTS_DIR), str(ROOT)):
        if path not in sys.path:
            sys.path.insert(0, path)
    aliases = (
        ("fetch_events", "scripts.fetch_events"),
        ("event_utils", "scripts.event_utils"),
        ("clean_listings", "scripts.clean_listings"),
    )
    for short, full in aliases:
        if short in sys.modules and full not in sys.modules:
            sys.modules[full] = sys.modules[short]
        elif full in sys.modules and short not in sys.modules:
            sys.modules[short] = sys.modules[full]


def lane_module_names(directory=None):
    """Return lane module stems (e.g. ['community', 'venues']) in stable order."""
    base = Path(directory) if directory is not None else SOURCES_DIR
    return sorted(
        p.stem for p in base.glob("*.py")
        if p.stem != "__init__" and not p.stem.startswith("_")
    )


def load_lane_sources(errors=None, directory=None):
    """Import every lane module and merge its SOURCES mapping.

    Returns {source_name: callable}. Broken modules, non-dict SOURCES, and
    non-callable entries are skipped; when `errors` is a list, one
    {"module": ..., "error": ...} record is appended per problem.
    """
    _prepare_import_path()
    merged = {}
    package = __package__ or "sources"
    for name in lane_module_names(directory):
        try:
            if directory is not None:
                import importlib.util
                path = Path(directory) / f"{name}.py"
                spec = importlib.util.spec_from_file_location(f"_lane_test_{name}", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
            else:
                module = importlib.import_module(f"{package}.{name}")
        except ImportError as exc:
            if directory is None and package != "scripts.sources":
                try:
                    module = importlib.import_module(f"scripts.sources.{name}")
                except Exception as inner:
                    detail = "".join(traceback.format_exception_only(type(inner), inner)).strip()
                    print(f"sources.{name}: FAILED TO LOAD ({detail})", file=sys.stderr)
                    if errors is not None:
                        errors.append({"module": name, "error": detail})
                    continue
            else:
                detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
                print(f"sources.{name}: FAILED TO LOAD ({detail})", file=sys.stderr)
                if errors is not None:
                    errors.append({"module": name, "error": detail})
                continue
        except Exception as exc:
            detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            print(f"sources.{name}: FAILED TO LOAD ({detail})", file=sys.stderr)
            if errors is not None:
                errors.append({"module": name, "error": detail})
            continue
        mapping = getattr(module, "SOURCES", None)
        if not isinstance(mapping, dict):
            detail = "module has no SOURCES dict"
            print(f"sources.{name}: {detail}", file=sys.stderr)
            if errors is not None:
                errors.append({"module": name, "error": detail})
            continue
        for source_name, fn in mapping.items():
            if not callable(fn):
                detail = f"source {source_name!r} is not callable"
                print(f"sources.{name}: {detail}", file=sys.stderr)
                if errors is not None:
                    errors.append({"module": name, "error": detail})
                continue
            if source_name in merged:
                print(f"sources.{name}: duplicate source {source_name!r} ignored", file=sys.stderr)
                if errors is not None:
                    errors.append({"module": name, "error": f"duplicate source {source_name!r}"})
                continue
            merged[str(source_name)] = fn
    return merged
