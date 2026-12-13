# M7.3 Step 45 — Independent embedding-similarity shadow benchmark

**Status:** additive exploratory prototype. NOT a semantic classifier, not an active mutation gate, not evidence of improved learning-object quality.

Base **Git checkpoint** `15f8f1d`, branch `milestone7.3-semantic-shadow`.

## Why this step?

The Step-38 lexical audit found that almost all newly added keywords were *not literal strings* in the corresponding description. Step 41 showed most descriptions are inherited proxies. Step 43 linked a small subset (306 of 7,161 events) to the original G0 source. An embedding model can produce a *numeric similarity measurement* without requiring exact phrase identity, but similarity is not entailment or keyword relevance. The original source is not verified current evolved content; no mutation decision is permitted.

## What the overlay adds

1. `src/genolom_evolution/evolution/semantic_similarity_shadow.py` — stateless, bounded source chunking, cosine similarity, short-text/headline abstention, and immutable `INSUFFICIENT_EVIDENCE` / `UNCHANGED_SHADOW_ONLY` labels.
2. `scripts/M73_step45_embedding_shadow.py` — read-only comparison for the **306 direct-G0-parent events**. Reuses Step-43 original-run validation and normalized frozen-source checksum, and records the model's actual file-content fingerprint; analyzes ADD/REMOVE/REPLACE new and old keyword scores. Does not analyze evolved-parent events lacking a defensible source mapping.
3. Two `unittest` modules containing **19 dependency-free tests**. Tests use synthetic vectors and **do not validate a real embedding model's scientific performance**.

No existing file is replaced, and no evolution configuration, mutation, scheduler, RNG, fitness, ontology, source data, or M7.2 output is modified. Output is written **only** to `outputs/m73_evaluation/step45_semantic_similarity_shadow/`.

## Step A: install and verify the source-only overlay

From the `phase2-backend` project root on branch `milestone7.3-semantic-shadow`:

```bash
conda activate genolom-p2
unzip -o ~/Downloads/M73_STEP45_Embedding_Shadow_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m73_semantic_similarity_shadow.py' -v
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m73_step45_shadow_cli.py' -v
PYTHONPATH=src python -m pytest -q
```

Expected **19 new tests**, **240 total tests** if the existing 221 remain unchanged. The source-only tests do not require PyTorch or sentence-transformers. Do **not commit** until tests pass and model-scored audit succeeds.

## Step B: OPTIONAL real-model benchmark in isolated Conda environment

The project evolution environment `genolom-p2` must remain unchanged. The following **separate environment** is one possible way to run the shadow benchmark when dependencies and internet access are available:

```bash
conda create -n genolom-m73-emb python=3.11 -y
conda activate genolom-m73-emb
python -m pip install "sentence-transformers>=3,<6" "pytest>=8,<10"

python - <<'PY'
from pathlib import Path
from sentence_transformers import SentenceTransformer
out = Path.home() / "models" / "genolom-m73-all-MiniLM-L6-v2"
out.parent.mkdir(parents=True, exist_ok=True)
model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu", trust_remote_code=False)
model.save(str(out))
print("Saved local model:", out)
PY

PYTHONPATH=src python scripts/M73_step45_embedding_shadow.py \
  --project-root "$PWD" \
  --model-path "$HOME/models/genolom-m73-all-MiniLM-L6-v2" \
  --device cpu
```

The model download is **only** in the explicitly run preparation command; the benchmark itself loads a **pre-downloaded local model** with `local_files_only=True` and `trust_remote_code=False`. It uses model-content SHA-256, local `sentence-transformers` version and CPU device in the audit manifest. The model weights are **not included** in the ZIP and **must not be committed** to the project. If you cannot access Hugging Face, stop before Step B rather than substituting an unspecified model.

Model selection and software versions are exploratory; pin them precisely before a publication-grade confirmatory experiment. The extra environment can differ from GenoLOM's evolution environment without altering the frozen results.

## Expected output and interpretation

- `direct_g0_semantic_similarity_SHADOW.csv`: one event per direct G0 parent, with a source-content hash, old/new keyword cosine scores, lexical anchors and explicit abstention labels. Headings/very short evidence do not get numeric scores.
- `benchmark_manifest.json`: model-content fingerprint, evaluation environment, counts and limitations.

**Critical interpretation:** We measure only whether a *pretrained model* places a keyword embedding near an *original G0 source excerpt*. A high cosine does **not** prove relevance, a low cosine does **not** prove irrelevance, and source excerpts may not correspond to current evolved LO content. Comparing scores with the earlier AI-only 81-case labels cannot yield independent validation, and no threshold is selected here. The Step-43 human-adjudication contract stays unchanged.

## Next after reviewing the data

Obtain independent annotation of source-text/keyword pairs, including negatives and indirect semantic matches, partition by **source LO / description family** rather than individual mutation event, then calibrate and evaluate the frozen model on disjoint groups. Only then consider a *shadow* tri-state model verdict and, later, a matched-rejection mutation experiment.
