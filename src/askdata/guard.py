"""SQL guard: parse, allow-list, limit enforcement, PII masking."""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

DIALECT = "sqlite"
MASK = "***"
BLOCKED_FUNCS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "randomblob", "zeroblob"}
# Any of these node types anywhere in the tree means the statement is not a pure read.
WRITE_NODES = tuple(
    getattr(exp, n) for n in (
        "Insert", "Update", "Delete", "Create", "Drop", "Alter", "AlterTable", "Merge", "Command",
        "Pragma", "Attach", "Detach", "TruncateTable", "Transaction", "Commit", "Rollback",
        "Set", "Use", "LoadData", "Copy", "Grant",
    ) if hasattr(exp, n)
)


class GuardError(ValueError):
    """Raised when SQL is rejected. The message is safe to feed back to the model."""


@dataclass
class Guarded:
    sql: str
    limit: int
    masked_columns: frozenset[str]


class Guard:
    def __init__(self, max_rows: int = 200, pii_columns: frozenset[str] = frozenset()):
        self.max_rows = max_rows
        self.pii = frozenset(c.lower() for c in pii_columns)

    def check(self, sql: str) -> Guarded:
        if not sql or not sql.strip():
            raise GuardError("empty SQL")
        try:
            stmts = sqlglot.parse(sql, read=DIALECT)
        except SqlglotError as e:
            raise GuardError(f"SQL could not be parsed: {str(e)[:200]}") from e
        stmts = [s for s in stmts if s is not None]
        if len(stmts) != 1:
            raise GuardError("exactly one statement is allowed")
        tree = stmts[0]
        if not isinstance(tree, exp.Query):  # Select, Union/Except/Intersect, Subquery
            raise GuardError(f"only SELECT / WITH queries are allowed, got {type(tree).__name__}")
        for node in tree.walk():
            if isinstance(node, WRITE_NODES):
                raise GuardError(f"{type(node).__name__} is not allowed (read-only)")
            if isinstance(node, (exp.Anonymous, exp.Func)):
                name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
                if name in BLOCKED_FUNCS:
                    raise GuardError(f"function {name} is not allowed")
            if isinstance(node, exp.Table) and node.name.lower().startswith("sqlite_"):
                raise GuardError("access to sqlite_* system tables is not allowed")
            if isinstance(node, exp.Into):
                raise GuardError("SELECT INTO is not allowed")
        tree = self._mask_pii(tree)
        tree, limit = self._enforce_limit(tree)
        return Guarded(sql=tree.sql(dialect=DIALECT), limit=limit, masked_columns=self.pii)

    def _enforce_limit(self, tree: exp.Query):
        cur = tree.args.get("limit")
        if cur is not None:
            expr = cur.expression
            if isinstance(expr, exp.Literal) and expr.is_int and int(expr.name) <= self.max_rows:
                return tree, int(expr.name)
        tree = tree.limit(self.max_rows, copy=False)
        return tree, self.max_rows

    def _mask_pii(self, tree: exp.Query) -> exp.Query:
        if not self.pii:
            return tree
        cols = [c for c in tree.find_all(exp.Column) if c.name.lower() in self.pii]
        for col in cols:
            lit = exp.Literal.string(MASK)
            parent = col.parent
            if isinstance(parent, exp.Select) and col.arg_key == "expressions":
                # bare projection: keep the output column name
                col.replace(exp.alias_(lit, col.name, quoted=True))
            else:
                col.replace(lit)
        return tree

    def mask_result(self, columns: list[str], rows: list[tuple]) -> list[tuple]:
        """Second layer: mask by output column name (covers SELECT * expansion)."""
        idx = {i for i, c in enumerate(columns) if c.lower() in self.pii}
        if not idx:
            return rows
        return [tuple(MASK if i in idx else v for i, v in enumerate(r)) for r in rows]
