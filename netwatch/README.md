# netwatch

A small, transparent CLI tool for Kali Linux (or any Linux) that shows which
running processes have active network connections and where those
connections go. It flags connections to addresses outside your private
network so you can spot anything unexpected.

**What it does:**
- Lists processes with live network connections (PID, name, status, remote address)
- Flags connections to non-private ("external") IPs
- Reverse-resolves external IPs to hostnames where possible
- Optional continuous "watch" mode with a refresh interval
- Optional CSV logging to a file *you* choose, stored only on your machine

**What it does not do:**
- Nothing runs hidden — you start it, you see its output, you stop it with Ctrl+C
- Nothing is sent off your machine; log files stay local unless you move them
- It does not capture packet contents/payloads, only connection metadata (use Wireshark/tshark for that)

## Requirements

- Linux (tested on Kali Linux)
- Python 3.8+
- `sudo` access (needed to see connections belonging to processes you don't own)

## Install

```bash
git clone https://github.com/YOUR-USERNAME/netwatch.git
cd netwatch
pip3 install -r requirements.txt --break-system-packages
```

## Usage

One-time snapshot of current connections:

```bash
sudo python3 netwatch.py
```

Continuous monitoring, refreshing every 5 seconds:

```bash
sudo python3 netwatch.py --watch 5
```

Continuous monitoring with a local CSV log:

```bash
sudo python3 netwatch.py --watch 5 --log connections.csv
```

Stop anytime with `Ctrl+C`.

## Example output

```
[2026-12-11 10:42:03] 4 active connection(s)

PID     PROCESS             STATUS      REMOTE ADDR           FLAG
----------------------------------------------------------------------
2311    firefox             ESTABLISHED 142.250.195.100:443   EXTERNAL
1890    sshd                ESTABLISHED 192.168.1.14:51322

1 connection(s) to external addresses. Reverse-DNS lookups (may be slow):

  142.250.195.100  -> lhr25s35-in-f4.1e100.net
```

## Notes

- `sudo` is required because of normal OS permission boundaries on viewing
  other users'/processes' socket info — this is standard and expected.
- This tool shows *connection metadata only* (who's talking to what address),
  not packet contents. If you want to inspect actual traffic contents,
  pair this with Wireshark or `tshark`.
- It's a visibility tool, not a firewall. If you see a connection you don't
  trust, block it with `ufw` or `iptables`.

## License

MIT — see [LICENSE](LICENSE).
