import os

os.environ.setdefault("MCP_SIGNING_KEY", "t" * 32)
# Always the test database, never an inherited one: the tests empty their tables.
os.environ["AIE_DATABASE_URL"] = os.environ.get("AIE_TEST_DATABASE_URL", "")
