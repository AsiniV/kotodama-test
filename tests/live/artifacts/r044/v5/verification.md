# R04.4b · attempt log

See [commands](reproduction.md), [development receipts](development.md)
and [frozen protocol](protocol.md). All codes below are process exits unless
explicitly identified as a test count. No previous results replaced.

- Clean existing branch `codex/r04-recovery`. Status, remote listing,
  fetch of both heads and rev-parse succeeded (0). HTTPS origin
  `https://github.com/AsiniV/kotodama-test.git`. Local and upstream START
  `bc125228b484817ccaf62a8bdbe12e73028f5979`, main
  `95a35dd467923493d4f0db741a26b5c4df541129`.
- Fedora 45, Ryzen AI Max+ 395, Radeon 8060S. R04.3 manifest check
  exited 0 with all ten matches including both shards. BF16 device
  and package check 0. Observer Python 3.12.16 with NumPy 1.26.4 and
  Pillow 10.4.0, browser Playwright 1.66.1. Worker Python 3.12.16,
  Torch 2.14.1+rocm7.2, Transformers 5.27.1, NumPy 2.5.5,
  Pillow 13.0.0, Safetensors 0.8.0. No installs.
- R04.4a rebuild 0, all 356 PNGs in private scratch. Old audits,
  layers, references and traces matched. N scores first, second, third,
  stress, contrasts and fresh returned 0, 0, 0, 0, 0, 1. Both output
  comparisons for each of the six returned 0. Stored R04.4a score
  returned 1 for the rejected addition. Recursive diff 0. The combined
  initial `make test-r043 test-r044` passed (0).
- Actual model attempts are listed separately in the development table.
  An initial command-construction syntax error produced no shell
  command, worker or exit. A scratch progress reader queried p5 before
  its header (Python 1, empty input). Later readings waited for output.
  Neither event discarded or restarted a measurement.
- Individual `make test-r041`, `make test-r042`, `make test-art-png`,
  `make test-art-comfyui`, `make test-vlm-qa`, `make test-r043`,
  `make test-r044` and `make help` each exited 0. Respectively
  28, 27, 19, 13, 12, 30 and 19 passed. No skips. Original diagnostic
  and media policy tests together passed 46 with 15 warnings (0).
- During CPU development the initial scorer lint and first test lint
  reported import, unused-name and literal style issues (1 each).
  Applied Ruff fixes (0). Three pre-registration CPU plan builds
  (p3, p5, p6) returned 0. New offline target on the respective
  versions returned 0 with 36, 37 and 40 passed. Three selected new
  socket, order and stress tests returned 0 with 37 deselected.
  Final `ruff check tests/live/r044` and `ruff format --check tests/live/r044`
  both returned 0 with the existing configuration warning.
- The aggregate offline target clears its test DSN. Separately ran
  [the R04.4a private socket procedure](../verification.md#isolated-postgres-check-from-the-verification-suite)
  with isolated TMPDIR and WORKSPACE_ROOT on the existing pgserver
  install. Init and startup 0, one passed in 0.98 s, exit 0.
  Clean shutdown 0. No TCP listener.
