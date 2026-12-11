#!/usr/bin/env python3
"""
netwatch.py - Transparent process/network connection monitor.

Shows which running processes have active network connections and where
they're connecting to. Everything is printed to your terminal (and
optionally logged to a local CSV file you choose) -- nothing is hidden
and nothing is ever sent anywhere else.

Usage:
    sudo python3 netwatch.py                     # one-time snapshot
    sudo python3 netwatch.py --watch 5            # refresh every 5 seconds
    sudo python3 netwatch.py --watch 5 --log out.csv
"""

import psutil
import socket
import argparse
import time
import csv
import os
from datetime import datetime

# Private/local ranges we don't flag as "external"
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


def snapshot():
    rows = []
    try:
        conns = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        print("Run with sudo to see all processes' connections.")
        return []

    for c in conns:
        if not c.raddr:  # skip listening sockets with no remote address
            continue
        pid = c.pid if c.pid else -1
        pname = get_proc_name(pid) if pid != -1 else "?"
        raddr_ip = c.raddr.ip
        raddr_port = c.raddr.port
        external = not is_private_ip(raddr_ip)
        rows.append({
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "pid": pid,
            "process": pname,
            "status": c.status,
            "remote_ip": raddr_ip,
            "remote_port": raddr_port,
            "external": external,
        })
    return rows


def print_snapshot(rows):
    print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
          f"{len(rows)} active connection(s)\n")
    print(f"{'PID':<8}{'PROCESS':<20}{'STATUS':<12}{'REMOTE ADDR':<22}{'FLAG':<8}")
    print("-" * 70)

    for r in sorted(rows, key=lambda x: x["external"], reverse=True):
        flag = "EXTERNAL" if r["external"] else ""
        remote = f"{r['remote_ip']}:{r['remote_port']}"
        print(f"{r['pid']:<8}{r['process']:<20}{r['status']:<12}{remote:<22}{flag:<8}")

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
    parser = argparse.ArgumentParser(description="Transparent network connection monitor")
    parser.add_argument("--watch", type=int, metavar="SECONDS",
                         help="Refresh continuously every N seconds (Ctrl+C to stop)")
    parser.add_argument("--log", type=str, metavar="FILE.csv",
                         help="Append each snapshot to a local CSV file you choose")
    args = parser.parse_args()

    if args.watch:
        try:
            while True:
                rows = snapshot()
                print_snapshot(rows)
                if args.log:
                    log_rows(rows, args.log)
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\nStopped.")
    else:
        rows = snapshot()
        print_snapshot(rows)
        if args.log:
            log_rows(rows, args.log)


if __name__ == "__main__":
    main()
