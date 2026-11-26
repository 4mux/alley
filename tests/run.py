"""make test: every test here, on the python Alley itself uses (alley --run)."""
import os
import sys
import tempfile
import unittest

here = os.path.dirname(os.path.abspath(__file__))
# sessions saved by the Alleys the tests open go here, not over the user's
state = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = state.name
# the Alleys the tests open stay out of sight, and never take the focus from
# the user's own windows; hidden, kitty lays them out all the same
os.environ.setdefault('ALLEY_START_AS', 'hidden')
result = unittest.TextTestRunner(verbosity=2).run(
    unittest.defaultTestLoader.discover(here, top_level_dir=here))
sys.exit(not result.wasSuccessful())
