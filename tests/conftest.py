import os

os.environ.setdefault("MCP_SIGNING_KEY", "t" * 32)
os.environ.setdefault("AIE_DATABASE_URL", os.environ.get("AIE_TEST_DATABASE_URL", ""))
