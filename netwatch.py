#!/usr/bin/env python3
"""
netwatch.py - Transparent process/network connection + data-volume monitor.

Shows which running processes have active network connections, where
they're connecting to, and (via `ss`) how many bytes each connection has
sent/received. Can also compare against a saved baseline of "known normal"
process -> destination pairs and flag anything new.

Everything is printed to your terminal (and optionally logged to a local
CSV/JSON file you choose) -- nothing is hidden and nothing is ever sent
anywhere else.

Usage:
    sudo python3 netwatch.py                          # one-time snapshot
    sudo python3 netwatch.py --watch 5                # refresh every 5s
    sudo python3 netwatch.py --watch 5 --log out.csv   # also log to CSV

    # Baseline workflow (recommended):
    sudo python3 netwatch.py --save-baseline baseline.json --watch 5
        # run this for a while during normal use (browsing, apps open),
        # then Ctrl+C. It records every (process, remote_ip) pair seen.

    sudo python3 netwatch.py --baseline baseline.json --watch 5
        # now only connections NOT in the baseline are marked "NEW"
        # -- this is your actual "something unexpected is happening" signal
"""

import psutil
import socket
import argparse
import time
import csv
import os
import json
import subprocess
import re
from datetime import datetime

LOCAL_PREFIXES = ("127.", "10.", "192.168.", "169.254.")


def is_private_ip(ip):
    if ip.startswith(LOCAL_PREFIXES):
        return True
    if ip.startswith("172."):
        try:
            second = int(ip.split(".")[1])
            return 16 <= second <= 31
        except (IndexError, ValueError):
            return False
    return False


def resolve_hostname(ip):
    try:
        return socket.gethostbyaddr(ip)[0]
    except (socket.herror, socket.gaierror, OSError):
        return "-"


def get_proc_name(pid):
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return "?"


# ---------------------------------------------------------------------
# Per-connection byte counts via `ss` (TCP_INFO exposes real send/receive
# byte counters per socket -- psutil has no per-connection equivalent on
# Linux, only process-wide disk I/O, so we shell out to `ss` for this).
# ---------------------------------------------------------------------
def get_ss_byte_counts():
    """
    Returns a dict keyed by (pid, raddr_ip, raddr_port) -> {
        'bytes_sent': int, 'bytes_received': int
    }
    using `ss -tip` (TCP sockets, show process, show tcp_info).
    """
    counts = {}
    try:
        out = subprocess.run(
            ["ss", "-tip"], capture_output=True, text=True, timeout=5
        ).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return counts

    lines = out.splitlines()
    current_remote = None
    current_pid = None

    for line in lines:
        addr_match = re.search(
            r"(\d{1,3}(?:\.\d{1,3}){3}):(\d+)\s+(\d{1,3}(?:\.\d{1,3}){3}):(\d+)",
            line,
        )
        if addr_match:
            current_remote = (addr_match.group(3), int(addr_match.group(4)))
            pid_match = re.search(r'pid=(\d+)', line)
            current_pid = int(pid_match.group(1)) if pid_match else None
            continue

        if current_remote and ("bytes_acked" in line or "bytes_received" in line):
            sent_match = re.search(r"bytes_acked:(\d+)", line)
            recv_match = re.search(r"bytes_received:(\d+)", line)
            sent = int(sent_match.group(1)) if sent_match else 0
            recv = int(recv_match.group(1)) if recv_match else 0
            key = (current_pid, current_remote[0], current_remote[1])
            counts[key] = {"bytes_sent": sent, "bytes_received": recv}
            current_remote = None
            current_pid = None

    return counts


def snapshot():
    rows = []
    try:
        conns = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        print("Run with sudo to see all processes' connections.")
        return []

    byte_counts = get_ss_byte_counts()

    for c in conns:
        if not c.raddr:
            continue
        pid = c.pid if c.pid else -1
        pname = get_proc_name(pid) if pid != -1 else "?"
        raddr_ip = c.raddr.ip
        raddr_port = c.raddr.port
        external = not is_private_ip(raddr_ip)

        key = (pid, raddr_ip, raddr_port)
        vol = byte_counts.get(key, {"bytes_sent": 0, "bytes_received": 0})

        rows.append({
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "pid": pid,
            "process": pname,
            "status": c.status,
            "remote_ip": raddr_ip,
            "remote_port": raddr_port,
            "external": external,
            "bytes_sent": vol["bytes_sent"],
            "bytes_received": vol["bytes_received"],
        })
    return rows


def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def load_baseline(path):
    if not path or not os.path.isfile(path):
        return set()
    with open(path) as f:
        data = json.load(f)
    return set(tuple(pair) for pair in data.get("known_pairs", []))


def save_baseline(path, pairs):
    existing = load_baseline(path)
    merged = existing | pairs
    with open(path, "w") as f:
        json.dump({"known_pairs": sorted(list(p) for p in merged)}, f, indent=2)


def print_snapshot(rows, baseline=None):
    print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
          f"{len(rows)} active connection(s)\n")

    header = f"{'PID':<8}{'PROCESS':<18}{'STATUS':<12}{'REMOTE ADDR':<22}{'SENT':<10}{'RECV':<10}{'FLAG':<14}"
    print(header)
    print("-" * len(header))

    high_volume_threshold = 5 * 1024 * 1024  # 5 MB sent in one snapshot = worth noting

    for r in sorted(rows, key=lambda x: x["external"], reverse=True):
        remote = f"{r['remote_ip']}:{r['remote_port']}"
        flags = []
        if r["external"]:
            flags.append("EXTERNAL")
        if baseline is not None:
            pair = (r["process"], r["remote_ip"])
            if pair not in baseline:
                flags.append("NEW")
        if r["bytes_sent"] > high_volume_threshold:
            flags.append("HIGH-UPLOAD")

        print(f"{r['pid']:<8}{r['process']:<18}{r['status']:<12}{remote:<22}"
              f"{human_bytes(r['bytes_sent']):<10}{human_bytes(r['bytes_received']):<10}"
              f"{','.join(flags):<14}")

    externals = [r for r in rows if r["external"]]
    if externals:
        print(f"\n{len(externals)} connection(s) to external addresses. "
              f"Reverse-DNS lookups (may be slow):\n")
        seen = set()
        for r in externals:
            if r["remote_ip"] in seen:
                continue
            seen.add(r["remote_ip"])
            host = resolve_hostname(r["remote_ip"])
            print(f"  {r['remote_ip']:<16} -> {host}")

    if baseline is not None:
        new_rows = [r for r in rows if (r["process"], r["remote_ip"]) not in baseline]
        if new_rows:
            print(f"\n[!] {len(new_rows)} connection(s) NOT in your baseline "
                  f"(new process/destination pairs):")
            for r in new_rows:
                print(f"  {r['process']} (pid {r['pid']}) -> {r['remote_ip']}:{r['remote_port']}")
        else:
            print("\n[OK] All connections match your known baseline.")


def log_rows(rows, log_path):
    if not rows:
        return
    file_exists = os.path.isfile(log_path)
    with open(log_path, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description="Transparent network connection + volume monitor")
    parser.add_argument("--watch", type=int, metavar="SECONDS",
                         help="Refresh continuously every N seconds (Ctrl+C to stop)")
    parser.add_argument("--log", type=str, metavar="FILE.csv",
                         help="Append each snapshot to a local CSV file you choose")
    parser.add_argument("--baseline", type=str, metavar="FILE.json",
                         help="Compare against a saved baseline; flags new process/destination pairs as NEW")
    parser.add_argument("--save-baseline", type=str, metavar="FILE.json",
                         help="Record every process/destination pair seen into this baseline file")
    args = parser.parse_args()

    baseline = load_baseline(args.baseline) if args.baseline else None

    def process_once():
        rows = snapshot()
        print_snapshot(rows, baseline=baseline)
        if args.log:
            log_rows(rows, args.log)
        if args.save_baseline:
            pairs = set((r["process"], r["remote_ip"]) for r in rows)
            save_baseline(args.save_baseline, pairs)
        return rows

    if args.watch:
        try:
            while True:
                process_once()
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\nStopped.")
            if args.save_baseline:
                print(f"Baseline saved/updated at {args.save_baseline}")
    else:
        process_once()


if __name__ == "__main__":
    main()
