#!/usr/bin/env python3
"""Exploratory semantic-similarity benchmark for verified M7.2 C logs.

Uses the Step-43 frozen G0 source data and direct-parent audit. Never changes
mutation behavior, audit state, the reference, or any experiment artifact.

Requires a PRE-DOWNLOADED LOCAL SentenceTransformer model; no network access
is attempted, and no version- or model-independent similarity threshold is used.
"""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import sys

from genolom_evolution.evolution.semantic_similarity_shadow import VERSION, score_keyword


def fingerprint_model(path: Path) -> str:
    """Hash the actual model contents, not a mutable model name or timestamp."""
    if not path.is_dir():
        raise FileNotFoundError(f"Local model directory does not exist: {path}")
    files = sorted(p for p in path.rglob("*") if p.is_file() and not p.is_symlink())
    if not files:
        raise ValueError("Model directory contains no files")
    digest = sha256()
    for p in files:
        rel = p.relative_to(path).as_posix().encode()
        digest.update(len(rel).to_bytes(4, "big"))
        digest.update(rel)
        digest.update(bytes.fromhex(sha256(p.read_bytes()).hexdigest()))
    return digest.hexdigest()


def safe_csv(value):
    t = str(value)
    if t.lstrip().startswith(("=", "+", "-", "@")) and not re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)", t.strip()):
        return "'" + t
    return t


def evaluate_direct_g0(*, root: Path, model_path: Path, seeds: list[int], output: Path, device: str = "cpu"):
    # Import the already-tested Step43 source and original run validator; both
    # filenames and output schema are frozen. No duplicate event parsing rules.
    import importlib.util
    source_path = root / "scripts/M73_step43_direct_g0_source_audit.py"
    spec = importlib.util.spec_from_file_location("m73_step43_source_audit", source_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load Step43 source audit: {source_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    frozen = module.load_source(root / "reviews/m73_evidence/chapter1_source_evidence.csv")
    rows = []
    for seed in seeds:
        if seed not in module.RUNS:
            raise ValueError(f"seed not in frozen study: {seed}")
        source_records, count = module.audit_run(
            seed=seed, path=root / "outputs/evolution" / module.RUNS[seed], source=frozen
        )
        if len(source_records) != module.EXPECTED_DIRECT[seed]:
            raise ValueError("Unexpected direct-G0 count")
        print(f"Seed {seed}: {count} original events; {len(source_records)} direct G0", flush=True)
        rows += source_records

    # Only import heavyweight, optional model dependency after full run validation.
    try:
        import sentence_transformers
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError("Optional package missing: install sentence-transformers in a separate evaluation environment") from exc
    model_id = fingerprint_model(model_path)
    model = SentenceTransformer(str(model_path), device=device, trust_remote_code=False, local_files_only=True)
    model.eval()
    # Freeze all model inputs to a unique ordered collection. This avoids
    # re-encoding identical source excerpts hundreds of times.
    queries = {}
    for row in rows:
        original = frozen[row["parent_g0_id"]]
        text, kind = original["raw_text"], original["type"]
        for side in ("new", "old"):
            kw = row[f"{side}_keyword"]
            if kw:
                queries[(row["parent_g0_id"], kw)] = (text, kind)
    cache = {}
    def embed(texts):
        vectors = model.encode(texts, batch_size=16, show_progress_bar=False,
                               convert_to_numpy=True, normalize_embeddings=True)
        return vectors.tolist()
    for (lo_id, keyword), (text, kind) in queries.items():
        cache[(lo_id, keyword)] = score_keyword(
            keyword=keyword, evidence_text=text, source_type=kind,
            model_id=model_id, embed=embed,
        )

    output_rows = []
    for r in rows:
        data = {
            "seed": r["seed"], "generation": r["generation"],
            "event_id": r["event_id"], "parent_g0_id": r["parent_g0_id"],
            "source_text_sha256": r["source_text_sha256"],
            "action": r["action"], "new_keyword": r["new_keyword"],
            "old_keyword": r["old_keyword"],
            "new_source_anchor": r["new_source_anchor"],
            "old_source_anchor": r["old_source_anchor"],
            "semantic_verdict": "INSUFFICIENT_EVIDENCE",
            "mutation_decision": "UNCHANGED_SHADOW_ONLY",
            "model_sha256": model_id,
        }
        for side in ("new", "old"):
            kw = r[f"{side}_keyword"]
            obs = cache.get((r["parent_g0_id"], kw)) if kw else None
            data[f"{side}_cosine_max"] = (f"{obs.cosine_max_chunk:.6f}" if obs and obs.cosine_max_chunk is not None else "")
            data[f"{side}_evidence_quality"] = obs.source_quality if obs else "NO_KEYWORD"
            data[f"{side}_n_chunks"] = obs.n_chunks if obs else 0
        output_rows.append(data)

    output.mkdir(parents=True, exist_ok=True)
    keys = list(output_rows[0]) if output_rows else []
    with (output / "direct_g0_semantic_similarity_SHADOW.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        writer.writerows([{k: safe_csv(v) for k, v in row.items()} for row in output_rows])
    manifest = {
        "study": "M7.3_STEP45_UNCALIBRATED_EMBEDDING_SIMILARITY_SHADOW",
        "status": "EXPLORATORY_PROXY_ONLY_NOT_SEMANTIC_VALIDATION",
        "evaluator_version": VERSION,
        "model_content_sha256": model_id,
        "model_path": str(model_path.resolve()),
        "sentence_transformers_version": sentence_transformers.__version__,
        "python": platform.python_version(),
        "device": device,
        "source_normalized_sha256": module.SOURCE_SHA,
        "approved_pool_sha256": module.POOL_SHA,
        "seeds": seeds,
        "event_count": sum(module.EXPECTED_EVENTS[s] for s in seeds),
        "direct_g0_parent_events": len(rows),
        "rows_with_new_keyword_score": sum(bool(r["new_cosine_max"]) for r in output_rows),
        "rows_with_old_keyword_score": sum(bool(r["old_cosine_max"]) for r in output_rows),
        "limitations": [
            "Direct G0 source excerpt is NOT independently verified current evolved LO content.",
            "Cosine similarity does not measure entailment, correctness or educational quality.",
            "Scores are uncalibrated; never threshold for accept/reject without independent human reference labels.",
            "Most M7.2 keyword events are evolved-parent events and are NOT scored here.",
            "No mutations were changed or rejected. No fitness, scheduler, RNG, or frozen data modified.",
        ],
    }
    (output / "benchmark_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("\nSTEP 45 EMBEDDING SHADOW BENCHMARK: PASS")
    print(f"Direct-G0 records scored/abstained: {len(output_rows)}")
    print("No mutations changed or rejected")
    print(f"Output: {output}")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--model-path", type=Path, required=True, help="Existing local pretrained SentenceTransformer directory")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args(argv)
    root = args.project_root.resolve()
    out = args.output or root / "outputs/m73_evaluation/step45_semantic_similarity_shadow"
    if not args.model_path.is_dir():
        parser.error("--model-path must be a pre-downloaded local model directory; network downloads are disabled")
    evaluate_direct_g0(root=root, model_path=args.model_path.resolve(), seeds=sorted(set(args.seeds)), output=out, device=args.device)


if __name__ == "__main__":
    main()
