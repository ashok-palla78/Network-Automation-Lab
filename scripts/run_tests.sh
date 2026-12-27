#!/usr/bin/env bash
# Runs both failure tests, measures them, and writes the evidence to docs/.
# Start this with netwatch.py STOPPED (the script runs its own copy).
cd "$(dirname "$0")/.." || exit 1
mkdir -p docs
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
if curl -s -o /dev/null localhost:8000/metrics; then
  echo "netwatch.py is already running: stop it first (Ctrl+C in its terminal)"; exit 1
fi
LOG=docs/netwatch.log; RES=docs/results.md; : > "$LOG"
$PY netwatch.py --log-file "$LOG" 2>/dev/null &
NW=$!; trap 'kill $NW 2>/dev/null' EXIT
sleep 8
kill -0 $NW 2>/dev/null || { echo "netwatch.py did not start: run it by hand to see the error"; exit 1; }

secs() { echo "$1" | awk -F: '{printf "%.3f", $1*3600+$2*60+$3}'; }
{ echo "| Test | Detection | Packets lost (x 0.2 s) | Recovery after detection |"
  echo "|---|---|---|---|"; } > "$RES"

# r1 has two equal-cost paths, so test the link that is really carrying the h1->h2 traffic.
active_link() { docker exec clab-netlab-r1 ip route get 10.4.4.10 from 10.1.1.10 iif eth3 | grep -o 'dev eth[0-9]' | cut -d' ' -f2; }

run_test() {  # router iface description
  local r=$1 i=$2 desc=$3 ping="docs/ping-$1-$2.log" from inj det lost rec
  from=$(($(wc -l < "$LOG") + 1))
  echo ">>> $desc: failing $r:$i (takes 60 s)"
  docker exec clab-netlab-h1 ping -i 0.2 -c 300 10.4.4.10 > "$ping" & local pp=$!
  sleep 5
  inj=$(date +%H:%M:%S.%3N)
  docker exec "clab-netlab-$r" ip link set "$i" down
  wait $pp
  tail -n +"$from" "$LOG" > "docs/netwatch-$r-$i.log"
  det=$(grep "DETECTED link down $r:$i " "docs/netwatch-$r-$i.log" | head -1 | cut -d' ' -f1)
  rec=$(grep "RECOVERED $r:$i " "docs/netwatch-$r-$i.log" | head -1 | grep -o 'after [0-9.]*s' | cut -d' ' -f2)
  lost=$(awk '/packets transmitted/ {print $1-$4}' "$ping")
  if [ -n "$det" ]; then
    det=$(awk -v a="$(secs "$det")" -v b="$(secs "$inj")" 'BEGIN{printf "%.1f s", a-b}')
  else det="not detected"; fi
  echo "| $desc | $det | $lost | ${rec:-not recovered} |" >> "$RES"
}

IF=$(active_link); [ -n "$IF" ] || { echo "r1 has no route to h2: run ./scripts/verify.sh"; exit 1; }
run_test r1 "$IF" "r1:$IF down (OSPF reroute)"
sleep 10
if [ "$(active_link)" = eth1 ]; then EXIT=r2; else EXIT=r3; fi   # r1:eth1 leads to r2, r1:eth2 to r3
run_test $EXIT eth3 "$EXIT:eth3 down (BGP failover)"
echo; cat "$RES"; echo; echo "Saved in docs/. Copy this table into README.md."
