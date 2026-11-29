#!/bin/sh
# Run the test suite in a Linux container. Extra arguments go to pytest.
export MSYS_NO_PATHCONV=1
here=$(pwd -W 2>/dev/null || pwd)
exec docker run --rm -v "$here:/app:ro" ${TEST_NET:+--network $TEST_NET} -e AIE_TEST_DATABASE_URL -e PYTHONPATH=/app \
  aie-test:1 python -m pytest -q -p no:cacheprovider "$@"
