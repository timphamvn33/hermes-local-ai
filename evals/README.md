# Evals

A small task suite that runs against the **live** local Hermes agent, the same
path the app uses (Hermes gateway Runs API). Use it before and after any change
to the model quant, prompts, skills, tools or toolsets, and compare the results.

- `tasks.json`: 12 tasks (chat, reasoning, instructions, JSON, tools, files, memory).
- `run_evals.py`: the runner (Python standard library only).
- Results are saved as `data/evals/results/<timestamp>-<label>.json` (gitignored).

File tasks run in a fresh scratch folder (`data/evals/workspace/<task>`). The runner
answers approval prompts with "once", because those tasks only touch that folder.

## Run the tests

Prerequisite: the Hermes gateway is running (`npm run dev`, or
`& "$env:LOCALAPPDATA\hermes\bin\hermes.exe" gateway run`).

```powershell
npm run eval                                   # all 12 tasks, label "baseline"
npm run eval -- --label my-change              # tag the run so you can compare it later
npm run eval -- -k files                       # only tasks whose id/category contains "files"
npm run eval -- --timeout 600                  # per-turn timeout in seconds (default 240)
py -3.13 evals/run_evals.py --label x          # same thing without npm
```

Compare every saved run:

```powershell
py -3.13 -c "import json,glob;[print(d['label'],d['passed'],'/',d['total'],d['seconds'],'s',d['avg_input_tokens'],'tok') for d in map(lambda p: json.load(open(p)), sorted(glob.glob('data/evals/results/*.json')))]"
```

## Compare model quants

Hermes serves every `.gguf` in `%LOCALAPPDATA%\hermes\models` and picks the one
named in `model.default`.

```powershell
$h = "$env:LOCALAPPDATA\hermes\bin\hermes.exe"
$m = "$env:LOCALAPPDATA\hermes\models"

# 1. Download under a temporary name. Hermes treats any *.gguf as ready, even half-downloaded.
$f = "Inkling-2-Mini-UD-Q4_K_XL.gguf"
curl.exe -L -C - -o "$m\$f.part" "https://huggingface.co/unsloth/Inkling-2-Mini-GGUF/resolve/main/$f"
Rename-Item "$m\$f.part" $f

# 2. Switch, RESTART the gateway (Ctrl+C, then run it again), check, evaluate
& $h config set model.default Inkling-2-Mini-UD-Q4_K_XL
& $h gateway run
& $h status                                    # must show the new model
npm run eval -- --label q4-k-xl

# 3. Switch back the same way
& $h config set model.default Inkling-2-Mini-UD-IQ3_XXS
```

> **Gotcha:** Hermes only registers a new model file when the gateway restarts.
> Without a restart, every task fails within about 0.2 s with
> `HTTP 400: model '…' not found`. That happened in our first Q4 run
> (`20261219-091225-q4-k-xl.json`, 0/12 in 2.9 s), which is not a real result.

---

## Research result: which quant to use (2026-12-19)

**Decision: keep `UD-IQ3_XXS` (3-bit) as the default.** It got the same score as
Q4 on this suite and was about **3.9× faster**.

**Hardware:** RTX 4060 Ti 16 GB, 32 GB RAM, i7-14700KF. Model: Inkling 2 Mini
(26.4B mixture-of-experts, ~3.4B active), Unsloth GGUF builds.

| | `UD-IQ3_XXS` (3-bit) | `UD-Q4_K_XL` (4-bit) |
|---|---|---|
| File size | 11.7 GB | 17.6 GB |
| Where it runs | Fits entirely in GPU memory | Spills over: ~13.6 GB on the GPU, ~15 GB in system RAM (observed) |
| Score | **12 / 12** | **12 / 12** |
| Total time (12 tasks) | **66.5 s** | 260.6 s |
| Avg input tokens / task | 13,613 | 14,567 |
| Result file | `20261219-004257-iq3-baseline.json` | `20261219-144329-q4-k-xl.json` |

Seconds per task:

| Task | IQ3_XXS | Q4_K_XL | Tools used (IQ3 → Q4) |
|---|---:|---:|---|
| plain-arith | 1.8 | 27.4* | none → none |
| time-reasoning | 3.4 | 8.2 | none → none |
| three-bullets | 4.9 | 21.1 | none → none |
| json-only | 3.7 | 10.1 | none → none |
| tool-compute | 5.4 | 33.6 | terminal → terminal |
| read-file | 6.6 | 19.8 | read_file → read_file |
| count-files | 7.2 | 28.2 | terminal → terminal ×2 |
| write-file | 8.9 | 27.9 | write_file → terminal |
| edit-file | 8.5 | 24.1 | read_file, terminal → read_file, patch |
| find-todo | 6.1 | 16.9 | search_files → search_files |
| csv-sum | 5.5 | 27.5 | terminal → terminal ×2 |
| multi-turn | 4.5 | 15.8 | none → none |

\* The first Q4 task probably includes loading the model into memory.

**Why Q4 is slower:** at 17.6 GB, Q4_K_XL doesn't fit in 16 GB of VRAM, so part
of the model sits in system RAM. System RAM is much slower than GPU memory, and
moving weights between the two for every token slows generation. IQ3_XXS stays
entirely on the GPU.

**Limits of this result:**
- The suite is **too easy**: both quants scored 12/12, so it shows speed, not
  quality. Q4 may be more accurate on hard multi-step tasks, and this suite
  can't show it. Add harder tasks before deciding on quality.
- One run each; timings vary between runs.
- The memory split is from observing Task Manager, not measured by the runner.

**Worth trying next:**
- `UD-Q3_K_XL` (13.6 GB) is a higher-quality 3-bit build that should still fit in VRAM.
- `UD-IQ4_XS` (15.7 GB) is the smallest 4-bit build and is borderline on 16 GB.
