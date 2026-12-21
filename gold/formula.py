"""The formula language of the Calculate block, e.g. `if(value > family_median, "Above", "Below")`.

Text is parsed here into a tree of plain lists, checked against the columns that reach the
block, and worked out by `evaluate()` on pandas columns. Nothing is ever run as Python or SQL:
only the operators and FUNCTIONS below exist, and a name can only be a column the block gets.

Types are "number", "text" and "flag" (true or false). Any value can be blank.
"""

import math
import re

NUMBER, TEXT, FLAG, BLANK = "number", "text", "flag", "blank"
MAX_LENGTH, MAX_DEPTH = 2000, 40


class FormulaError(Exception):
    """A problem with a formula, and where it is (counting from 1)."""

    def __init__(self, message: str, position: int = 0):
        where = f" (at character {position})" if position else ""
        super().__init__(message + where)
        self.position = position


# name: (argument types, result type). "any" takes anything; "same" is the type of the 2nd
# argument onwards; a trailing "..." repeats the last argument.
FUNCTIONS = {
    "if": (["flag", "any", "any"], "same"),
    "case": (["flag", "any", "..."], "same"),
    "blank_to": (["any", "any"], "same"),
    "is_blank": (["any"], FLAG),
    "round": ([NUMBER, NUMBER], NUMBER),
    "round_whole": ([NUMBER], NUMBER),
    "floor": ([NUMBER], NUMBER),
    "ceiling": ([NUMBER], NUMBER),
    "abs": ([NUMBER], NUMBER),
    "sqrt": ([NUMBER], NUMBER),
    "lowest": ([NUMBER, NUMBER, "..."], NUMBER),
    "highest": ([NUMBER, NUMBER, "..."], NUMBER),
    "number": ([TEXT], NUMBER),
    "text": (["any"], TEXT),
    "fixed": ([NUMBER, NUMBER], TEXT),
    "upper": ([TEXT], TEXT),
    "lower": ([TEXT], TEXT),
    "trim": ([TEXT], TEXT),
    "length": ([TEXT], NUMBER),
    "left": ([TEXT, NUMBER], TEXT),
    "right": ([TEXT, NUMBER], TEXT),
    "contains": ([TEXT, TEXT], FLAG),
    "starts_with": ([TEXT, TEXT], FLAG),
    "ends_with": ([TEXT, TEXT], FLAG),
    "replace": ([TEXT, TEXT, TEXT], TEXT),
    "first_year": ([TEXT], NUMBER),
}

HELP = {
    "if": "if(test, then, otherwise)",
    "case": "case(test, result, test, result, ..., otherwise)",
    "blank_to": "blank_to(value, used when blank)",
    "is_blank": "is_blank(value)",
    "round": "round(number, places)",
    "round_whole": "round_whole(number)",
    "floor": "floor(number)",
    "ceiling": "ceiling(number)",
    "abs": "abs(number)",
    "sqrt": "sqrt(number)",
    "lowest": "lowest(a, b, ...)",
    "highest": "highest(a, b, ...)",
    "number": "number(text)",
    "text": "text(value)",
    "fixed": "fixed(number, places): as text, such as 12.30",
    "upper": "upper(text)",
    "lower": "lower(text)",
    "trim": "trim(text)",
    "length": "length(text)",
    "left": "left(text, how many)",
    "right": "right(text, how many)",
    "contains": "contains(text, part)",
    "starts_with": "starts_with(text, start)",
    "ends_with": "ends_with(text, end)",
    "replace": "replace(text, find, put instead)",
    "first_year": "first_year(year): 2024 from 2024-25",
}

TOKEN = re.compile(
    r"""(?P<space>\s+)
      | (?P<number>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\.\d+)
      | (?P<text>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
      | (?P<bracketed>\[[^\]]+\])
      | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<operator><=|>=|!=|<>|==|[-+*/^&=<>(),])""",
    re.VERBOSE,
)
WORDS = {"and", "or", "not", "true", "false", "blank"}
COMPARE = {"=": "=", "==": "=", "!=": "!=", "<>": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">="}


def tokens(text: str) -> list[tuple[str, str, int]]:
    found, place = [], 0
    while place < len(text):
        match = TOKEN.match(text, place)
        if not match:
            raise FormulaError(f"Unexpected {text[place]!r}", place + 1)
        kind = match.lastgroup
        if kind != "space":
            found.append((kind, match.group(), place + 1))
        place = match.end()
    found.append(("end", "", len(text) + 1))
    return found


class Parser:
    """Turns tokens into a tree: ["number", 1.5], ["column", "value"], ["call", "if", [...]] ..."""

    def __init__(self, text: str):
        if len(text) > MAX_LENGTH:
            raise FormulaError(f"A formula can be at most {MAX_LENGTH} characters long.")
        self.items, self.place, self.depth = tokens(text), 0, 0

    def peek(self):
        return self.items[self.place]

    def take(self):
        item = self.items[self.place]
        self.place += 1
        return item

    def expect(self, value: str):
        kind, text, position = self.take()
        if text != value:
            shown = repr(text) if kind != "end" else "the end"
            raise FormulaError(f"Expected {value!r} but found {shown}", position)

    def parse(self):
        if self.peek()[0] == "end":
            raise FormulaError("The formula is empty.")
        tree = self.either()
        kind, text, position = self.peek()
        if kind != "end":
            raise FormulaError(f"Unexpected {text!r}", position)
        return tree

    def deeper(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormulaError("The formula is nested too deeply.", self.peek()[2])

    def either(self):
        left = self.both()
        while self.peek()[1].lower() == "or" and self.peek()[0] == "name":
            position = self.take()[2]
            left = ["or", left, self.both(), position]
        return left

    def both(self):
        left = self.negation()
        while self.peek()[1].lower() == "and" and self.peek()[0] == "name":
            position = self.take()[2]
            left = ["and", left, self.negation(), position]
        return left

    def negation(self):
        if self.peek()[1].lower() == "not" and self.peek()[0] == "name":
            position = self.take()[2]
            self.deeper()
            tree = ["not", self.negation(), position]
            self.depth -= 1
            return tree
        return self.comparison()

    def comparison(self):
        left = self.joined()
        if self.peek()[1] in COMPARE:
            _, text, position = self.take()
            left = ["compare", COMPARE[text], left, self.joined(), position]
        return left

    def joined(self):
        left = self.sum()
        while self.peek()[1] == "&":
            position = self.take()[2]
            left = ["join", left, self.sum(), position]
        return left

    def sum(self):
        left = self.product()
        while self.peek()[1] in ("+", "-"):
            _, text, position = self.take()
            left = ["arithmetic", text, left, self.product(), position]
        return left

    def product(self):
        left = self.sign()
        while self.peek()[1] in ("*", "/"):
            _, text, position = self.take()
            left = ["arithmetic", text, left, self.sign(), position]
        return left

    def sign(self):
        if self.peek()[1] in ("-", "+"):
            _, text, position = self.take()
            self.deeper()
            inner = self.sign()
            self.depth -= 1
            return inner if text == "+" else ["arithmetic", "-", ["number", 0.0], inner, position]
        return self.power()

    def power(self):
        base = self.atom()
        if self.peek()[1] == "^":
            position = self.take()[2]
            self.deeper()
            base = ["arithmetic", "^", base, self.sign(), position]
            self.depth -= 1
        return base

    def atom(self):
        kind, text, position = self.take()
        if kind == "number":
            return ["number", float(text)]
        if kind == "text":
            return ["text", re.sub(r"\\(.)", r"\1", text[1:-1])]
        if kind == "bracketed":
            return ["column", text[1:-1].strip(), position]
        if text == "(":
            self.deeper()
            inner = self.either()
            self.depth -= 1
            self.expect(")")
            return inner
        if kind == "name":
            word = text.lower()
            if word in ("true", "false"):
                return ["flag", word == "true"]
            if word == "blank":
                return ["blank"]
            if self.peek()[1] == "(":
                self.take()
                self.deeper()
                arguments = []
                if self.peek()[1] != ")":
                    arguments.append(self.either())
                    while self.peek()[1] == ",":
                        self.take()
                        arguments.append(self.either())
                self.expect(")")
                self.depth -= 1
                return ["call", word, arguments, position]
            return ["column", text, position]
        shown = repr(text) if kind != "end" else "the end"
        raise FormulaError(f"Unexpected {shown}", position)


def parse(text: str) -> list:
    return Parser(str(text)).parse()


def closest(name: str, choices) -> str:
    import difflib

    found = difflib.get_close_matches(name, list(choices), n=1, cutoff=0.6)
    return f" Did you mean {found[0]}?" if found else ""


def check(tree: list, columns: dict[str, str]) -> str:
    """The type the formula gives, or FormulaError. `columns` maps names to types."""

    def fits(have: str, want: str) -> bool:
        return want == "any" or have in (want, BLANK)

    def same(types: list[str], position: int) -> str:
        known = {kind for kind in types if kind != BLANK}
        if len(known) > 1:
            raise FormulaError(
                "The results must all be numbers, all text or all true/false", position
            )
        return known.pop() if known else BLANK

    def walk(node) -> str:
        match node[0]:
            case "number":
                return NUMBER
            case "text":
                return TEXT
            case "flag":
                return FLAG
            case "blank":
                return BLANK
            case "column":
                name, position = node[1], node[2]
                if name not in columns:
                    raise FormulaError(f"No column {name!r}.{closest(name, columns)}", position)
                return columns[name]
            case "and" | "or":
                for part in node[1:3]:
                    if not fits(walk(part), FLAG):
                        raise FormulaError(f"'{node[0]}' needs true/false on both sides", node[3])
                return FLAG
            case "not":
                if not fits(walk(node[1]), FLAG):
                    raise FormulaError("'not' needs true/false", node[2])
                return FLAG
            case "compare":
                left, right = walk(node[2]), walk(node[3])
                if BLANK not in (left, right) and left != right:
                    raise FormulaError(f"Can't compare {left} with {right}", node[4])
                return FLAG
            case "join":
                walk(node[1]), walk(node[2])
                return TEXT
            case "arithmetic":
                for part in node[2:4]:
                    if not fits(walk(part), NUMBER):
                        raise FormulaError(f"'{node[1]}' needs numbers on both sides", node[4])
                return NUMBER
            case "call":
                name, arguments, position = node[1], node[2], node[3]
                if name not in FUNCTIONS:
                    raise FormulaError(f"No function {name}().{closest(name, FUNCTIONS)}", position)
                wanted, result = FUNCTIONS[name]
                found = [walk(argument) for argument in arguments]
                repeats = wanted[-1] == "..."
                fixed = wanted[:-1] if repeats else wanted
                if len(found) < len(fixed) or (not repeats and len(found) > len(fixed)):
                    raise FormulaError(f"Use it as {HELP[name]}", position)
                for number, kind in enumerate(found):
                    want = fixed[min(number, len(fixed) - 1)] if repeats else fixed[number]
                    if name == "case":
                        want = "flag" if number % 2 == 0 and number < len(found) - 1 else "any"
                    if not fits(kind, want):
                        words = {FLAG: "true or false", NUMBER: "a number", TEXT: "text"}
                        raise FormulaError(
                            f"Argument {number + 1} of {name}() should be {words[want]}", position
                        )
                if result == "same":
                    if name == "case":
                        results = found[1::2] + ([found[-1]] if len(found) % 2 else [])
                    else:
                        results = found[1:] if name == "if" else found
                    return same(results, position)
                return result
        raise FormulaError("Unreadable formula")

    return walk(tree)


def columns_used(tree) -> set[str]:
    if not isinstance(tree, list):
        return set()
    if tree and tree[0] == "column":
        return {tree[1]}
    return set().union(*(columns_used(part) for part in tree if isinstance(part, list)))


def evaluate(tree: list, frame):
    """Work the formula out for every row of a pandas DataFrame. Returns a Series."""
    import numpy
    import pandas

    rows = len(frame)
    index = frame.index

    def constant(value, kind):
        dtype = {NUMBER: "float64", TEXT: "object", FLAG: "object"}.get(kind, "object")
        return pandas.Series([value] * rows, index=index, dtype=dtype)

    def as_number(series):
        return pandas.to_numeric(series, errors="coerce").astype("float64")

    def as_flag(series):
        # Blank counts as false in tests, as in a spreadsheet.
        return series.map(lambda item: bool(item) if item is not None and item == item else False)

    def blank(series):
        return series.isna() | series.map(lambda item: item == "")

    def text_of(series):
        def one(item):
            if item is None or item != item:
                return None
            if isinstance(item, (bool, numpy.bool_)):
                return "true" if item else "false"
            if isinstance(item, float):
                return f"{item:.15g}"
            return str(item)

        return series.map(one).astype("object")

    def texts(series):
        return series.astype("object").where(~series.isna(), None)

    def walk(node):
        match node[0]:
            case "number":
                return constant(node[1], NUMBER)
            case "text":
                return constant(node[1], TEXT)
            case "flag":
                return constant(node[1], FLAG)
            case "blank":
                return constant(None, BLANK)
            case "column":
                return frame[node[1]]
            case "and":
                return (as_flag(walk(node[1])) & as_flag(walk(node[2]))).astype("object")
            case "or":
                return (as_flag(walk(node[1])) | as_flag(walk(node[2]))).astype("object")
            case "not":
                return (~as_flag(walk(node[1])).astype(bool)).astype("object")
            case "compare":
                left, right = walk(node[2]), walk(node[3])
                missing = left.isna() | right.isna()
                operator = node[1]
                if operator in ("=", "!="):
                    equal = left.astype("object").eq(right.astype("object")) | (
                        left.isna() & right.isna()
                    )
                    return (equal if operator == "=" else ~equal).astype("object")
                with numpy.errstate(all="ignore"):
                    result = {
                        "<": lambda: left.where(~missing) < right.where(~missing),
                        "<=": lambda: left.where(~missing) <= right.where(~missing),
                        ">": lambda: left.where(~missing) > right.where(~missing),
                        ">=": lambda: left.where(~missing) >= right.where(~missing),
                    }[operator]()
                return result.where(~missing, False).astype("object")
            case "join":
                left, right = text_of(walk(node[1])), text_of(walk(node[2]))
                return left.fillna("") + right.fillna("")
            case "arithmetic":
                left, right = as_number(walk(node[2])), as_number(walk(node[3]))
                with numpy.errstate(all="ignore"):
                    match node[1]:
                        case "+":
                            result = left + right
                        case "-":
                            result = left - right
                        case "*":
                            result = left * right
                        case "/":
                            result = left / right.where(right != 0)
                        case "^":
                            result = left**right
                return result.where(numpy.isfinite(result))
            case "call":
                return call(node[1], [walk(argument) for argument in node[2]])
        raise FormulaError("Unreadable formula")

    def call(name, values):
        match name:
            case "if":
                test = as_flag(values[0]).astype(bool)
                return values[1].astype("object").where(test, values[2].astype("object"))
            case "case":
                result = values[-1].astype("object") if len(values) % 2 else constant(None, BLANK)
                for number in range(len(values) // 2 * 2 - 2, -1, -2):
                    test = as_flag(values[number]).astype(bool)
                    result = values[number + 1].astype("object").where(test, result)
                return result
            case "blank_to":
                return values[0].astype("object").where(~blank(values[0]), values[1])
            case "is_blank":
                return blank(values[0]).astype("object")
            case "round":
                places = as_number(values[1]).fillna(0).clip(-10, 10).astype(int)
                numbers = as_number(values[0])
                return pandas.Series(
                    [
                        None if item != item else round_half_up(item, int(place))
                        for item, place in zip(numbers, places, strict=True)
                    ],
                    index=index,
                    dtype="float64",
                )
            case "round_whole":
                return as_number(values[0]).map(
                    lambda item: item if item != item else round_half_up(item, 0)
                )
            case "floor":
                return numpy.floor(as_number(values[0]))
            case "ceiling":
                return numpy.ceil(as_number(values[0]))
            case "abs":
                return as_number(values[0]).abs()
            case "sqrt":
                numbers = as_number(values[0])
                return numpy.sqrt(numbers.where(numbers >= 0))
            case "lowest" | "highest":
                table = pandas.concat([as_number(value) for value in values], axis=1)
                return table.min(axis=1) if name == "lowest" else table.max(axis=1)
            case "number":
                cleaned = texts(values[0]).map(
                    lambda item: None if item is None else re.sub(r"[£,%\s]", "", str(item))
                )
                return pandas.to_numeric(cleaned, errors="coerce").astype("float64")
            case "text":
                return text_of(values[0])
            case "fixed":
                places = as_number(values[1]).fillna(0).clip(0, 10).astype(int)
                numbers = as_number(values[0])
                return pandas.Series(
                    [
                        None
                        if item != item
                        else f"{round_half_up(item, int(place)):.{int(place)}f}"
                        for item, place in zip(numbers, places, strict=True)
                    ],
                    index=index,
                    dtype="object",
                )
        text = text_of(values[0])
        match name:
            case "upper":
                return text.str.upper()
            case "lower":
                return text.str.lower()
            case "trim":
                return text.str.strip()
            case "length":
                return text.str.len().astype("float64")
            case "left" | "right":
                counts = as_number(values[1]).fillna(0).clip(0, 10_000).astype(int)
                return pandas.Series(
                    [
                        None
                        if item is None
                        else (item[:count] if name == "left" else item[len(item) - count :])
                        for item, count in zip(text, counts, strict=True)
                    ],
                    index=index,
                    dtype="object",
                )
            case "contains" | "starts_with" | "ends_with":
                parts = text_of(values[1])
                test = {
                    "contains": lambda whole, part: part in whole,
                    "starts_with": lambda whole, part: whole.startswith(part),
                    "ends_with": lambda whole, part: whole.endswith(part),
                }[name]
                return pandas.Series(
                    [
                        False if whole is None or part is None else test(whole, part)
                        for whole, part in zip(text, parts, strict=True)
                    ],
                    index=index,
                    dtype="object",
                )
            case "replace":
                finds, puts = text_of(values[1]), text_of(values[2])
                return pandas.Series(
                    [
                        None
                        if whole is None
                        else whole.replace(find or "", put or "")
                        if find
                        else whole
                        for whole, find, put in zip(text, finds, puts, strict=True)
                    ],
                    index=index,
                    dtype="object",
                )
            case "first_year":
                return pandas.to_numeric(
                    text.str.extract(r"((?:19|20)\d\d)", expand=False), errors="coerce"
                ).astype("float64")
        raise FormulaError(f"No function {name}()")

    result = walk(tree)
    if not isinstance(result, pandas.Series):
        result = constant(result, BLANK)
    return result


def round_half_up(number: float, places: int) -> float:
    """Round as people do (2.5 to 3), not to even as Python does."""
    scale = 10.0**places
    scaled = abs(number) * scale
    # A tiny allowance, so that 1.005 stored as 1.00499999 still goes up.
    rounded = math.floor(scaled + 0.5 + 1e-9 * max(1.0, scaled)) / scale
    return math.copysign(rounded, number)
