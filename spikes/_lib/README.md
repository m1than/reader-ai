# spikes/_lib: shared host-side driver for the paid spikes

`driver.py` holds the budget check, the next-run decision, the config tree, prep and close for the pre-registered
paid spikes. Shipped code never imports it (`spikes/` is outside H1). It reads no Keychain item, no `.env` file and
no environment variable, and it prints no mission text and no mission sha256.

Commands (all run from the repository root):

- `python3 -E spikes/_lib/dryrun_driver.py`: the $0 dry run (temp files and temp git repos; no network, no Docker).
- `python3 -E spikes/_lib/driver.py --help`: the CLI (`next`, `tree`, `prep`, `close`, `covered`, `clean`, ...).
- A paid spike's own `run.sh` calls the CLI. Only that spike's `run.sh` runs paid steps.
