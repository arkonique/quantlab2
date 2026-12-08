"""Runs inside the no-network container; use explicit JSON inputs only."""
import json
import math
import os
import statistics

with open(os.environ["QUANTLAB_INPUT"], encoding="utf-8") as stream:
    inputs = json.load(stream)
returns = inputs["returns"]
print(json.dumps({"observations":len(returns),"sample_mean":statistics.mean(returns),
                  "sample_volatility":statistics.stdev(returns),
                  "annualized_volatility":statistics.stdev(returns)*math.sqrt(inputs["periods_per_year"])}))
