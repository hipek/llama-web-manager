# llama.cpp Parameter Optimization

Reference notes from tuning `Qwen4-35B-A3B-UD-IQ3_XXS` on the RX 9060 XT Vulkan build.
Keep this file updated when the model or the llama.cpp build changes.

## Hardware / Build

| Item | Value |
|---|---|
| CPU | AMD Ryzen 7 7800X3D (8C/16T) |
| RAM | 30 GiB (no swap) |
| GPU | AMD Radeon RX 9060 XT, 16 GB (RADV GFX1200) |
| Backend | Vulkan (`~/llama/bin`, build 13747, `libggml-vulkan.so`) |
| llama-server | `~/llama/bin/llama-server` |

The build ships both a Vulkan and a CPU (zen4) backend. Vulkan is the one that
matters here — GPU detection shows `Vulkan0 = RADV GFX1200 (16 GB)` and
`Vulkan1 = RAPHAEL_MENDOCINO` (the iGPU). Only `Vulkan0` should be used.

## Model

| Property | Value |
|---|---|
| File | `Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf` (+`-00002`) |
| Size | 26.75 GiB |
| Params | 56.38 B total, ~3 B active |
| Quant | IQ3_XXS, 3.0625 bpw |
| Layers | 41 |
| Experts | 256 total, 8 active |
| KV heads | 2 (GQA), head dim 256 |

## The Core Problem: 26.75 GiB model on a 16 GB card

The model does not fit in VRAM. Everything else follows from that.

KV cache per token:

```
41 layers × 2 kv heads × 256 dim × 2 (K+V) × 2 bytes (f16)
= 82 KB / token
```

| Context | f16 KV | q8_0 KV |
|---|---|---|
| 131072 | ~10.7 GB | ~5.4 GB |
| 65536 | ~5.4 GB | ~2.7 GB |

At 131k with f16 KV, the cache alone consumes most of the remaining VRAM, so
almost all expert weights must live in system RAM. Generation speed is then
bound by PCIe/RAM bandwidth fetching experts every token.

## Results Summary

Generation (tg) and prompt processing (pp), end-to-end via `llama-server`,
3 runs each after a warmup request.

| Config | Context | tg t/s | pp t/s |
|---|---|---|---|
| **Original `config.yaml`** | 131k, f16 KV, `n_cpu_moe 1`, ub 512 | **34.5** | **287** |
| Optimized @ 131k | 131k, q8_0 KV, `n_cpu_moe 5` | 36.4 | — |
| Optimized @ 64k, ncmoe 3 | 64k, q8_0 KV, ub 512 | 43.3 | — |
| Optimized @ 64k, ncmoe 7 | 64k, q8_0 KV, ub 512 | 43.6 | — |
| **Final config** | 64k, q8_0 KV, `n_cpu_moe 3`, ub 256 | **59.8** | **585** |
| **`--moe-cache-fit`** (build 13759) | 64k, q8_0 KV, auto | **40.2** | **67.4** |
| `n_cpu_moe 3` re-measured (build 13759) | 64k, q8_0 KV, ub 256 | 38.8 | 64.4 |

Net: **+73% generation, +104% prompt processing.**

> The absolute numbers above are not directly comparable across builds. The
> 59.8/585 figures came from build 13747 with a short prompt. Re-measured on
> build 13759 with a 2.5k-token prompt, the same `n_cpu_moe 3` config lands at
> 38.8 tg / 64.4 pp. Compare rows *within* this table, not to older results.

## `--moe-cache-fit` (build 13759+)

This build ships a new MoE expert-cache family:

- `--moe-cache-mib N` — GPU VRAM budget for experts kept in CPU RAM
- `--moe-cache-host-mib N` — host RAM tier between the cache and model files
- `--moe-cache-cpu-share F` — fraction of cache misses computed on CPU instead of uploaded
- `--moe-cache-fit` — derive all of the above (plus `--load-mode`, `--threads`,
  `--ubatch-size`, `--batch-size` and the CPU-expert split) from free memory

### What auto-fit chose here

```
experts in the CPU     : all, as -cmoe (model needs 16672 MiB, devices have 14984 MiB free)
--moe-cache-mib        : 10533
--moe-cache-host-mib   : 0
--moe-cache-cpu-share  : 0.00
--load-mode            : auto
--threads              : 8, batch 8
--ubatch-size          : 256
```

So `--moe-cache-fit` is **not** a variant of `n_cpu_moe`. It keeps *all* expert
weights in system RAM (`-cmoe`) and spends the leftover VRAM on a **10.5 GiB
expert cache** that holds the hottest experts. Different strategy, and it wins.

### Measured: fit vs. hand-tuned `n_cpu_moe 3`

Both at 64k context, q8_0 KV, `--jinja`, `--flash-attn on`, `-t 8`, 2.5k-token
prompt, 300 generated tokens, 3 runs after a warmup request. Run twice in
**opposite order** to rule out thermal/ordering drift.

| Run | Config | tg t/s | pp t/s |
|---|---|---|---|
| 1 | `--n-cpu-moe 3 --ubatch-size 256` | 38.8 | 64.4 |
| 1 | `--moe-cache-fit` | **40.2** | **67.4** |
| 2 (reversed) | `--moe-cache-fit` | **39.9** | **67.1** |
| 2 (reversed) | `--n-cpu-moe 3 --ubatch-size 256` | 35.8 | 60.4 |

`--moe-cache-fit` is consistently ahead — roughly **+4% to +11% generation**
and a similar gain on prompt processing — and it also **loads in 6 s vs. up to
34 s** for the tuned config.

### Why it helps

The hand-tuned `n_cpu_moe` split puts a fixed subset of layers' experts on the
GPU. Those experts are resident but *static* — if a request routes to experts in
a CPU layer, every token pays the PCIe trip. The expert cache instead keeps
*whatever is hot* on the GPU regardless of layer, adapting per workload. For a
chat/coding workload with skewed expert routing, that beats a blind layer split.

### Caveats

- It is **build-gated**. Build 13747 (which produced the optimized table above)
  has no `--moe-cache-fit` at all. Check `llama-server --version` before assuming.
- Auto-fit *picks its own* `--threads`, `--ubatch-size`, `--batch-size` and
  `--load-mode`. Any value you also pass explicitly is kept (the log reports
  `kept as given`), so the two mechanisms can conflict — pass `--ubatch-size 256`
  explicitly if you want to pin it.
- `--moe-cache-cpu-share` stays at `0.00` because this machine can't measure it;
  on a host where the experts do **not** fit in RAM, also tune
  `--moe-cache-host-mib`.

### Recommendation

Prefer `--moe-cache-fit` over hand-tuning `n_cpu_moe` on build 13759+. Keep the
`n_cpu_moe` approach as a fallback for older builds, and still re-sweep
`--ubatch-size` — the two knobs interact.

## What Actually Mattered

### 1. `n_cpu_moe` — the dominant knob

This controls how many layers keep their MoE expert weights in system RAM.
The non-obvious result: **keeping slightly *more* experts on CPU is faster**
than trying to squeeze everything onto the GPU. Shoving weights into a
near-full VRAM allocation causes worse behaviour than a clean CPU/GPU split.

At 64k + q8_0 KV + ub 256:

| `n_cpu_moe` | tg t/s |
|---|---|
| 3 | **59.8** |
| 5 | 46.0 |
| 7 | 43.9 |
| 9 | 42.1 |
| 11 | 40.4 |
| 13 | 38.7 |

At default ubatch (512), 64k context, the curve was much flatter and noisy
(43.3 / 43.6 / 42.1 / 40.4 / 38.7 for ncmoe 3/7/9/11/13) — the ubatch change is
what unlocks the low-ncmoe win. **Re-tune `n_cpu_moe` whenever context or
ubatch changes; the optimum moves.**

### 2. `ubatch-size` 512 → 256

Counterintuitive gain of ~4.6 t/s at generation time. Smaller physical batches
reduce peak VRAM pressure per graph, leaving room for CUDA/Vulkan buffers.

| ubatch | tg t/s |
|---|---|
| 128 | 41.3 |
| 256 | **45.8** |
| 384 | 41.4 |
| 512 | 41.2 |

Note: very small ubatch (128) is clearly worse. 256 is the sweet spot.

### 3. KV cache quantization (f16 → q8_0)

Halves KV VRAM and enables the above. Quality impact at q8_0 is negligible;
q4_0 showed no additional speed benefit, so don't go below q8_0.

| KV type | tg t/s (131k) |
|---|---|
| f16 | 43.1 (bench, low ctx) |
| q8_0 | 42.1 (bench, low ctx) |
| q4_0 | 39.6 (no gain — don't use) |

### 4. Context size 131k → 64k

Largest single VRAM saving. 64k is ample for chat/coding work. Bump it back
only when a specific task needs it, accepting ~40 t/s.

### 5. `--threads`

Leave at **8** (one per physical core on the 7800X3D). Do not use 16 —
hyperthreads contend and hurt badly.

| threads | tg t/s |
|---|---|
| 6 | 40.6 |
| 7 | 22.5 (pathological) |
| 8 | **41.2** |
| 12 | 34.7 |
| 16 | 30.6 |

### 6. Things that did NOT help

- `--threads-batch 16` — no change (41.18 vs 41.21)
- `--batch-size 4096 --ubatch-size 1024` — no change vs ub 256 alone
- Forcing `-dev Vulkan0` — no change (single meaningful GPU anyway)
- `--main-gpu 0` — slightly worse

## Final Configuration

> Current `config.yaml` uses the hand-tuned `n_cpu_moe: 3` documented below.
> `--moe-cache-fit` (build 13759+) benchmarked ~4–11% faster but was **not**
> adopted here — see the `--moe-cache-fit` section above for the trade-offs.
> To switch to it instead: remove the `n-cpu-moe` entry and add
> `moe-cache-fit: null` to `custom_params` (emits the flag with no value,
> which is exactly what it wants).


`config.yaml` (original preserved as `config.yaml.bak`; also see
`config.optimized.yaml`):

```yaml
llamacpp_params:
  context_size: 65536
  custom_params:
    cache-type-k: q8_0
    cache-type-v: q8_0
    flash-attn: 'on'
    n-cpu-moe: '3'
    n-gpu-layers: '99'
    parallel: '1'
    rope-scale: '4'
    rope-scaling: yarn
    ubatch-size: '256'
    yarn-orig-ctx: '32768'
```

Backend-compatible: `context_size` is a typed field (`ServerConfig`);
`n_cpu_moe` now flows through the free-form `custom_params` dict as
`n-cpu-moe`, like the other flags. Frontend sliders validate `context_size`
1024–262144, so these values pass without UI changes.

## How to Re-Tune for a New Model or Build

The optimum is model- and build-specific. Repeat this process.

### Step 1 — Establish a baseline

```bash
export PATH=/home/jacek/llama/bin:$PATH
M=/opt/data2/jacek/models/<model>.gguf
llama-bench -m $M -p 512 -n 256 -fa on -r 3 -o md -ngl 99 -t 8 -ncmoe 1
```

Note both `pp512` and `tg256`.

### Step 2 — Read the model's KV geometry

If the model is larger than VRAM, KV cost decides everything. Get layer count,
KV heads and head dim, then compute KV/token as shown above and pick a context
that leaves room for experts.

```bash
python3 - <<'EOF'
# parse GGUF metadata; print block_count, head_count_kv, key_length, value_length
EOF
```

### Step 3 — Sweep `n_cpu_moe`

The single highest-value sweep. Try 0,2,3,4,5,6,8 at your chosen context.
**Re-run it after changing ubatch or context** — it is not independent.

```bash
for n in 0 2 3 4 5 6 8; do
  llama-bench -m $M -p 512 -n 256 -fa on -r 3 -o md \
    -ngl 99 -t 8 -ncmoe $n -ctk q8_0 -ctv q8_0
done
```

### Step 4 — Sweep `ubatch-size`

Try 128, 256, 384, 512. 256 is a common win.

### Step 5 — Confirm via `llama-server`, not just `llama-bench`

`llama-bench` uses context 0 and can be misleading versus a real server with a
full 64k/131k allocation. Always validate the final candidate through the real
server with warmup runs:

```bash
pkill -f "llama-server.*11501"
llama-server --port 11501 --model $M --ctx-size 65536 --threads 8 \
  --jinja --n-cpu-moe 3 --flash-attn on --n-gpu-layers 99 --parallel 1 \
  --cache-type-k q8_0 --cache-type-v q8_0 --ubatch-size 256 &
```

Then issue one warmup request and time 3× 300-token generations.

### Step 6 — Apply and verify

```bash
uv run python -c "
from backend.config.loader import load_config
from backend.modules.server_manager import ServerManager
m = ServerManager(load_config('config.yaml'))
print(' '.join(m._build_cmd('<model path>')))
"
```

Confirm every intended flag appears in the emitted command line.

## Gotchas

- **`-ncmoe` is layer count, not a fraction.** Values are per layer (0–41 here).
- **Noisy first run.** The first generation after load is always slower
  (graph/shader warmup). Discard it. `llama-bench -r 3` helps but real-server
  validation needs an explicit warmup request.
- **`--threads` above physical core count hurts.** 8 on this 8-core CPU.
- **iGPU is visible to Vulkan.** `Vulkan1` (RAPHAEL_MENDOCINO) is the
  integrated GPU — ignore it; don't spread tensors across both.
- **`radv is not a conformant Vulkan implementation`** warning is normal.
- **Prompt processing improves too.** Don't assume KV quantization or ubatch
  changes trade pp for tg; in the final config both improved.
