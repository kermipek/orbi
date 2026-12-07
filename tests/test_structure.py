"""Paket bütünlüğü: modüller içe aktarılabiliyor mu, araç kayıtları tutarlı mı?"""
import importlib
import os
import pkgutil
import unittest

from tests import _env  # noqa: F401  (ortamı hazırlar)

import maskot


class StructureTests(unittest.TestCase):
    def test_all_modules_import(self):
        names = [m.name for m in pkgutil.walk_packages(maskot.__path__, "maskot.")
                 if not m.name.endswith("__main__")]
        self.assertGreater(len(names), 20)
        for name in names:
            with self.subTest(module=name):
                importlib.import_module(name)

    def test_registry_is_consistent(self):
        from maskot.tools import ACTION_TOOLS, TOOL_FUNCS, TOOL_LABELS, TOOLS, UNTRUSTED_TOOLS
        schema_names = [t["name"] for t in TOOLS]
        self.assertEqual(len(schema_names), len(set(schema_names)), "yinelenen araç şeması")
        self.assertEqual(set(schema_names), set(TOOL_FUNCS), "şema ile işlev kaydı uyuşmuyor")
        self.assertFalse(set(schema_names) - set(TOOL_LABELS), "etiketi olmayan araç var")
        self.assertTrue(ACTION_TOOLS <= set(TOOL_FUNCS))
        self.assertTrue(UNTRUSTED_TOOLS <= set(TOOL_FUNCS))
        for t in TOOLS:
            self.assertTrue(t["description"], t["name"])
            self.assertEqual(t["parameters"]["type"], "object", t["name"])

    def test_gemini_declarations(self):
        from maskot.agent import _gemini_declarations
        from maskot.tools import TOOLS
        decls = _gemini_declarations()
        self.assertEqual(len(decls), len(TOOLS))
        for d in decls:
            if "parameters" in d:                      # Gemini boş parametre nesnesini kabul etmez
                self.assertTrue(d["parameters"].get("properties"), d["name"])
                self.assertEqual(d["parameters"]["type"], "OBJECT")

    def test_launcher_files_exist(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for f in ("ai_maskot.py", "requirements.txt", os.path.join("maskot", "__main__.py")):
            self.assertTrue(os.path.exists(os.path.join(root, f)), f)

    def test_assets_dir_points_to_project_root(self):
        from maskot.constants import SCRIPT_DIR
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual(os.path.normcase(str(SCRIPT_DIR)), os.path.normcase(root))


if __name__ == "__main__":
    unittest.main()
