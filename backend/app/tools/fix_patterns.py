"""Fix-pattern library used by the offline policy to generate patches.

Each pattern is a source-to-source transform for a *class* of defect,
parameterised by evidence (table alias, column names). Patterns do not know
which file contains a bug: the investigator locates the code first and the
pattern either applies cleanly or reports that it does not fit. With an LLM
provider, patches are written by the model instead and go through the same
apply/test harness.
"""
import re
from dataclasses import dataclass


@dataclass
class PatchProposal:
    pattern: str
    path: str
    new_content: str
    summary: str
    requires_business_decision: bool = False


def _sql_blocks(source: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), m.group(0)) for m in re.finditer(r'"""(.*?)"""', source, re.S)]


def exclude_non_success(source: str, path: str, table: str = "payments", status_value: str = "SUCCESS") -> PatchProposal | None:
    """Aggregation over `table` that does not filter on status: add `alias.status = 'SUCCESS'`."""
    for start, end, block in _sql_blocks(source):
        m = re.search(rf"FROM\s+{table}\s+(\w+)", block, re.I)
        if not m or "sum(" not in block.lower() or "status" in block.lower():
            continue
        alias = m.group(1)
        where = re.search(r"^(\s*)WHERE\s.+$", block, re.M | re.I)
        if not where:
            continue
        indent = where.group(1).replace("\n", "")
        line_end = block.find("\n", where.end() - 1)
        line_end = where.end() if line_end == -1 else line_end
        new_block = block[:where.end()] + f"\n{indent}  AND {alias}.status = '{status_value}'" + block[where.end():]
        new_source = source[:start] + new_block + source[end:]
        return PatchProposal("exclude_non_success", path, new_source,
                             f"Only count {table} with status = '{status_value}' in the aggregate (alias `{alias}`).")
    return None


def bound_ratio(source: str, path: str, upper: float = 100.0) -> PatchProposal | None:
    """Percentage computed without bounds: clamp to [0, upper]."""
    rx = re.compile(r"round\((\w+) / (\w+) \* 100, 2\)")
    if not rx.search(source) or "min(round(" in source:
        return None
    new_source = rx.sub(lambda m: f"min(round({m.group(1)} / {m.group(2)} * 100, 2), {upper})", source, count=1)
    return PatchProposal("bound_ratio", path, new_source, f"Clamp the computed percentage at {upper:g}%.")


def attribute_to_actor(source: str, path: str, owner_expr: str, actor_column: str, alias: str = "p",
                       fallback_to_owner: bool = False) -> PatchProposal | None:
    """Credit fact rows to the actor recorded on the row instead of the current owner of the parent record."""
    for start, end, block in _sql_blocks(source):
        if "sum(" not in block.lower() or f"{owner_expr} = ?" not in block:
            continue
        replacement = (f"COALESCE({alias}.{actor_column}, {owner_expr}) = ?" if fallback_to_owner
                       else f"{alias}.{actor_column} = ?")
        new_block = block.replace(f"{owner_expr} = ?", replacement, 1)
        new_source = source[:start] + new_block + source[end:]
        summary = (f"Credit rows to `{alias}.{actor_column}` and fall back to `{owner_expr}` when it is NULL."
                   if fallback_to_owner else f"Credit rows to `{alias}.{actor_column}` instead of `{owner_expr}`.")
        return PatchProposal("attribute_to_actor_with_fallback" if fallback_to_owner else "attribute_to_actor",
                             path, new_source, summary, requires_business_decision=fallback_to_owner)
    return None
