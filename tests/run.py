"""make test: every test here, on the python Alley itself uses (alley --run)."""
import os
import sys
import unittest

here = os.path.dirname(os.path.abspath(__file__))
result = unittest.TextTestRunner(verbosity=2).run(
    unittest.defaultTestLoader.discover(here, top_level_dir=here))
sys.exit(not result.wasSuccessful())
