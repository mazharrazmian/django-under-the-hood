"""
Chapter 6.2: Building a Lazy QuerySet, Q-Node AST, Result Cache, and Parameterized
SQL Compiler from Scratch in Pure Python + SQLite.

Demonstrates:
1. Why chaining `.filter().exclude().order_by()[:5]` executes ZERO SQL queries.
2. How `Q` objects form a boolean Abstract Syntax Tree (`&`, `|`, `~`).
3. How `SQLCompiler` walks the AST to emit parameterized `(sql, params)` tuples.
4. How `_clone()` and `_result_cache` govern evaluation triggers (`__iter__`, `__len__`, `__bool__`).
"""
from collections.abc import Iterator
import copy
from dataclasses import dataclass, field
import sqlite3
from typing import Any


class QNode:
    """
    Rebuilds `django.db.models.Q` as a boolean Abstract Syntax Tree (AST).
    Supports `&` (AND), `|` (OR), and `~` (NOT) composition.
    """

    AND = "AND"
    OR = "OR"

    def __init__(
        self,
        *children: Any,
        _connector: str = AND,
        _negated: bool = False,
        **lookups: Any,
    ) -> None:
        self.connector = _connector
        self.negated = _negated
        # Leaf nodes are (lookup_key, value) tuples; internal nodes are child QNodes
        self.children: list[Any] = list(children) + list(lookups.items())

    def _combine(self, other: "QNode", connector: str) -> "QNode":
        if not isinstance(other, QNode):
            raise TypeError(f"Cannot combine QNode with {type(other).__name__}")
        return QNode(self, other, _connector=connector)

    def __and__(self, other: "QNode") -> "QNode":
        return self._combine(other, self.AND)

    def __or__(self, other: "QNode") -> "QNode":
        return self._combine(other, self.OR)

    def __invert__(self) -> "QNode":
        cloned = copy.deepcopy(self)
        cloned.negated = not cloned.negated
        return cloned


@dataclass
class QueryPlan:
    """
    Mirrors `django.db.models.sql.Query`.
    Holds the unevaluated relational algebra tree before SQL compilation.
    """

    table: str
    columns: tuple[str, ...]
    where: QNode | None = None
    order_by: list[str] = field(default_factory=list)
    limit: int | None = None
    offset: int = 0

    def clone(self) -> "QueryPlan":
        return copy.deepcopy(self)


class MiniSQLCompiler:
    """
    Mirrors `django.db.models.sql.compiler.SQLCompiler`.
    Walks a `QueryPlan` and compiles it into a parameterized `(sql, params)` pair.
    """

    OPERATORS = {
        "exact": "=",
        "gt": ">",
        "gte": ">=",
        "lt": "<",
        "lte": "<=",
        "contains": "LIKE",
    }

    def __init__(self, plan: QueryPlan) -> None:
        self.plan = plan

    def _compile_q(self, node: QNode, params: list[Any]) -> str:
        fragments: list[str] = []
        for child in node.children:
            if isinstance(child, QNode):
                fragments.append(self._compile_q(child, params))
            else:
                raw_key, val = child
                if "__" in raw_key:
                    col, lookup = raw_key.split("__", 1)
                else:
                    col, lookup = raw_key, "exact"

                op = self.OPERATORS[lookup]
                if lookup == "contains":
                    val = f"%{val}%"
                fragments.append(f'"{col}" {op} ?')
                params.append(val)

        joined = f" {node.connector} ".join(fragments)
        if len(fragments) > 1:
            joined = f"({joined})"
        if node.negated:
            joined = f"NOT ({joined})"
        return joined

    def as_sql(self) -> tuple[str, list[Any]]:
        cols = ", ".join(f'"{c}"' for c in self.plan.columns)
        sql = f'SELECT {cols} FROM "{self.plan.table}"'
        params: list[Any] = []

        if self.plan.where is not None:
            where_sql = self._compile_q(self.plan.where, params)
            sql += f" WHERE {where_sql}"

        if self.plan.order_by:
            order_clauses = []
            for spec in self.plan.order_by:
                if spec.startswith("-"):
                    order_clauses.append(f'"{spec[1:]}" DESC')
                else:
                    order_clauses.append(f'"{spec}" ASC')
            sql += " ORDER BY " + ", ".join(order_clauses)

        if self.plan.limit is not None:
            sql += " LIMIT ?"
            params.append(self.plan.limit)
        if self.plan.offset:
            sql += " OFFSET ?"
            params.append(self.plan.offset)

        return sql, params


class LazyQuerySet:
    """
    Mirrors `django.db.models.QuerySet`:
    - Transformation methods (`filter`, `exclude`, `order_by`, slicing) clone the
      QueryPlan without touching the database.
    - Evaluation triggers (`__iter__`, `__len__`, `__bool__`) compile & execute SQL
      once, storing hydrated rows inside `self._result_cache`.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        plan: QueryPlan,
        query_log: list[tuple[str, list[Any]]] | None = None,
    ) -> None:
        self._conn = conn
        self.query = plan
        self._result_cache: list[dict[str, Any]] | None = None
        self.query_log = query_log if query_log is not None else []

    def _clone(self) -> "LazyQuerySet":
        # Notice: _result_cache is intentionally NOT copied to the clone!
        return LazyQuerySet(self._conn, self.query.clone(), self.query_log)

    def filter(self, *q_nodes: QNode, **lookups: Any) -> "LazyQuerySet":
        clone = self._clone()
        incoming = QNode(*q_nodes, **lookups)
        clone.query.where = (
            incoming if clone.query.where is None else (clone.query.where & incoming)
        )
        return clone

    def exclude(self, *q_nodes: QNode, **lookups: Any) -> "LazyQuerySet":
        return self.filter(~QNode(*q_nodes, **lookups))

    def order_by(self, *fields: str) -> "LazyQuerySet":
        clone = self._clone()
        clone.query.order_by = list(fields)
        return clone

    def __getitem__(self, item: slice | int) -> Any:
        if isinstance(item, slice):
            clone = self._clone()
            start = item.start or 0
            stop = item.stop
            clone.query.offset = start
            if stop is not None:
                clone.query.limit = stop - start
            return clone
        # Integer indexing triggers evaluation (or reads from _result_cache)
        self._fetch_all()
        return self._result_cache[item]

    def sql_and_params(self) -> tuple[str, list[Any]]:
        return MiniSQLCompiler(self.query).as_sql()

    def _fetch_all(self) -> None:
        if self._result_cache is None:
            sql, params = self.sql_and_params()
            self.query_log.append((sql, params))
            cursor = self._conn.execute(sql, params)
            cols = self.query.columns
            self._result_cache = [
                dict(zip(cols, row, strict=True)) for row in cursor.fetchall()
            ]

    def __iter__(self) -> Iterator[dict[str, Any]]:
        self._fetch_all()
        return iter(self._result_cache)

    def __len__(self) -> int:
        self._fetch_all()
        return len(self._result_cache)

    def __bool__(self) -> bool:
        self._fetch_all()
        return bool(self._result_cache)


if __name__ == "__main__":
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT NOT NULL,
            title TEXT NOT NULL,
            price_cents INTEGER NOT NULL,
            stock INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO products (sku, title, price_cents, stock) VALUES (?, ?, ?, ?)",
        [
            ("LAP-14", "NexusBook Pro 14", 199900, 8),
            ("LAP-16", "NexusBook Max 16", 289900, 3),
            ("ACC-01", "USB-C Braided Cable", 1900, 0),
            ("MON-27", "Studio Display 27", 149900, 5),
        ],
    )

    executed_queries: list[tuple[str, list[Any]]] = []
    base_qs = LazyQuerySet(
        conn,
        QueryPlan(
            table="products",
            columns=("id", "sku", "title", "price_cents", "stock"),
        ),
        query_log=executed_queries,
    )

    # 1. Chain four transformations + QNode OR/NOT boolean AST
    chained_qs = (
        base_qs.filter(
            QNode(title__contains="NexusBook") | QNode(price_cents__gte=100000)
        )
        .exclude(stock=0)
        .order_by("-price_cents")[:2]
    )

    # ZERO queries executed so far!
    assert len(executed_queries) == 0, "Chaining must never hit the database!"

    sql, params = chained_qs.sql_and_params()
    print("[Ch06 Compiled SQL]:", sql)
    print("[Ch06 Bound Params]:", params)

    # 2. First iteration triggers SQL compilation + execution ONCE
    first_pass = [row["sku"] for row in chained_qs]
    assert first_pass == ["LAP-16", "LAP-14"]
    assert len(executed_queries) == 1

    # 3. Second iteration reads from `_result_cache` (still 1 SQL query total!)
    second_pass = [row["sku"] for row in chained_qs]
    assert second_pass == ["LAP-16", "LAP-14"]
    assert len(executed_queries) == 1
    print("[Ch06 LazyQuerySet] Verified lazy AST chaining, SQL compilation, and _result_cache!")
