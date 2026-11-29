"""Apply migrations after 001, which is already in the shared database template."""
import asyncio
import os
from pathlib import Path

import asyncpg


async def main():
    for _ in range(300):
        try:
            conn = await asyncpg.connect(os.environ["DATABASE_URL"], timeout=2)
            break
        except (OSError, asyncpg.PostgresError, TimeoutError):
            await asyncio.sleep(0.1)
    files = sorted(Path("/shop/migrations").glob("*.sql"))
    for file in files[1:]:
        await conn.execute(file.read_text())
    await conn.execute("ANALYZE")
    await conn.close()


asyncio.run(main())
