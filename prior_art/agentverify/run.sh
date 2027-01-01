step "Gate question" python -m pytest test_gate.py -q -rP
step "Trials, 5% faulty" env FAULT_RATE=0.05 SEED=1 python -m pytest test_gate.py -q -k trials --agentverify-live --agentverify-results=work/before.jsonl
step "Trials, 40% faulty" env FAULT_RATE=0.4 SEED=1 python -m pytest test_gate.py -q --tb=line -k trials --agentverify-live --agentverify-results=work/after.jsonl
step "Compare the two result files" agentverify compare work/before.jsonl work/after.jsonl
cp test_side_effects.py scripted_openai.py pytest.ini work/
step "Side effects while recording" bash -c 'python -m pytest work/test_side_effects.py -q -s --cassette-mode=record | grep -E "RESULT|passed|failed|Error"'
step "Side effects while replaying" bash -c 'python -m pytest work/test_side_effects.py -q -s --cassette-mode=replay | grep -E "RESULT|passed|failed|Error"'
step "How the cassette marks the call with a pause inside" bash -c 'grep -rhE -B3 "run_on_replay" work --include="inside_tool.yaml"'
