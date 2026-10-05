import pandas as pd
from app.core.config import get_settings
from sdk.passport import Passport

p = Passport("http://localhost:8000", get_settings().api_key,
             dataset="Loan Applications (demo)", actor="anas@notebook")
latest = p.latest_version()
print("latest version:", latest)

# build the next version from the seeded data we generate locally
from scripts.synthetic import make_versions
df = make_versions()[0][2]                    # the v3 frame
df = df[df["annual_income"] > 30_000]

with p.transform("filter", params={"rule": "annual_income > 30000"},
                 description="Removed very low income rows") as t:
    t.commit(df)

print(p.diff(latest, latest + 1, limit=0)["summary"])
print("valid:", p.verify()["valid"])