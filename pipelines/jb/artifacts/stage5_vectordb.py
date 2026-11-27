"""Stage-5 WP6: numpy vs Chroma vector backend - equivalence, speed, size, memory.

    .venv/Scripts/python.exe -m pipelines.jb.artifacts.stage5_vectordb [--ef 200]

Questions: every row of data/.eval/stage5/sets/*.jsonl (WP1 sets), deduplicated by question text.
Query vectors come from jb.run_search with the query-embedding cache on (data/.cache/jb/, one API call per new
question, text-embedding-3-small). No LLM call. Writes data/.eval/stage5/vectordb/result-ef<ef>.json and prints
the tables used in artifacts/stage5_vectordb.md.
"""

import argparse
import ctypes
import glob
import json
import os
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def rss_mb():
    """Working set of this process (Windows) or ru_maxrss elsewhere, in MB."""
    if os.name == "nt":
        class PMC(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + [
                (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                              "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                              "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
        k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        return pmc.WorkingSetSize / 1e6
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e3


def dir_mb(path):
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file()) / 1e6


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q / 100 * (len(values) - 1))))] if values else None


def questions():
    seen, rows = set(), []
    for path in sorted(glob.glob(str(ROOT / "data/.eval/stage5/sets/*.jsonl"))):
        for line in open(path, encoding="utf-8"):
            row = json.loads(line)
            if row["question"] not in seen:
                seen.add(row["question"])
                rows.append({"id": row["id"], "set": Path(path).stem, "question": row["question"]})
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ef", type=int, default=200)
    args = parser.parse_args()

    from pipelines import jb
    from pipelines.jb import retrieve as rt
    from pipelines.jb import vectordb

    jb.DEFAULTS["cache"] = dict(jb.DEFAULTS["cache"], query_embedding=True)
    jb.DEFAULTS["vector_backend"] = "numpy"

    mem0 = rss_mb()
    start = time.perf_counter()
    index = jb.current_index()
    t_numpy_load = time.perf_counter() - start
    mem_numpy = rss_mb()
    import numpy as np
    vectors = np.load(index.path, allow_pickle=False)["vectors"]

    start = time.perf_counter()
    vectordb.load_collection(vectors, index.chunks, index.meta.get("index_run_id"), search_ef=args.ef,
                             rebuild=True)
    t_build = time.perf_counter() - start
    del vectors
    start = time.perf_counter()  # reopen the persisted collection (what a server start would do)
    col = vectordb.load_collection(None, index.chunks, index.meta.get("index_run_id"), search_ef=args.ef)
    t_open = time.perf_counter() - start
    chroma = vectordb.ChromaVectorRetriever(col, index.chunks)
    chroma.search(None, None, 1, query_vector=np.ones(index.vector.matrix.shape[1]))  # warm the HNSW segment
    mem_chroma = rss_mb()

    rows = questions()
    out, t_np, t_ch, t_hy = [], {"numpy": [], "chroma": []}, {"numpy": [], "chroma": []}, {}
    t_hy = {"numpy": [], "chroma": []}
    for row in rows:
        q = row["question"]
        jb.DEFAULTS["vector_backend"] = "numpy"
        start = time.perf_counter()
        res = jb.run_search(q)
        t_hy["numpy"].append(time.perf_counter() - start)
        qv, targets = res.get("query_vector"), res.get("targets") or ()
        if qv is None:
            row["error"] = "no query vector"
            out.append(row)
            continue
        hy_np = [index.chunks[i]["chunk_id"] for i, _ in res["ranked"][:5]]
        mask = rt.model_mask(index.chunks, set(targets)) if targets else None
        start = time.perf_counter()
        v_np = index.vector.search(q, mask, 50, query_vector=qv)
        t_np["numpy"].append(time.perf_counter() - start)
        start = time.perf_counter()
        v_ch = chroma.search(q, mask, 50, query_vector=qv)
        t_np["chroma"].append(time.perf_counter() - start)
        filter_kind = chroma.last_filter if mask is not None else "none"

        jb.DEFAULTS["vector_backend"] = "chroma"
        start = time.perf_counter()
        res_ch = jb.run_search(q)
        t_hy["chroma"].append(time.perf_counter() - start)
        hy_ch = [jb.current_index().chunks[i]["chunk_id"] for i, _ in res_ch["ranked"][:5]]

        a, b = [i for i, _ in v_np], [i for i, _ in v_ch]
        # same query without the model filter (pure HNSW vs exact search)
        u_np = [i for i, _ in index.vector.search(q, None, 50, query_vector=qv)]
        u_ch = [i for i, _ in chroma.search(q, None, 50, query_vector=qv)]
        row.update({
            "nofilter_jaccard50": len(set(u_np) & set(u_ch)) / max(1, len(set(u_np) | set(u_ch))),
            "nofilter_top5_same_order": u_np[:5] == u_ch[:5],
            "targets": sorted(targets), "filter": filter_kind,
            "jaccard50": len(set(a) & set(b)) / max(1, len(set(a) | set(b))),
            "top5_same_order": a[:5] == b[:5], "top5_same_set": set(a[:5]) == set(b[:5]),
            "top1_same": a[:1] == b[:1], "n_numpy": len(a), "n_chroma": len(b),
            "missing_in_chroma": [i for i in a if i not in set(b)][:10],
            "max_score_diff": max((abs(x - y) for (_, x), (_, y) in zip(v_np, v_ch)), default=0.0),
            "hybrid5_same_order": hy_np == hy_ch, "hybrid5_same_set": set(hy_np) == set(hy_ch),
            "hybrid5_numpy": hy_np, "hybrid5_chroma": hy_ch,
        })
        out.append(row)

    ok = [r for r in out if "jaccard50" in r]

    def share(key, subset=None):
        subset = ok if subset is None else subset
        return f"{sum(bool(r[key]) for r in subset)}/{len(subset)}"

    filtered = [r for r in ok if r["filter"] != "none"]
    summary = {
        "ef_search": args.ef, "questions": len(rows), "compared": len(ok),
        "jaccard50_mean": statistics.mean(r["jaccard50"] for r in ok),
        "jaccard50_min": min(r["jaccard50"] for r in ok),
        "jaccard50_eq1": share_eq1 if (share_eq1 := f"{sum(r['jaccard50'] == 1 for r in ok)}/{len(ok)}") else None,
        "top5_same_order": share("top5_same_order"), "top5_same_set": share("top5_same_set"),
        "top1_same": share("top1_same"),
        "hybrid5_same_order": share("hybrid5_same_order"), "hybrid5_same_set": share("hybrid5_same_set"),
        "filtered": len(filtered), "filter_kinds": {k: sum(r["filter"] == k for r in ok)
                                                    for k in ("none", "models", "ids")},
        "filtered_jaccard50_mean": statistics.mean(r["jaccard50"] for r in filtered) if filtered else None,
        "unfiltered_jaccard50_mean": (statistics.mean(r["jaccard50"] for r in ok if r["filter"] == "none")
                                      if len(filtered) < len(ok) else None),
        "targets_count": {n: sum(len(r["targets"]) == n for r in ok) for n in sorted({len(r["targets"]) for r in ok})},
        "nofilter_jaccard50_mean": statistics.mean(r["nofilter_jaccard50"] for r in ok),
        "nofilter_jaccard50_min": min(r["nofilter_jaccard50"] for r in ok),
        "nofilter_top5_same_order": share("nofilter_top5_same_order"),
        "no_vector_ids": [r["id"] for r in out if "jaccard50" not in r],
        "max_score_diff": max(r["max_score_diff"] for r in ok),
        "diff_ids": {"vector_top5": [r["id"] for r in ok if not r["top5_same_order"]],
                     "hybrid_top5": [r["id"] for r in ok if not r["hybrid5_same_order"]]},
        "ms": {name: {"vector_p50": pct(t_np[name], 50) * 1e3, "vector_p95": pct(t_np[name], 95) * 1e3,
                      "search_p50": pct(t_hy[name], 50) * 1e3, "search_p95": pct(t_hy[name], 95) * 1e3}
               for name in ("numpy", "chroma")},
        "load_s": {"numpy_index": t_numpy_load, "chroma_build": t_build, "chroma_open": t_open},
        "disk_mb": {"npz": index.path.stat().st_size / 1e6, "chroma_dir": dir_mb(vectordb.DB_DIR)},
        "rss_mb": {"start": mem0, "after_numpy_index": mem_numpy, "after_chroma": mem_chroma},
    }
    target = ROOT / "data/.eval/stage5/vectordb" / f"result-ef{args.ef}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"summary": summary, "rows": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"-> {target}")


if __name__ == "__main__":
    main()
