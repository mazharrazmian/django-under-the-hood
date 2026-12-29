"""
Chapter 9.2: Building a Django-Style Template Engine (Lexer, Recursive-Descent
AST Parser, Dotted Lookup, Filter Pipeline, Layered Context Stack, and Auto-Escaping)
from Scratch in Pure Python.
"""
from collections.abc import Callable
from dataclasses import dataclass
import html
import re
from typing import Any

TOKEN_RE = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.DOTALL)


class SafeString(str):
    """Mirrors `django.utils.safestring.SafeString` (skips auto-escaping)."""


def mark_safe(val: Any) -> SafeString:
    return val if isinstance(val, SafeString) else SafeString(str(val))


@dataclass(frozen=True)
class Token:
    kind: str  # "TEXT", "VAR", "BLOCK", "COMMENT"
    content: str


def tokenize(template_source: str) -> list[Token]:
    """Mirrors `django.template.base.Lexer.tokenize()`."""
    tokens: list[Token] = []
    for chunk in TOKEN_RE.split(template_source):
        if not chunk:
            continue
        if chunk.startswith("{{") and chunk.endswith("}}"):
            tokens.append(Token("VAR", chunk[2:-2].strip()))
        elif chunk.startswith("{%") and chunk.endswith("%}"):
            tokens.append(Token("BLOCK", chunk[2:-2].strip()))
        elif chunk.startswith("{#") and chunk.endswith("#}"):
            tokens.append(Token("COMMENT", chunk[2:-2].strip()))
        else:
            tokens.append(Token("TEXT", chunk))
    return tokens


class MiniContext:
    """
    Mirrors `django.template.Context`: a push/pop stack of dictionaries so
    inner `{% for %}` loop variables never overwrite outer context variables.
    """

    def __init__(self, initial: dict[str, Any] | None = None, autoescape: bool = True) -> None:
        self.dicts: list[dict[str, Any]] = [dict(initial or {})]
        self.autoescape = autoescape

    def push(self, layer: dict[str, Any] | None = None) -> None:
        self.dicts.append(dict(layer or {}))

    def pop(self) -> dict[str, Any]:
        if len(self.dicts) <= 1:
            raise RuntimeError("Cannot pop the base context layer.")
        return self.dicts.pop()

    def __getitem__(self, key: str) -> Any:
        for layer in reversed(self.dicts):
            if key in layer:
                return layer[key]
        raise KeyError(key)


def resolve_dotted_path(context: MiniContext, path: str) -> Any:
    """
    Mirrors DTL's unified dotted lookup (`product.price_cents`):
    1. Dictionary lookup (`current[bit]`)
    2. Attribute lookup (`getattr(current, bit)`) + zero-arg callable invocation
    3. List/tuple integer index (`current[int(bit)]`)
    """
    bits = path.split(".")
    try:
        current: Any = context[bits[0]]
    except KeyError:
        return ""

    for bit in bits[1:]:
        if isinstance(current, dict) and bit in current:
            current = current[bit]
        elif hasattr(current, bit):
            attr = getattr(current, bit)
            current = attr() if callable(attr) else attr
        elif isinstance(current, (list, tuple)) and bit.isdigit():
            idx = int(bit)
            current = current[idx] if idx < len(current) else ""
        else:
            return ""
    return current


FILTERS: dict[str, Callable[[Any], Any]] = {
    "upper": lambda v: str(v).upper(),
    "lower": lambda v: str(v).lower(),
    "money": lambda cents: f"${int(cents) / 100:,.2f}" if cents != "" else "$0.00",
    "safe": mark_safe,
}


class Node:
    def render(self, context: MiniContext) -> str:
        raise NotImplementedError


class NodeList(Node):
    def __init__(self, nodes: list[Node]) -> None:
        self.nodes = nodes

    def render(self, context: MiniContext) -> str:
        return "".join(node.render(context) for node in self.nodes)


class TextNode(Node):
    def __init__(self, text: str) -> None:
        self.text = text

    def render(self, context: MiniContext) -> str:
        return self.text


class VariableNode(Node):
    """Evaluates `{{ expr|filter1|filter2 }}` and applies HTML auto-escaping."""

    def __init__(self, raw_expr: str) -> None:
        parts = [p.strip() for p in raw_expr.split("|")]
        self.var_path = parts[0]
        self.filter_names = parts[1:]

    def render(self, context: MiniContext) -> str:
        val = resolve_dotted_path(context, self.var_path)
        for fname in self.filter_names:
            val = FILTERS[fname](val)

        if val is None:
            return ""
        if context.autoescape and not isinstance(val, SafeString):
            return html.escape(str(val))
        return str(val)


class IfNode(Node):
    def __init__(
        self, condition_path: str, negated: bool, true_branch: NodeList, false_branch: NodeList
    ) -> None:
        self.condition_path = condition_path
        self.negated = negated
        self.true_branch = true_branch
        self.false_branch = false_branch

    def render(self, context: MiniContext) -> str:
        truthy = bool(resolve_dotted_path(context, self.condition_path))
        if self.negated:
            truthy = not truthy
        return (
            self.true_branch.render(context)
            if truthy
            else self.false_branch.render(context)
        )


class ForNode(Node):
    def __init__(self, loop_var: str, iterable_path: str, body: NodeList) -> None:
        self.loop_var = loop_var
        self.iterable_path = iterable_path
        self.body = body

    def render(self, context: MiniContext) -> str:
        items = resolve_dotted_path(context, self.iterable_path)
        if not items:
            return ""
        chunks: list[str] = []
        context.push()
        try:
            for idx, item in enumerate(items, start=1):
                context.dicts[-1][self.loop_var] = item
                context.dicts[-1]["forloop"] = {"counter": idx}
                chunks.append(self.body.render(context))
        finally:
            context.pop()
        return "".join(chunks)


class MiniParser:
    """Recursive-descent parser compiling a Token stream into an AST `NodeList`."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def parse(self, stop_tags: tuple[str, ...] = ()) -> tuple[NodeList, str | None]:
        nodes: list[Node] = []
        while self.pos < len(self.tokens):
            tok = self.tokens[self.pos]
            self.pos += 1

            if tok.kind == "COMMENT":
                continue
            if tok.kind == "TEXT":
                nodes.append(TextNode(tok.content))
            elif tok.kind == "VAR":
                nodes.append(VariableNode(tok.content))
            elif tok.kind == "BLOCK":
                words = tok.content.split()
                tag_name = words[0]
                if tag_name in stop_tags:
                    return NodeList(nodes), tag_name
                if tag_name == "if":
                    negated = words[1] == "not"
                    cond_path = words[2] if negated else words[1]
                    true_branch, end_tok = self.parse(("else", "endif"))
                    if end_tok == "else":
                        false_branch, _ = self.parse(("endif",))
                    else:
                        false_branch = NodeList([])
                    nodes.append(IfNode(cond_path, negated, true_branch, false_branch))
                elif tag_name == "for":
                    # Syntax: {% for item in items %}
                    loop_var, _, iterable_path = words[1], words[2], words[3]
                    body, _ = self.parse(("endfor",))
                    nodes.append(ForNode(loop_var, iterable_path, body))
                else:
                    raise SyntaxError(f"Unknown template tag: {tag_name}")

        if stop_tags:
            raise SyntaxError(f"Unclosed block; expected one of {stop_tags}")
        return NodeList(nodes), None


class MiniTemplate:
    """Compiled, reusable template AST."""

    def __init__(self, source: str) -> None:
        tokens = tokenize(source)
        self.nodelist, _ = MiniParser(tokens).parse()

    def render(self, context_dict: dict[str, Any] | None = None) -> str:
        return self.nodelist.render(MiniContext(context_dict))


if __name__ == "__main__":
    tpl = MiniTemplate(
        "{# Storefront receipt snippet #}"
        "<h1>{{ store_name|upper }}</h1>"
        "{% if items %}"
        "<ul>"
        "{% for item in items %}"
        "<li>#{{ forloop.counter }} {{ item.title }}: {{ item.price_cents|money }}</li>"
        "{% endfor %}"
        "</ul>"
        "{% else %}<p>Empty</p>{% endif %}"
        "Note: {{ untrusted_note }} | Badge: {{ trusted_badge|safe }}"
    )

    rendered = tpl.render(
        {
            "store_name": "NexusStore",
            "item": "OUTER_SCOPE_PRESERVED",
            "items": [
                {"title": "Laptop <Pro>", "price_cents": 199900},
                {"title": "USB4 Dock", "price_cents": 29900},
            ],
            "untrusted_note": "<script>evil()</script>",
            "trusted_badge": "<strong>Verified</strong>",
        }
    )
    assert "<h1>NEXUSSTORE</h1>" in rendered
    assert "Laptop &lt;Pro&gt;: $1,999.00" in rendered
    assert "&lt;script&gt;evil()&lt;/script&gt;" in rendered
    assert "<strong>Verified</strong>" in rendered
    print("[Ch09 TemplateEngine] Lexer, AST Parser, Context Stack, Filters, and Auto-Escape verified!")
