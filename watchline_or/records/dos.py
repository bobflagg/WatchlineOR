"""NYS DOS entity filings, looked up by (normalized) entity name.

CAVEATS surfaced to the annotator, because they change how absence should be read:
  * `ceoname` is populated for only ~11% of LLCs; `dosprocessname` is usually the entity itself.
  * DOS "active corporations" is ACTIVE-only — a dissolved shell is simply absent.
  => "No DOS match" is NOT evidence of "no such entity" or "unrelated." Treat DOS as supporting,
     never dispositive.
"""
from __future__ import annotations

from watchline_or.records.db import marks, norm_name


def entities(conn, names: list[str]) -> dict[str, list[dict]]:
    """normalized-name -> [DOS filing rows]. Join is by name, so collisions are possible — the UI
    shows the matched `currententityname` for the annotator to sanity-check."""
    keys = sorted({norm_name(n) for n in names if n})
    out: dict[str, list[dict]] = {}
    for i in range(0, len(keys), 500):
        chunk = keys[i:i + 500]
        for r in conn.execute(
                "SELECT currententityname, ceoname, dosprocessname, registeredagentname, "
                "dosprocessaddress1, dosprocesscity, dosprocessstate, dosprocesszip, entitytype, "
                f"county, initialdosfilingdate FROM dos WHERE normname IN ({marks(len(chunk))})",
                chunk).fetchall():
            out.setdefault(norm_name(r["currententityname"]), []).append(r)
    return out
