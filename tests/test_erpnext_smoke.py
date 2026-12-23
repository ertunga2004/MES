"""Run the ERPNext smoke tool's offline examples in the project test suite."""

import ortam_izolasyonu
import doctest

from tools import erpnext_smoke


def load_tests(_loader, tests, _pattern):
    tests.addTests(doctest.DocTestSuite(erpnext_smoke))
    return tests
