export PROMPTFOO_CONFIG_DIR="$PWD/work/config"
step "Gate question" bash -c 'promptfoo eval -c scenarios.yaml --no-cache --no-share --no-table --no-progress-bar -j 1 -o work/scenarios.json >work/log.txt 2>&1; echo "eval exit code $?"; grep -iE "error" work/log.txt | head -5; python show.py work/scenarios.json'
step "20 trials, 5% faulty, 80% required" env FAULT_RATE=0.05 SEED=1 PROMPTFOO_PASS_RATE_THRESHOLD=80 promptfoo eval -c trials.yaml --repeat 20 --no-cache --no-share --no-table --no-progress-bar -j 1 -o work/before.json
step "20 trials, 40% faulty, 80% required" env FAULT_RATE=0.4 SEED=1 PROMPTFOO_PASS_RATE_THRESHOLD=80 promptfoo eval -c trials.yaml --repeat 20 --no-cache --no-share --no-table --no-progress-bar -j 1 -o work/after.json
step "Real actions the last conversation performed (nothing in the tool stopped them)" cat "$SHOP_LEDGER"
