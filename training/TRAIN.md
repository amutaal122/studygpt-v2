# Training studygpt-tutor

A QLoRA adapter on `Qwen/Qwen3-4B`, trained on a free Colab or Kaggle T4, then merged and
converted to GGUF (Q4) for Ollama.

## Base model

`Qwen/Qwen3-4B`: Apache-2.0 according to its
[model card](https://huggingface.co/Qwen/Qwen3-4B), so commercial use is allowed. Qwen's
[release notes](https://qwenlm.github.io/blog/qwen3/) list English, Urdu and Arabic among its
languages. How good its Urdu is after training is for the evaluation to show.

`--model_id` selects another base. The script relies on a chat template that TRL can mask for
assistant-only loss, and the Ollama `TEMPLATE` it writes is Qwen's, so a model from another family
needs both checked. Check its licence too.

## Data

`data/train.jsonl` and `data/val.jsonl` (built by `build_data.py`), one object per line:

```json
{"messages": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}], "source": "...", "license": "...", "lang": "..."}
```

`python train.py --check_data` validates both files and counts languages, sources and licences.
It needs only Python, so run it before uploading.

`data/` is ignored by git, so upload the files yourself.

## Run it

1. Make a Drive folder `studygpt-tutor` holding `train.py`, `requirements.txt` and `data/`
   (on Kaggle: a private dataset with the same name and contents).
2. Open `train_colab.ipynb` in Colab or Kaggle and choose a T4 GPU.
3. Run the cells in order. Do the trial run before the full one.

Or by hand:

```sh
pip install -r requirements.txt
python train.py --work_dir /path/that/survives/run
```

The defaults are one epoch and 16 examples per step (`--batch_size 2 --grad_accum 8`), so about
1,900 steps for 30,000 examples. The progress bar of the trial run shows the speed: multiply to see
how many free sessions the full run needs. Validation loss is measured every 200 steps on 200
random examples (`--eval_examples`).

Only the replies are trained on; system prompts and questions are context. Examples longer than
`--max_length` tokens (2048) are dropped and counted, not cut. If you run out of GPU memory, use
`--batch_size 1 --grad_accum 16`.

## Disconnects

A checkpoint is written to `<work_dir>/checkpoints` every 50 steps; the newest two are kept. Run
the same command again to resume. The script refuses to resume if the data or the main settings
changed: use a new `--work_dir` then.

- **Colab:** keep `--work_dir` on Drive. Deleted checkpoints go to Drive's bin and still use your
  quota, so empty it if space runs low.
- **Kaggle:** `/kaggle/working` is lost when a session ends unless Persistence is on.
  Alternatively pass `--hub_model_id you/repo` with an `HF_TOKEN`: the latest checkpoint is
  mirrored to a private Hugging Face repo and fetched from there on the next run. The data check
  against the earlier run does not happen in that case, so do not change the data in between.

## Output

| Path | What |
|---|---|
| `<work_dir>/adapter/studygpt-tutor` | LoRA adapter (keep this) |
| `<export_dir>/merged/studygpt-tutor` | base model with the adapter merged in |
| `<export_dir>/Modelfile` | Ollama model definition |

`--export_dir` defaults to `--work_dir`. Allow about 20 GB there for the merged model and both
GGUF files.

## Merge, convert, quantize

The last notebook cells do this. By hand, with `$OUT` as the export folder:

```sh
python train.py --work_dir $WORK --export_dir $OUT --merge

git clone --depth 1 --branch v1.2.0 https://github.com/ggml-org/llama.cpp
pip install sentencepiece protobuf
python llama.cpp/convert_hf_to_gguf.py $OUT/merged/studygpt-tutor --outtype f16 --outfile $OUT/studygpt-tutor-f16.gguf

cmake -S llama.cpp -B llama.cpp/build -DCMAKE_BUILD_TYPE=Release
cmake --build llama.cpp/build --target llama-quantize -j 4
llama.cpp/build/bin/llama-quantize $OUT/studygpt-tutor-f16.gguf $OUT/studygpt-tutor-Q4_K_M.gguf Q4_K_M
```

## Use it in Ollama

Put `studygpt-tutor-Q4_K_M.gguf` and `Modelfile` in one folder, then:

```sh
ollama create studygpt-tutor -f Modelfile
ollama run studygpt-tutor "Explain photosynthesis simply."
```

The `Modelfile` template matches how the model was trained (an empty think block before each
reply), so keep it. It does not handle tool calls.

A 4B model at Q4 is a file of roughly 2.5 GB, and `num_ctx 8192` adds to the memory it needs. On a
PC with 7 GB of RAM and no GPU expect slow replies; close other programs, or lower `num_ctx`
(long source passages are then cut off).
