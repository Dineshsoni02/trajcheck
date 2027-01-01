step "pytest marker, dry run" env LANGSMITH_TEST_TRACKING=false python -m pytest test_agent.py -q -rP
step "pytest marker with tracking on and no account" python -m pytest test_agent.py -q --tb=no -k "correct-approve"
step "evaluate() without upload, 5% faulty" env FAULT_RATE=0.05 SEED=1 python local_evaluate.py graph
step "evaluate() without upload, 40% faulty" env FAULT_RATE=0.4 SEED=1 python local_evaluate.py graph
step "evaluate() without upload, target is a plain function" python local_evaluate.py plain
step "Real actions the last conversation performed (nothing in the tool stopped them)" cat "$SHOP_LEDGER"
