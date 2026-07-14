"""The render facade must re-export every thematic renderer exactly once."""

import inspect
import unittest

from kilnly import (
    render,
    render_commerce,
    render_core,
    render_glazes,
    render_kilns,
    render_materials,
    render_reports,
    render_studio,
    render_ware,
)

MODULES = [
    render_core,
    render_glazes,
    render_ware,
    render_kilns,
    render_studio,
    render_materials,
    render_commerce,
    render_reports,
]


class RenderModulesTest(unittest.TestCase):
    def test_facade_reexports_every_renderer(self) -> None:
        seen: dict[str, str] = {}
        for module in MODULES:
            for name, obj in inspect.getmembers(module, inspect.isfunction):
                if obj.__module__ != module.__name__:
                    continue
                self.assertNotIn(name, seen, f"{name} defined twice")
                seen[name] = module.__name__
                self.assertIs(getattr(render, name), obj)
        self.assertGreater(len(seen), 450)

    def test_no_render_module_is_a_god_file(self) -> None:
        for module in MODULES:
            lines = len(inspect.getsource(module).splitlines())
            self.assertLess(lines, 1400, module.__name__)
        # The facade itself is grouped imports only, not a god file.
        facade_lines = len(inspect.getsource(render).splitlines())
        self.assertLess(facade_lines, 600)


if __name__ == "__main__":
    unittest.main()
