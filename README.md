# netwatch

A small, transparent CLI tool for Kali Linux (or any Linux) that shows which
running processes have active network connections and where those
connections go. It flags connections to addresses outside your private
network so you can spot anything unexpected.

**What it does:**
- Lists processes with live network connections (PID, name, status, remote address)
- Flags connections to non-private ("external") IPs
- Shows actual **bytes sent/received per connection** (via `ss`'s TCP_INFO data — `psutil` alone can't see this on Linux)
- Flags unusually high upload volume (`HIGH-UPLOAD`) from any single connection
- **Baseline mode**: record a known-good baseline of process → destination pairs during normal use, then flag anything **NEW** that doesn't match it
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

### Baseline mode (recommended for actually spotting something unusual)

Connection counts alone are noisy — a browser alone makes dozens. The useful
signal is: *does this process/destination pair match what you'd normally
expect?* Baseline mode handles that.

**Step 1 — record a baseline** during normal use (browse, open your usual
apps, let it run for a while, then stop it):

```bash
sudo python3 netwatch.py --save-baseline baseline.json --watch 5
```

**Step 2 — monitor against that baseline.** Only connections that don't
match anything you've seen before get flagged `NEW`:

```bash
sudo python3 netwatch.py --baseline baseline.json --watch 5
```

You can keep building the baseline over several sessions — rerun
`--save-baseline` any time and it merges new entries in rather than
overwriting.

### Combine everything

```bash
sudo python3 netwatch.py --baseline baseline.json --watch 5 --log connections.csv
```

Stop anytime with `Ctrl+C`.

## Example output

```
[2026-12-11 10:42:03] 4 active connection(s)

PID     PROCESS           STATUS      REMOTE ADDR           SENT      RECV      FLAG
----------------------------------------------------------------------------------
2311    firefox           ESTABLISHED 142.250.195.100:443   12KB      340KB     EXTERNAL
9981    weird-proc        ESTABLISHED 203.0.113.44:9001     18MB      2KB       EXTERNAL,NEW,HIGH-UPLOAD
1890    sshd              ESTABLISHED 192.168.1.14:51322    1KB       1KB

1 connection(s) not in your baseline (new process/destination pairs):
  weird-proc (pid 9981) -> 203.0.113.44:9001
```

That second row is the pattern actually worth investigating: an
unrecognized process, not in your baseline, sending a large amount of
data out, on a non-standard port. One flag alone (just `EXTERNAL`, like
the Firefox row) is normal. Several flags stacking on an unfamiliar
process is the real signal.

## Notes

- `sudo` is required because of normal OS permission boundaries on viewing
  other users'/processes' socket info — this is standard and expected.
- This tool shows *connection metadata and byte counts*, not packet
  contents. If you want to inspect actual payload data, pair this with
  Wireshark or `tshark`.
- Byte counts come from `ss -tip` (the `ss` tool must be installed — it's
  included by default on Kali/most Linux distros).
- It's a visibility tool, not a firewall. If you see a connection you don't
  trust, block it with `ufw` or `iptables`.
- Baseline mode is a starting point, not a guarantee — a process can send
  data to a destination you've seen before and still misbehave later (e.g.
  sending far more data than usual). Watch the `SENT`/`RECV` columns and
  the `HIGH-UPLOAD` flag even on "known" connections.

## License

MIT — see [LICENSE](LICENSE).
