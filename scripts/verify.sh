#!/usr/bin/env bash
# Prints routing state of every router and tests end-to-end reachability.
for r in r1 r2 r3 r4; do
  echo "=== $r ==="
  docker exec clab-netlab-$r vtysh -c "show ip ospf neighbor" 2>/dev/null
  docker exec clab-netlab-$r vtysh -c "show bgp summary" 2>/dev/null
  docker exec clab-netlab-$r vtysh -c "show ip route" 2>/dev/null | head -30
done
echo "=== h1 -> h2 ==="
docker exec clab-netlab-h1 ping -c 3 10.4.4.10
