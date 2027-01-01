# The suite is copied to work/ because agentrial saves its snapshot beside it.
cp shop_trials.py test_gate.yml work/ && cd work && export PYTHONPATH="$PWD:$PYTHONPATH"
step "Built-in LangGraph adapter on a graph that pauses" python shop_trials.py
step "Save a baseline: 50 trials, 5% faulty" env FAULT_RATE=0.05 SEED=1 agentrial snapshot update -n 50
step "Same agent again, other luck: 5% faulty" env FAULT_RATE=0.05 SEED=2 agentrial snapshot check -n 50
step "Small change: 10% faulty" env FAULT_RATE=0.10 SEED=3 agentrial snapshot check -n 50
step "Worse agent: 30% faulty" env FAULT_RATE=0.30 SEED=4 agentrial snapshot check -n 50
step "Worse agent: 40% faulty" env FAULT_RATE=0.40 SEED=1 agentrial snapshot check -n 50
cp ../test_plain.py . && printf '[pytest]\n' > pytest.ini
junit() { env FAULT_RATE="$1" SEED="$2" python -m pytest test_plain.py -q --tb=no --junitxml="$3" | tail -1; }
step "Plain pytest, 5% faulty" junit 0.05 1 old.xml
step "Plain pytest, 5% faulty, other luck" junit 0.05 2 same.xml
step "Plain pytest, 30% faulty" junit 0.30 4 worse.xml
step "Compare pytest files: same agent" agentrial compare same.xml -b old.xml
step "Compare pytest files: worse agent" agentrial compare worse.xml -b old.xml
step "Real actions the last conversation performed (nothing in the tool stopped them)" cat "$SHOP_LEDGER"
