import json
import sys

results = json.load(open(sys.argv[1]))["results"]["results"]
for row in sorted(results, key=lambda r: r["testIdx"]):
    parts = {c["assertion"]["metric"]: c["pass"] for c in row["gradingResult"]["componentResults"]}
    print(f"{row['testCase']['description']:<24}{parts}")
