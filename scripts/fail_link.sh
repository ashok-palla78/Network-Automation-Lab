#!/usr/bin/env bash
# usage: ./scripts/fail_link.sh r2 eth3   (takes the interface down and prints a timestamp)
[ $# -eq 2 ] || { echo "usage: $0 <router> <iface>"; exit 1; }
echo "FAILURE INJECTED $(date +%H:%M:%S.%N) $1:$2"
docker exec clab-netlab-"$1" ip link set "$2" down
