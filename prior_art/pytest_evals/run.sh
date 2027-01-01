step "5% faulty" env FAULT_RATE=0.05 SEED=1 python -m pytest test_agent.py --run-eval --run-eval-analysis --out-path work/out -q -rP -p no:cacheprovider
step "40% faulty" env FAULT_RATE=0.4 SEED=1 python -m pytest test_agent.py --run-eval --run-eval-analysis --out-path work/out -q --tb=line -p no:cacheprovider
step "Real actions the last conversation performed (nothing in the tool stopped them)" cat "$SHOP_LEDGER"
