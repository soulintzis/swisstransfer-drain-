# SwissTransfer Download Drainer

A command-line tool that exhausts the download quota of a SwissTransfer link by repeatedly initiating partial downloads.

## Requirements

- Python 3.10+
- No external dependencies (uses only the standard library)

## Usage

```bash
python swisstransfer_drain.py <URL> [OPTIONS]
```

### Arguments

| Argument | Description |
|---|---|
| `url` | SwissTransfer download URL (`https://www.swisstransfer.com/d/...`) |

### Options

| Option | Default | Description |
|---|---|---|
| `-n`, `--iterations` | `1` | Number of download iterations to perform |
| `--drain-all` | — | Keep downloading until the quota is fully exhausted |
| `-s`, `--chunk-size` | `1MB` | Max bytes to read per request before closing the connection. Accepts human-friendly sizes: `512KB`, `1MB`, `256B`, etc. |

`--iterations` and `--drain-all` are mutually exclusive.

## Examples

**Single iteration (default):**
```bash
python swisstransfer_drain.py https://www.swisstransfer.com/d/abc123
```

**Run 20 iterations:**
```bash
python swisstransfer_drain.py https://www.swisstransfer.com/d/abc123 -n 20
```

**Drain all remaining quota:**
```bash
python swisstransfer_drain.py https://www.swisstransfer.com/d/abc123 --drain-all
```

**Drain all with a smaller chunk size (512 KB):**
```bash
python swisstransfer_drain.py https://www.swisstransfer.com/d/abc123 --drain-all -s 512KB
```

## How it works

1. Extracts the link UUID from the provided SwissTransfer URL.
2. Queries the SwissTransfer API (`/api/links/{uuid}`) to retrieve transfer metadata: files, download host, and remaining quota.
3. For each iteration, initiates a download for every file in the transfer, reads up to `--chunk-size` bytes, then immediately closes the connection. Each request consumes one download credit on the server regardless of how much data was actually transferred.
4. Repeats until the specified iterations are complete or (in `--drain-all` mode) the quota reaches zero.

## Output

The tool prints transfer details at startup and logs each partial download:

```
Link UUID  : 54d1faac-b0be-49d0-8feb-8d20e32ae7ef
Chunk size : 1048576 bytes (1MB)

------------------------------------------------------------
  Transfer UUID : 54d1faac-b0be-49d0-8feb-8d20e32ae7ef
  Download host : dl-s3cy4u5n.swisstransfer.com
  Quota         : 81 / 250 remaining
  Expires       : 2026-04-13T22:18:29+02:00
  Files:
    * video_large.mp4  (6308.11 MB)  [downloads: 199]
    * video_small.mp4  (31.44 MB)  [downloads: 196]
------------------------------------------------------------

Drain-all mode: ~41 iterations needed (81 credits, 2 file(s))

  [1/41] video_large.mp4: read 1.00 MB, connection closed
  [1/41] video_small.mp4: read 1.00 MB, connection closed
  ...

Completed 41 iteration(s).
Credits remaining: 0 / 250
```

## Disclaimer

Only use this tool on transfers you own. Exhausting another user's download quota without authorization is abusive and may violate SwissTransfer's terms of service.
