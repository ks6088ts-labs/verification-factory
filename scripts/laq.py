"""Run a KQL query against the environment's Log Analytics workspace (uses the az CLI login)."""

import json
import subprocess
import sys

ws = subprocess.check_output(["azd", "env", "get-value", "LOG_ANALYTICS_WORKSPACE_ID"], text=True).strip()
token = subprocess.check_output(["az", "account", "get-access-token", "--resource", "https://api.loganalytics.io", "--query", "accessToken", "-o", "tsv"], text=True).strip()
import urllib.request

req = urllib.request.Request(
    f"https://api.loganalytics.io/v1/workspaces/{ws}/query", data=json.dumps({"query": sys.argv[1]}).encode(), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
)
data = json.load(urllib.request.urlopen(req, timeout=120))
for t in data["tables"]:
    cols = [c["name"] for c in t["columns"]]
    print("\t".join(cols))
    for r in t["rows"]:
        print("\t".join(str(x) for x in r))
