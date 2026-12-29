"""
Chapter 5.2: Building a Mini-ORM from Scratch with Python Metaclasses,
Descriptors, _meta Options, Manager Descriptors, and SQLite.

Demonstrates how Django's `ModelBase.__new__`, `DeferredAttribute` descriptors,
`Options` (`_meta`), and `ManagerDescriptor` (`Model.objects`) transform a
declarative Python class into a database-backed domain model.
"""
import copy
import sqlite3
from typing import Any


class Field:
    """
    Base data descriptor mimicking Django's Field + DeferredAttribute.
    - Class access (`Product.title`) returns the `Field` descriptor object itself.
    - Instance access (`laptop.title`) reads/writes `instance.__dict__[self.name]`.
    """

    sql_type: str = "TEXT"

    def __init__(
        self,
        *,
        primary_key: bool = False,
        default: Any = None,
        nullable: bool = False,
    ) -> None:
        self.primary_key = primary_key
        self.default = default
        self.nullable = nullable
        self.name: str = ""
        self.model: type | None = None

    def contribute_to_class(self, cls: type, name: str) -> None:
        """Mirrors Django's `Field.contribute_to_class(cls, name)` protocol."""
        self.name = name
        self.model = cls
        setattr(cls, name, self)

    def __get__(self, instance: Any, owner: type | None = None) -> Any:
        if instance is None:
            return self
        return instance.__dict__.get(self.name, self.default)

    def __set__(self, instance: Any, value: Any) -> None:
        if value is None and not self.nullable and not self.primary_key:
            raise ValueError(f"Field '{self.name}' cannot be None.")
        instance.__dict__[self.name] = self.to_python(value)

    def to_python(self, value: Any) -> Any:
        return value

    def column_ddl(self) -> str:
        parts = [f'"{self.name}"', self.sql_type]
        if self.primary_key:
            parts.append("PRIMARY KEY AUTOINCREMENT")
        elif not self.nullable:
            parts.append("NOT NULL")
        return " ".join(parts)


class IntegerField(Field):
    sql_type = "INTEGER"

    def to_python(self, value: Any) -> int | None:
        if value is None:
            return None
        return int(value)


class CharField(Field):
    def __init__(self, *, max_length: int = 255, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.max_length = max_length
        self.sql_type = f"VARCHAR({max_length})"

    def to_python(self, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value)
        if len(text) > self.max_length:
            raise ValueError(
                f"Field '{self.name}' exceeds max_length={self.max_length}."
            )
        return text


class Options:
    """
    Mirrors `django.db.models.options.Options` attached as `Model._meta`.
    Holds structural metadata extracted at class-creation time.
    """

    def __init__(
        self,
        *,
        model_name: str,
        db_table: str,
        fields: dict[str, Field],
        pk_field: Field | None,
        abstract: bool = False,
    ) -> None:
        self.model_name = model_name
        self.db_table = db_table
        self.fields = fields
        self.pk = pk_field
        self.abstract = abstract

    def get_field(self, field_name: str) -> Field:
        try:
            return self.fields[field_name]
        except KeyError as exc:
            raise KeyError(
                f"{self.model_name} has no field named '{field_name}'."
            ) from exc


class MiniManager:
    """Minimal manager mirroring `Model.objects` (`create`, `all`, `filter`)."""

    def __init__(self, model: type["MiniModel"]) -> None:
        self.model = model

    def all(self, conn: sqlite3.Connection) -> list["MiniModel"]:
        return self.filter(conn)

    def filter(self, conn: sqlite3.Connection, **criteria: Any) -> list["MiniModel"]:
        meta = self.model._meta
        columns = ", ".join(f'"{col}"' for col in meta.fields)
        sql = f'SELECT {columns} FROM "{meta.db_table}"'
        params: list[Any] = []

        if criteria:
            clauses = []
            for key, val in criteria.items():
                meta.get_field(key)  # Validate column name against _meta!
                clauses.append(f'"{key}" = ?')
                params.append(val)
            sql += " WHERE " + " AND ".join(clauses)

        cursor = conn.execute(sql, params)
        field_names = list(meta.fields.keys())
        return [
            self.model(**dict(zip(field_names, row, strict=True)))
            for row in cursor.fetchall()
        ]

    def create(self, conn: sqlite3.Connection, **kwargs: Any) -> "MiniModel":
        instance = self.model(**kwargs)
        instance.save(conn)
        return instance


class ManagerDescriptor:
    """
    Mirrors `django.db.models.manager.ManagerDescriptor`.
    Allows `Product.objects`, while blocking `product_instance.objects`!
    """

    def __init__(self, manager: MiniManager) -> None:
        self.manager = manager

    def __get__(self, instance: Any, owner: type) -> MiniManager:
        if instance is not None:
            raise AttributeError(
                f"Manager isn't accessible via {owner.__name__} instances."
            )
        return self.manager


MODEL_REGISTRY: dict[str, type["MiniModel"]] = {}


class ModelMeta(type):
    """
    Mirrors `django.db.models.base.ModelBase.__new__`.
    Executes once at import time when Python evaluates `class Product(MiniModel): ...`.
    """

    def __new__(
        mcs, name: str, bases: tuple[type, ...], namespace: dict[str, Any]
    ) -> type:
        # 1. Skip metaclass processing for the root `MiniModel` class itself
        parents = [b for b in bases if isinstance(b, ModelMeta)]
        if not parents:
            return super().__new__(mcs, name, bases, namespace)

        # 2. Extract optional inner `class Meta:` declaration
        meta_attr = namespace.pop("Meta", None)
        is_abstract = bool(getattr(meta_attr, "abstract", False))
        custom_table = getattr(meta_attr, "db_table", None)

        # 3. Inherit cloned fields from abstract parent models
        collected_fields: dict[str, Field] = {}
        for base in parents:
            base_meta: Options | None = getattr(base, "_meta", None)
            if base_meta and base_meta.abstract:
                for fname, fobj in base_meta.fields.items():
                    collected_fields[fname] = copy.deepcopy(fobj)

        # 4. Sweep declared Field descriptors out of the class namespace
        declared_fields = {
            k: v for k, v in list(namespace.items()) if isinstance(v, Field)
        }
        for fname in declared_fields:
            namespace.pop(fname)
        collected_fields.update(declared_fields)

        # 5. Auto-inject primary key `id` on concrete models if none was declared
        pk_field: Field | None = next(
            (f for f in collected_fields.values() if f.primary_key), None
        )
        if not is_abstract and pk_field is None:
            auto_id = IntegerField(primary_key=True, nullable=True)
            collected_fields = {"id": auto_id, **collected_fields}
            pk_field = auto_id

        # 6. Construct the class object via `type.__new__`
        new_cls = super().__new__(mcs, name, bases, namespace)

        # 7. Call `contribute_to_class` for every field (attaching descriptors)
        for fname, fobj in collected_fields.items():
            fobj.contribute_to_class(new_cls, fname)

        # 8. Attach `_meta` Options and (for concrete models) `objects` ManagerDescriptor
        db_table = custom_table or f"nexus_{name.lower()}"
        new_cls._meta = Options(
            model_name=name,
            db_table=db_table,
            fields=collected_fields,
            pk_field=pk_field,
            abstract=is_abstract,
        )

        if not is_abstract:
            new_cls.objects = ManagerDescriptor(MiniManager(new_cls))
            MODEL_REGISTRY[name] = new_cls

        return new_cls


class MiniModel(metaclass=ModelMeta):
    _meta: Options
    objects: Any

    def __init__(self, **kwargs: Any) -> None:
        for fname, field in self._meta.fields.items():
            if fname in kwargs:
                setattr(self, fname, kwargs.pop(fname))
            else:
                self.__dict__[fname] = field.default
        if kwargs:
            unknown = ", ".join(kwargs.keys())
            raise TypeError(f"Unexpected keyword arguments for {type(self).__name__}: {unknown}")

    @classmethod
    def create_table_sql(cls) -> str:
        if cls._meta.abstract:
            raise TypeError(f"Cannot generate CREATE TABLE for abstract model {cls.__name__}.")
        cols_ddl = ",\n    ".join(f.column_ddl() for f in cls._meta.fields.values())
        return f'CREATE TABLE "{cls._meta.db_table}" (\n    {cols_ddl}\n);'

    def save(self, conn: sqlite3.Connection) -> None:
        meta = self._meta
        pk_name = meta.pk.name
        pk_val = getattr(self, pk_name)

        if pk_val is None:
            insert_fields = [f for name, f in meta.fields.items() if name != pk_name]
            col_names = ", ".join(f'"{f.name}"' for f in insert_fields)
            placeholders = ", ".join("?" for _ in insert_fields)
            values = [getattr(self, f.name) for f in insert_fields]
            cursor = conn.execute(
                f'INSERT INTO "{meta.db_table}" ({col_names}) VALUES ({placeholders})',
                values,
            )
            setattr(self, pk_name, cursor.lastrowid)
        else:
            update_fields = [f for name, f in meta.fields.items() if name != pk_name]
            assignments = ", ".join(f'"{f.name}" = ?' for f in update_fields)
            values = [getattr(self, f.name) for f in update_fields] + [pk_val]
            conn.execute(
                f'UPDATE "{meta.db_table}" SET {assignments} WHERE "{pk_name}" = ?',
                values,
            )
        conn.commit()


# --- Example NexusStore Mini-ORM Models ---
class AuditedBase(MiniModel):
    created_by = CharField(max_length=64, default="system")

    class Meta:
        abstract = True


class CatalogItem(AuditedBase):
    sku = CharField(max_length=32)
    title = CharField(max_length=120)
    price_cents = IntegerField(default=0)

    class Meta:
        db_table = "mini_catalog_items"


if __name__ == "__main__":
    # 1. Verify abstract base model is NOT registered as a concrete table
    assert AuditedBase._meta.abstract is True
    assert "AuditedBase" not in MODEL_REGISTRY
    assert "CatalogItem" in MODEL_REGISTRY

    # 2. Inspect generated DDL from _meta
    ddl = CatalogItem.create_table_sql()
    print("--- Generated DDL ---")
    print(ddl)
    assert '"id" INTEGER PRIMARY KEY AUTOINCREMENT' in ddl
    assert '"created_by" VARCHAR(64) NOT NULL' in ddl

    # 3. Verify Descriptor behavior (class access vs instance access)
    assert isinstance(CatalogItem.price_cents, IntegerField)

    # 4. Execute against in-memory SQLite database
    conn = sqlite3.connect(":memory:")
    conn.execute(ddl)

    laptop = CatalogItem.objects.create(
        conn,
        sku="NX-LAP-14",
        title="NexusBook Pro 14",
        price_cents="199900",  # Coerced to int 199900 by IntegerField.__set__!
    )
    assert laptop.id == 1
    assert laptop.price_cents == 199900 and isinstance(laptop.price_cents, int)
    assert laptop.created_by == "system"

    # 5. Verify ManagerDescriptor blocks instance.objects access (just like Django!)
    try:
        _ = laptop.objects
        raise AssertionError("Expected AttributeError on instance.objects")
    except AttributeError as exc:
        print("\n[Verified ManagerDescriptor]:", exc)

    # 6. Query rows back into hydrated MiniModel instances
    fetched = CatalogItem.objects.filter(conn, sku="NX-LAP-14")
    assert len(fetched) == 1 and fetched[0].title == "NexusBook Pro 14"
    print(f"[Ch05 Mini-ORM] Hydrated row id={fetched[0].id}: {fetched[0].title} (${fetched[0].price_cents / 100:.2f})")
