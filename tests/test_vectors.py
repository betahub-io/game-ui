"""The behaviour vectors every engine's tests read: well formed, and each traced to the Unreal
model test it was taken from."""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bhui import project  # noqa: E402

VECTORS = os.path.join(project.REPO, "vectors", "report_screen_model.json")
UNREAL = os.environ.get("BHUI_UNREAL", os.path.join(os.path.dirname(project.REPO), "unreal-plugin"))
UNREAL_MODEL_TEST = os.path.join(UNREAL, "Source", "BetaHubBugReporter", "Private", "Tests",
                                 "BH_ReportScreenModelTest.cpp")
TEST_NAME = re.compile(r'IMPLEMENT_SIMPLE_AUTOMATION_TEST\(\w+, "BetaHub\.ReportScreen\.(?:Model\.)?(\w+)"')


def sources(vectors):
    yield from (s["from"] for s in vectors["focus"])
    yield from (c["from"] for c in vectors["cases"])
    for cases in vectors["functions"].values():
        yield from (c["from"] for c in cases)


class VectorsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(VECTORS, encoding="utf-8") as fh:
            cls.vectors = json.load(fh)

    def test_cases_override_only_known_state(self):
        base = set(self.vectors["base"])
        for case in self.vectors["cases"]:
            self.assertLessEqual(set(case["state"]), base, case["name"])

    @unittest.skipUnless(os.path.isfile(UNREAL_MODEL_TEST), "needs ../unreal-plugin")
    def test_every_vector_names_an_unreal_model_test(self):
        with open(UNREAL_MODEL_TEST, encoding="utf-8") as fh:
            tests = set(TEST_NAME.findall(fh.read()))
        self.assertTrue(tests)
        self.assertLessEqual(set(sources(self.vectors)), tests)


if __name__ == "__main__":
    unittest.main()
