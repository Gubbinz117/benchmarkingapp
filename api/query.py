"""Turns OData query options into a Django queryset.

odata-query parses $filter and $orderby. Only a table's own columns and the functions below
get through: on its own, the parser would follow links to other tables, such as accounts.
"""

from dataclasses import dataclass

from django.db.models import functions, lookups
from odata_query import ast
from odata_query.django.django_q import AstToDjangoQVisitor
from odata_query.exceptions import ODataException
from odata_query.grammar import ODataLexer, ODataParser, parse_orderby
from odata_query.visitor import NodeTransformer

from .tables import Column, Table

# Not matchesPattern: some patterns take forever.
FUNCTIONS = {
    *("contains", "startswith", "endswith", "length", "indexof", "substring"),
    *("concat", "tolower", "toupper", "trim", "round", "floor", "ceiling"),
}
OPTIONS = {"$filter", "$orderby", "$select", "$top", "$skip", "$count", "$format"}


class QueryError(Exception):
    """Shown to whoever sent the query."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class OwnColumns(NodeTransformer):
    """Replaces the API's column names with the queryset's, and refuses anything else."""

    def __init__(self, table: Table):
        self.table = table

    def visit_Identifier(self, node):
        return ast.Identifier(column(self.table, node.full_name()).field)

    def visit_Attribute(self, node):
        raise QueryError("Paths with / aren't supported. Use this table's own columns.")

    visit_CollectionLambda = visit_Attribute

    def visit_Call(self, node):
        name = node.func.full_name()
        if name not in FUNCTIONS:
            raise QueryError(f"The function {name} isn't supported.", 501)
        return ast.Call(node.func, [self.visit(argument) for argument in node.args])


def comparison(operator: str):
    """A comparison that is always true or false, as in OData.

    SQL says "unknown" for a blank, so `ne 'x'` and `not` would leave out rows with blanks.
    """

    class Comparison(lookups.Lookup):
        lookup_name = "odata"

        def as_sql(self, compiler, connection):
            left, left_params = self.process_lhs(compiler, connection)
            right, right_params = self.process_rhs(compiler, connection)
            sql = f"(({left} {operator} {right}) IS TRUE)"
            return sql, [*left_params, *right_params]

    return Comparison


class Visitor(AstToDjangoQVisitor):
    comparisons = {
        ast.Eq: comparison("IS"),
        ast.NotEq: comparison("IS NOT"),
        ast.Lt: comparison("<"),
        ast.LtE: comparison("<="),
        ast.Gt: comparison(">"),
        ast.GtE: comparison(">="),
    }

    def visit_Compare(self, node):
        kind = self.comparisons.get(type(node.comparator))
        if not kind or isinstance(node.right, ast.Null):
            return super().visit_Compare(node)
        return kind(self.visit(node.left), self.visit(node.right))

    # Case-sensitive, as in OData and Power BI. SQLite's LIKE isn't.
    def djangofunc_contains(self, text, part):
        return lookups.GreaterThan(functions.StrIndex(self.visit(text), self.visit(part)), 0)

    def djangofunc_startswith(self, text, part):
        return lookups.Exact(functions.StrIndex(self.visit(text), self.visit(part)), 1)

    def djangofunc_endswith(self, text, part):
        text, part = self.visit(text), self.visit(part)
        start = functions.Length(text) - functions.Length(part) + 1
        return lookups.Exact(functions.Substr(text, start), part)


def column(table: Table, name: str) -> Column:
    if name not in table.by_name:
        raise QueryError(f"{table.name} has no column called {name}.")
    return table.by_name[name]


@dataclass(frozen=True)
class Query:
    """The options of one request, checked."""

    table: Table
    columns: list[Column]
    selected: bool
    filter: str
    orderby: str
    top: int | None
    skip: int
    count: bool

    @classmethod
    def read(cls, table: Table, options: dict[str, str]):
        for name in options:
            if name.startswith("$") and name not in OPTIONS:
                raise QueryError(f"{name} isn't supported.", 501)
        wanted = options.get("$select", "").strip()
        names = list(dict.fromkeys(part.strip() for part in wanted.split(",")))
        chosen = bool(wanted) and "*" not in names
        return cls(
            table=table,
            columns=[column(table, name) for name in names] if chosen else table.columns,
            selected=chosen,
            filter=options.get("$filter", "").strip(),
            orderby=options.get("$orderby", "").strip(),
            top=whole_number(options, "$top"),
            skip=whole_number(options, "$skip") or 0,
            count=flag(options, "$count"),
        )

    def matching(self, rows):
        """The rows that pass $filter."""
        if self.filter:
            rows = rows.filter(self._compile(rows, ODataParser().parse, ODataLexer().tokenize))
        return rows

    def ordered(self, rows):
        """In the order asked for, and then by key, so that pages never overlap."""
        order = []
        if self.orderby:
            order = self._compile(rows, parse_orderby, text=self.orderby)
        return rows.order_by(*order, *(self.table.by_name[name].field for name in self.table.key))

    def _compile(self, rows, parse, tokenize=lambda text: text, text=None):
        tree = parse(tokenize(text or self.filter))
        if tree is None:
            raise QueryError("The query isn't complete.")
        return Visitor(rows.model).visit(OwnColumns(self.table).visit(tree))


def whole_number(options, name: str) -> int | None:
    text = options.get(name)
    if text is None:
        return None
    if not (text.isascii() and text.isdigit() and len(text) < 16):
        raise QueryError(f"{name} must be a whole number, 0 or more.")
    return int(text)


def flag(options, name: str) -> bool:
    text = options.get(name, "false").lower()
    if text not in {"true", "false"}:
        raise QueryError(f"{name} must be true or false.")
    return text == "true"


__all__ = ["ODataException", "Query", "QueryError"]
