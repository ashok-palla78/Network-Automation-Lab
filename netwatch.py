#!/usr/bin/env python3
"""netwatch - monitoring exporter + auto-remediation for the containerlab FRR lab.

Every POLL_SECONDS it:
  * reads OSPF neighbours, BGP sessions and interface state from each router,
  * probes end-to-end reachability h1 -> h2,
  * exposes everything as Prometheus metrics on :8000,
  * logs a root-cause line when a link fails,
  * after HOLD_DOWN_SECONDS brings the interface that caused it back up (remediation),
  * and, if BGP sessions stay down on a healthy router, resets only those sessions.

Run:  python3 netwatch.py            (remediation on)
      python3 netwatch.py --no-remediate   (detect and alert only)
"""
import argparse
import json
import logging
import re
import subprocess
import time

from prometheus_client import Counter, Gauge, start_http_server

LAB = "netlab"
POLL_SECONDS = 2
HOLD_DOWN_SECONDS = 15      # wait this long before remediating (lets routing reroute first)
BGP_CLEAR_AFTER = 20        # seconds of healthy interfaces + missing BGP before a reset
BGP_CLEAR_COOLDOWN = 60

EXPECTED = {
    "r1": {"ospf": 2, "bgp": 0, "ifaces": ["eth1", "eth2", "eth3"]},
    "r2": {"ospf": 2, "bgp": 1, "ifaces": ["eth1", "eth2", "eth3"]},
    "r3": {"ospf": 2, "bgp": 1, "ifaces": ["eth1", "eth2", "eth3"]},
    "r4": {"ospf": 0, "bgp": 2, "ifaces": ["eth1", "eth2", "eth3"]},
}

# Which interface sits at the other end of each router-to-router link.
LINKS = [
    (("r1", "eth1"), ("r2", "eth1")),
    (("r1", "eth2"), ("r3", "eth1")),
    (("r2", "eth2"), ("r3", "eth2")),
    (("r2", "eth3"), ("r4", "eth1")),
    (("r3", "eth3"), ("r4", "eth2")),
]
PEER = {a: b for a, b in LINKS} | {b: a for a, b in LINKS}

g_ospf = Gauge("lab_ospf_full_neighbors", "OSPF neighbours in Full state", ["router"])
g_ospf_exp = Gauge("lab_ospf_expected_neighbors", "Expected OSPF neighbours", ["router"])
g_bgp = Gauge("lab_bgp_established_peers", "BGP sessions in Established state", ["router"])
g_bgp_exp = Gauge("lab_bgp_expected_peers", "Expected BGP sessions", ["router"])
g_if = Gauge("lab_interface_up", "1 if the interface operstate is up", ["router", "iface"])
g_e2e = Gauge("lab_e2e_reachable", "1 if h1 can reach h2")
g_rtt = Gauge("lab_e2e_rtt_ms", "Round-trip time h1 -> h2 in ms")
g_recovery = Gauge("lab_last_recovery_seconds", "Seconds from link-down detection to restoration")
c_rem = Counter("lab_remediation_total", "Remediation actions taken", ["router", "iface", "action"])

log = logging.getLogger("netwatch")


def run(node, *cmd, timeout=6):
    """Run a command inside a lab container. Returns (returncode, stdout)."""
    full = ["docker", "exec", f"clab-{LAB}-{node}", *cmd]
    try:
        p = subprocess.run(full, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired:
        return 124, ""


def vtysh_json(router, command):
    rc, out = run(router, "vtysh", "-c", command)
    if rc != 0 or not out.strip():
        return {}
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {}


def count_ospf_full(data):
    n = 0
    for entries in data.get("neighbors", {}).values():
        for entry in entries if isinstance(entries, list) else [entries]:
            if "Full" in json.dumps(entry):
                n += 1
    return n


def bgp_peers(data):
    """Return {peer_ip: True if Established}."""
    peers = {}
    for family in data.values():
        if isinstance(family, dict):
            for ip, peer in family.get("peers", {}).items():
                peers[ip] = peer.get("state") == "Established"
    return peers


def iface_states(router, ifaces):
    """Return {iface: "up" | "admin_down" | "no_carrier"} using a single docker exec.

    admin_down = someone shut this interface (the cause of a failure);
    no_carrier = the interface is enabled but the far end is gone (a symptom).
    """
    script = ("for i in %s; do echo $i $(cat /sys/class/net/$i/operstate /sys/class/net/$i/flags 2>/dev/null); done"
              % " ".join(ifaces))
    _, out = run(router, "sh", "-c", script)
    states = {i: "no_carrier" for i in ifaces}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] in states:
            if parts[1] == "up":
                states[parts[0]] = "up"
            elif not int(parts[2], 16) & 0x1:      # IFF_UP flag cleared
                states[parts[0]] = "admin_down"
    return states


def explain(router, iface, all_states):
    """Say why an interface is down, using the state of both ends of the link."""
    if all_states[router][iface] == "admin_down":
        return f"{router}:{iface} is shut down (origin of the failure)"
    peer = PEER.get((router, iface))
    if peer and all_states[peer[0]][peer[1]] == "admin_down":
        return f"{router}:{iface} lost carrier because {peer[0]}:{peer[1]} is shut down"
    return f"{router}:{iface} lost carrier (far end or cable)"


def e2e_probe():
    rc, out = run("h1", "ping", "-c", "1", "-W", "1", "10.4.4.10", timeout=4)
    m = re.search(r"time=([\d.]+)", out)
    return rc == 0, (float(m.group(1)) if m else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-remediate", action="store_true")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--log-file", help="also append the log to this file")
    args = ap.parse_args()
    handlers = [logging.StreamHandler()]
    if args.log_file:
        handlers.append(logging.FileHandler(args.log_file))
    logging.basicConfig(level=logging.INFO, handlers=handlers, format="%(asctime)s.%(msecs)03d %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")
    start_http_server(args.port)
    log.info("netwatch up: metrics on :%d, remediation %s", args.port, "OFF" if args.no_remediate else "ON")

    for r, e in EXPECTED.items():
        g_ospf_exp.labels(r).set(e["ospf"])
        g_bgp_exp.labels(r).set(e["bgp"])

    down_since = {}        # (router, iface) -> time first seen down
    remediated_at = {}     # (router, iface) -> time of last remediation
    last_impact = {}       # router -> last impact string logged
    bgp_missing_since = {}  # router -> time BGP was first seen missing while all links were up
    last_clear = {}        # router -> time of last BGP reset

    while True:
        t0 = time.time()
        ok, rtt = e2e_probe()
        g_e2e.set(1 if ok else 0)
        if rtt is not None:
            g_rtt.set(rtt)

        # Read the protocols first and the interfaces second: a link that fails in between
        # then shows as "interface down", never as "BGP lost on a healthy link".
        protocols = {r: (count_ospf_full(vtysh_json(r, "show ip ospf neighbor json")),
                         bgp_peers(vtysh_json(r, "show bgp summary json"))) for r in EXPECTED}
        all_states = {r: iface_states(r, e["ifaces"]) for r, e in EXPECTED.items()}

        for r, exp in EXPECTED.items():
            ospf, peers = protocols[r]
            bgp = sum(peers.values())
            g_ospf.labels(r).set(ospf)
            g_bgp.labels(r).set(bgp)
            states = all_states[r]
            down_now = [i for i, st in states.items() if st != "up"]

            for iface, state in states.items():
                up = state == "up"
                g_if.labels(r, iface).set(1 if up else 0)
                key = (r, iface)
                if not up:
                    if key not in down_since:
                        down_since[key] = time.time()
                        log.warning("DETECTED link down %s:%s [%s] (end-to-end h1->h2 reachable: %s)", r, iface, state, ok)
                    held = time.time() - down_since[key]
                    last = remediated_at.get(key, 0)
                    # only act on the end that caused the failure; the other end recovers by itself
                    if (not args.no_remediate and state == "admin_down" and held >= HOLD_DOWN_SECONDS
                            and time.time() - last > 30):
                        log.info("REMEDIATE %s:%s -> ip link set %s up (down for %.0fs, traffic reachable: %s)",
                                 r, iface, iface, held, ok)
                        run(r, "ip", "link", "set", iface, "up")
                        c_rem.labels(r, iface, "link_up").inc()
                        remediated_at[key] = time.time()
                elif key in down_since:
                    rec = time.time() - down_since.pop(key)
                    remediated_at.pop(key, None)
                    g_recovery.set(rec)
                    log.info("RECOVERED %s:%s after %.1fs (end-to-end reachable: %s)", r, iface, rec, ok)

            # simple root-cause correlation: protocol loss + local down interface
            impact = None
            if ospf < exp["ospf"] or bgp < exp["bgp"]:
                impact = "ospf %d/%d, bgp %d/%d" % (ospf, exp["ospf"], bgp, exp["bgp"])
            if impact != last_impact.get(r):
                if impact:
                    cause = "; ".join(explain(r, i, all_states) for i in down_now) if down_now else "no local interface down (peer-side or protocol issue)"
                    log.warning("ROOT CAUSE %s: adjacency loss [%s] <- %s", r, impact, cause)
                elif r in last_impact and last_impact[r]:
                    log.info("CONVERGED %s: all adjacencies restored", r)
                last_impact[r] = impact

            # escalation: BGP stays down although every local interface is up
            if down_now or bgp >= exp["bgp"]:
                bgp_missing_since.pop(r, None)
            else:
                bgp_missing_since.setdefault(r, time.time())
            if (not args.no_remediate and r in bgp_missing_since
                    and time.time() - bgp_missing_since[r] > BGP_CLEAR_AFTER
                    and time.time() - last_clear.get(r, 0) > BGP_CLEAR_COOLDOWN):
                # reset only the dead sessions: "clear bgp *" would also drop the healthy backup path
                for ip in [ip for ip, up in peers.items() if not up]:
                    log.info("REMEDIATE %s: BGP session to %s missing with healthy links -> clear bgp %s", r, ip, ip)
                    run(r, "vtysh", "-c", f"clear bgp {ip}")
                c_rem.labels(r, "-", "bgp_clear").inc()
                last_clear[r] = time.time()

        time.sleep(max(0.0, POLL_SECONDS - (time.time() - t0)))


if __name__ == "__main__":
    main()
