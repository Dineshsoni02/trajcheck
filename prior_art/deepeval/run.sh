step "Gate question" bash -c 'python -m pytest test_agent.py -m "not trial" -q -s | grep -E "RESULT|passed|failed"'
step "20 trials, 5% faulty" env FAULT_RATE=0.05 SEED=1 bash -c 'set -o pipefail; deepeval test run test_agent.py -m trial --repeat 20 | tail -25'
step "20 trials, 40% faulty" env FAULT_RATE=0.4 SEED=1 bash -c 'set -o pipefail; deepeval test run test_agent.py -m trial --repeat 20 | tail -25'
step "What the run command offers for repeats and baselines" bash -c 'deepeval test run --help | grep -iE -A1 "repeat|official|baseline|threshold"'
step "Real actions the last conversation performed (nothing in the tool stopped them)" cat "$SHOP_LEDGER"
