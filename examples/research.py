"""Run with `python -m examples.research` from the project root."""
from quantlab.sdk import LocalClient

lab = LocalClient()
receipt = lab.run("pricing", {"spot": 100, "strike": 105, "rate": .04, "dividend": .01,
                              "volatility": .25, "maturity": .5, "option": "put"},
                  hypothesis="Hypothetical contract valuation under flat BSM assumptions")
print("Price:", receipt["result"]["price"])
print("Saved run:", receipt["id"])
print("Reproduced:", lab.reproduce(receipt["id"])["matches"])
