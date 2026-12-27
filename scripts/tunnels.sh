#!/usr/bin/env bash
# GRE tunnel r2<->r3 and IP-in-IP tunnel r1<->r3, built over the OSPF loopbacks.
sudo modprobe -a ip_gre ipip || true
c() { docker exec clab-netlab-"$1" "${@:2}"; }
# remove old tunnels so the script can be run again
for t in "r2 gre1" "r3 gre1" "r1 ipip1" "r3 ipip1"; do
  read -r node dev <<< "$t"
  c "$node" ip link del "$dev" 2>/dev/null || true
done
# GRE r2 <-> r3
c r2 ip tunnel add gre1 mode gre local 2.2.2.2 remote 3.3.3.3 ttl 255
c r2 ip addr add 172.16.23.1/30 dev gre1
c r2 ip link set gre1 up
c r3 ip tunnel add gre1 mode gre local 3.3.3.3 remote 2.2.2.2 ttl 255
c r3 ip addr add 172.16.23.2/30 dev gre1
c r3 ip link set gre1 up
# IP-in-IP r1 <-> r3
c r1 ip tunnel add ipip1 mode ipip local 1.1.1.1 remote 3.3.3.3 ttl 255
c r1 ip addr add 172.16.13.1/30 dev ipip1
c r1 ip link set ipip1 up
c r3 ip tunnel add ipip1 mode ipip local 3.3.3.3 remote 1.1.1.1 ttl 255
c r3 ip addr add 172.16.13.2/30 dev ipip1
c r3 ip link set ipip1 up
echo "--- GRE test ---";   c r2 ping -c 3 172.16.23.2
echo "--- IPIP test ---";  c r1 ping -c 3 172.16.13.2
echo "Capture proof (run in another terminal while pinging):"
echo "  sudo ip netns exec clab-netlab-r2 tcpdump -ni any proto 47     # GRE"
echo "  sudo ip netns exec clab-netlab-r1 tcpdump -ni any proto 4      # IP-in-IP"
