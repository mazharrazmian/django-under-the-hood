"""
Chapter 7.2: Rebuilding Django's Migration Engine from Scratch in Pure Python + SQLite.

Deconstructs the four pillars of `django.db.migrations`:
1. `ProjectState` & `TableState`: How Django reconstructs historical schemas in memory
   by replaying operations WITHOUT inspecting the live database!
2. `Operation` (`CreateTable`, `AddColumn`, `RunPython`): Dual `state_forwards()` and
   `database_forwards()` / `database_backwards()` methods.
3. `MiniAutodetector`: Diffing `old_state` vs `target_state` to synthesize new migration files.
4. `MigrationGraph` & `MiniExecutor`: Topological sorting (Kahn's algorithm) over DAG
   dependencies and atomic tracking inside a `django_migrations` ledger table.
"""
from collections import deque
from collections.abc import Callable
import copy
from dataclasses import dataclass, field
import sqlite3
from typing import Any


@dataclass
class ColumnDef:
    name: str
    sql_type: str
    nullable: bool = False
    default: Any = None
    primary_key: bool = False

    def to_ddl(self) -> str:
        parts = [f'"{self.name}"', self.sql_type]
        if self.primary_key:
            parts.append("PRIMARY KEY AUTOINCREMENT")
        elif not self.nullable:
            parts.append("NOT NULL")
        if self.default is not None:
            literal = f"'{self.default}'" if isinstance(self.default, str) else str(self.default)
            parts.append(f"DEFAULT {literal}")
        return " ".join(parts)


@dataclass
class TableState:
    name: str
    columns: dict[str, ColumnDef] = field(default_factory=dict)


@dataclass
class ProjectState:
    """Mirrors `django.db.migrations.state.ProjectState`."""

    tables: dict[str, TableState] = field(default_factory=dict)

    def clone(self) -> "ProjectState":
        return copy.deepcopy(self)


class MiniSchemaEditor:
    """Mirrors `django.db.backends.base.schema.BaseDatabaseSchemaEditor`."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.executed_ddl: list[str] = []

    def execute(self, sql: str, params: tuple | list = ()) -> None:
        self.executed_ddl.append(sql)
        self.conn.execute(sql, params)

    def create_table(self, table: TableState) -> None:
        cols_sql = ", ".join(c.to_ddl() for c in table.columns.values())
        self.execute(f'CREATE TABLE "{table.name}" ({cols_sql});')

    def drop_table(self, table_name: str) -> None:
        self.execute(f'DROP TABLE "{table_name}";')

    def add_column(self, table_name: str, column: ColumnDef) -> None:
        self.execute(f'ALTER TABLE "{table_name}" ADD COLUMN {column.to_ddl()};')


class Operation:
    """Mirrors `django.db.migrations.operations.base.Operation`."""

    def state_forwards(self, state: ProjectState) -> None:
        raise NotImplementedError

    def database_forwards(
        self, editor: MiniSchemaEditor, from_state: ProjectState, to_state: ProjectState
    ) -> None:
        raise NotImplementedError


@dataclass
class CreateTable(Operation):
    name: str
    columns: list[ColumnDef]

    def state_forwards(self, state: ProjectState) -> None:
        state.tables[self.name] = TableState(
            name=self.name,
            columns={c.name: copy.deepcopy(c) for c in self.columns},
        )

    def database_forwards(
        self, editor: MiniSchemaEditor, from_state: ProjectState, to_state: ProjectState
    ) -> None:
        editor.create_table(to_state.tables[self.name])


@dataclass
class AddColumn(Operation):
    table_name: str
    column: ColumnDef

    def state_forwards(self, state: ProjectState) -> None:
        state.tables[self.table_name].columns[self.column.name] = copy.deepcopy(
            self.column
        )

    def database_forwards(
        self, editor: MiniSchemaEditor, from_state: ProjectState, to_state: ProjectState
    ) -> None:
        editor.add_column(self.table_name, self.column)


@dataclass
class RunPython(Operation):
    """Mirrors `migrations.RunPython(code, reverse_code)`."""

    code: Callable[[sqlite3.Connection, ProjectState], None]

    def state_forwards(self, state: ProjectState) -> None:
        # Data migrations do not alter schema structure in ProjectState!
        pass

    def database_forwards(
        self, editor: MiniSchemaEditor, from_state: ProjectState, to_state: ProjectState
    ) -> None:
        self.code(editor.conn, from_state)


@dataclass
class Migration:
    app_label: str
    name: str
    dependencies: list[tuple[str, str]] = field(default_factory=list)
    operations: list[Operation] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str]:
        return (self.app_label, self.name)


class MigrationGraph:
    """
    Mirrors `django.db.migrations.graph.MigrationGraph`.
    Topologically orders migrations across apps and rejects circular dependencies.
    """

    def __init__(self) -> None:
        self.nodes: dict[tuple[str, str], Migration] = {}

    def add_migration(self, migration: Migration) -> None:
        self.nodes[migration.key] = migration

    def topological_plan(self) -> list[Migration]:
        in_degree: dict[tuple[str, str], int] = {k: 0 for k in self.nodes}
        dependents: dict[tuple[str, str], list[tuple[str, str]]] = {
            k: [] for k in self.nodes
        }

        for key, mig in self.nodes.items():
            for dep in mig.dependencies:
                if dep not in self.nodes:
                    raise KeyError(f"Missing migration dependency: {dep}")
                in_degree[key] += 1
                dependents[dep].append(key)

        queue = deque(sorted(k for k, deg in in_degree.items() if deg == 0))
        ordered: list[Migration] = []

        while queue:
            current = queue.popleft()
            ordered.append(self.nodes[current])
            for child in sorted(dependents[current]):
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    queue.append(child)

        if len(ordered) != len(self.nodes):
            raise ValueError("Circular dependency detected in MigrationGraph!")
        return ordered

    def build_project_state(self) -> ProjectState:
        """Reconstructs historical schema purely in RAM by replaying `state_forwards`."""
        state = ProjectState()
        for migration in self.topological_plan():
            for op in migration.operations:
                op.state_forwards(state)
        return state


class MiniAutodetector:
    """
    Mirrors `django.db.migrations.autodetector.MigrationAutodetector`.
    Diffs reconstructed `old_state` against `target_state` to generate Operations.
    """

    @staticmethod
    def diff(old_state: ProjectState, target_state: ProjectState) -> list[Operation]:
        ops: list[Operation] = []
        for table_name, target_table in target_state.tables.items():
            if table_name not in old_state.tables:
                ops.append(
                    CreateTable(
                        name=table_name,
                        columns=list(target_table.columns.values()),
                    )
                )
            else:
                old_cols = old_state.tables[table_name].columns
                for col_name, col_def in target_table.columns.items():
                    if col_name not in old_cols:
                        ops.append(AddColumn(table_name=table_name, column=col_def))
        return ops


class MiniExecutor:
    """Mirrors `django.db.migrations.executor.MigrationExecutor`."""

    def __init__(self, conn: sqlite3.Connection, graph: MigrationGraph) -> None:
        self.conn = conn
        self.graph = graph
        self._ensure_ledger_table()

    def _ensure_ledger_table(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS "django_migrations" (
                "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                "app" TEXT NOT NULL,
                "name" TEXT NOT NULL,
                UNIQUE("app", "name")
            );
            """
        )

    def applied_keys(self) -> set[tuple[str, str]]:
        rows = self.conn.execute('SELECT "app", "name" FROM "django_migrations"').fetchall()
        return {(r[0], r[1]) for r in rows}

    def migrate(self) -> list[tuple[str, str]]:
        applied = self.applied_keys()
        editor = MiniSchemaEditor(self.conn)
        state = ProjectState()
        newly_applied: list[tuple[str, str]] = []

        for mig in self.graph.topological_plan():
            if mig.key in applied:
                # Already in DB: advance in-memory ProjectState only!
                for op in mig.operations:
                    op.state_forwards(state)
                continue

            with self.conn:
                for op in mig.operations:
                    from_state = state.clone()
                    op.state_forwards(state)
                    op.database_forwards(editor, from_state, state)
                self.conn.execute(
                    'INSERT INTO "django_migrations" ("app", "name") VALUES (?, ?)',
                    mig.key,
                )
            newly_applied.append(mig.key)

        return newly_applied


if __name__ == "__main__":
    conn = sqlite3.connect(":memory:")
    graph = MigrationGraph()

    # 1. Initial migration (0001_initial)
    m1 = Migration(
        app_label="catalog",
        name="0001_initial",
        operations=[
            CreateTable(
                name="catalog_products",
                columns=[
                    ColumnDef("id", "INTEGER", primary_key=True),
                    ColumnDef("sku", "VARCHAR(32)"),
                    ColumnDef("price_cents", "INTEGER", default=0),
                ],
            )
        ],
    )
    graph.add_migration(m1)

    # 2. Simulate `makemigrations`: reconstruct state in RAM & diff against new model!
    reconstructed = graph.build_project_state()
    desired_state = ProjectState(
        tables={
            "catalog_products": TableState(
                name="catalog_products",
                columns={
                    "id": ColumnDef("id", "INTEGER", primary_key=True),
                    "sku": ColumnDef("sku", "VARCHAR(32)"),
                    "price_cents": ColumnDef("price_cents", "INTEGER", default=0),
                    "currency": ColumnDef("currency", "VARCHAR(3)", default="USD"),
                },
            )
        }
    )
    detected_ops = MiniAutodetector.diff(reconstructed, desired_state)
    assert len(detected_ops) == 1 and isinstance(detected_ops[0], AddColumn)
    print("[Ch07 Autodetector] Detected new operation:", detected_ops[0])

    # 3. Add 0002 schema migration + 0003 RunPython data migration and run executor
    m2 = Migration(
        app_label="catalog",
        name="0002_add_currency",
        dependencies=[("catalog", "0001_initial")],
        operations=detected_ops,
    )
    m3 = Migration(
        app_label="catalog",
        name="0003_seed_default_product",
        dependencies=[("catalog", "0002_add_currency")],
        operations=[
            RunPython(
                lambda db, st: db.execute(
                    'INSERT INTO "catalog_products" ("sku", "price_cents", "currency") VALUES (?, ?, ?)',
                    ("LAP-14", 199900, "usd"),
                )
            ),
            RunPython(
                lambda db, st: db.execute(
                    'UPDATE "catalog_products" SET "currency" = UPPER("currency")'
                )
            ),
        ],
    )
    graph.add_migration(m3)  # Added out-of-order intentionally to test topological sort!
    graph.add_migration(m2)

    executor = MiniExecutor(conn, graph)
    ran = executor.migrate()
    assert ran == [
        ("catalog", "0001_initial"),
        ("catalog", "0002_add_currency"),
        ("catalog", "0003_seed_default_product"),
    ]
    # Re-running migrate() is a no-op because all 3 are recorded in django_migrations!
    assert executor.migrate() == []

    row = conn.execute('SELECT "sku", "currency" FROM "catalog_products"').fetchone()
    assert row == ("LAP-14", "USD")
    print("[Ch07 MigrationEngine] Topological DAG execution, ledger tracking, and RunPython verified!")
