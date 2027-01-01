export INSPECT_DISPLAY=plain INSPECT_LOG_DIR="$PWD/work/logs"
step "20 epochs, 5% faulty" env FAULT_RATE=0.05 SEED=1 inspect eval gate_task.py@trials --model mockllm/model
step "20 epochs, 40% faulty" env FAULT_RATE=0.4 SEED=1 inspect eval gate_task.py@trials --model mockllm/model
rm -f "$SHOP_LEDGER"
step "Bridged agent, no policy" bash -c 'inspect eval gate_task.py@blocked | grep -E "RESULT|accuracy|rror"'
rm -f "$SHOP_LEDGER"
step "Bridged agent, policy rejects risky tools" env POLICY=reject bash -c 'inspect eval gate_task.py@blocked | grep -E "RESULT|accuracy|rror"'
