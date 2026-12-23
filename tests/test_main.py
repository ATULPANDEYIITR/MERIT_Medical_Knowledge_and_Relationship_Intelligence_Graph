import unittest

from src.merit import __version__
from src.merit.store import ENTITY_KINDS, RELATIONSHIP_TYPES


class MainModuleTests(unittest.TestCase):
    def test_package_version_and_graph_vocabulary(self) -> None:
        self.assertEqual(__version__, "1.2.0")
        self.assertIn("condition", ENTITY_KINDS)
        self.assertIn("symptom_of", RELATIONSHIP_TYPES)


if __name__ == "__main__":
    unittest.main()
