# check_latency.py  ->  uv run python check_latency.py
import time
from sqlalchemy import create_engine, text
from app.core.config import get_settings

eng = create_engine(get_settings().database_url, pool_pre_ping=True)
with eng.connect() as c:
    t = time.time()
    for _ in range(10):
        c.execute(text("SELECT 1"))
    print(f"avg round trip: {(time.time() - t) / 10 * 1000:.0f} ms")