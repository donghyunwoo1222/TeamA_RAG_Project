"""List the brochure "#main" spec parents of the current index (chunk_id, applicable_models, tokens) and show
which "#main" spec_main_rows() adds for each spec-table parent of the index (DEFAULTS["spec_main_row"])."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipelines import jb  # noqa: E402
from pipelines.jb.chunk import count_tokens, TOKEN_METHOD  # noqa: E402

index = jb.current_index()
parents = index.parents
print("index:", getattr(index, "path", "?"), "| tokens:", TOKEN_METHOD)
for pid, p in sorted(parents.items()):
    if pid.startswith("BRO-") and pid.endswith("#main"):
        print(pid, p.get("applicable_models"), count_tokens(p.get("text") or ""),
              "spec:", jb.is_brochure_spec(p))
print()
for pid, p in sorted(parents.items()):
    if pid.startswith("BRO-") and jb.is_brochure_spec(p) and not pid.endswith("#main"):
        item = {"parent_chunk_id": pid, "document_id": p["document_id"], "pdf_page": p.get("pdf_page_start")}
        for model in p.get("applicable_models") or ():
            _out, added = jb.spec_main_rows([item], parents, {model})
            print(pid, model, "->", [a["parent_chunk_id"] for a in added])
