"""Bounded intraprocedural graph construction over Tree-sitter statement nodes."""

from collections import defaultdict, deque
from hashlib import sha256

BLOCKS = {
    "block",
    "statement_block",
    "compound_statement",
    "statement_list",
    "declaration_list",
    "else_clause",
}
BRANCH = {"if_statement", "if_expression", "elif_clause"}
LOOPS = {
    "while_statement",
    "while_expression",
    "for_statement",
    "for_expression",
    "enhanced_for_statement",
    "for_in_statement",
}
STOP = {"return_statement", "return_expression", "throw_statement", "raise_statement"}
WRITES = {
    "assignment",
    "assignment_expression",
    "augmented_assignment",
    "variable_declarator",
    "init_declarator",
    "let_declaration",
    "assignment_statement",
    "short_var_declaration",
    "update_expression",
}
UNSUPPORTED = {
    "try_statement",
    "switch_statement",
    "switch_expression",
    "match_expression",
    "goto_statement",
    "do_statement",
    "match_statement",
    "yield_statement",
    "with_statement",
}


def identifiers(node, walk):
    return [item.text for item in walk(node) if item.type == "identifier"] if node else []


def graph(body, params, walk, ordered_nodes=None):
    nodes, edges = [], []

    def add(kind, expr):
        if len(nodes) >= 192:
            raise ValueError
        nodes.append((kind, expr))
        return len(nodes) - 1

    exit_id = add("exit", None)

    def visit(stmt, after, loop=None):
        if stmt is None or stmt.type in ("comment", "line_comment", "block_comment"):
            return after
        kind = stmt.type
        if kind in UNSUPPORTED:
            raise ValueError
        if kind in BLOCKS:
            for child in reversed(stmt.named_children):
                after = visit(child, after, loop)
            return after
        if (
            kind == "if_statement"
            and sum(
                1 for child in stmt.named_children if child.type in ("elif_clause", "else_clause")
            )
            > 1
        ):
            raise ValueError
        if kind == "expression_statement" and stmt.named_children:
            return visit(stmt.named_children[0], after, loop)
        if kind in BRANCH or kind in LOOPS:
            branch = kind in BRANCH
            condition = stmt.child_by_field_name("condition") or stmt.child_by_field_name("right")
            index = add("if" if branch else "loop", condition)
            yes = stmt.child_by_field_name("consequence" if branch else "body")
            alternative = stmt.child_by_field_name("alternative")
            if not yes or (not branch and alternative):
                raise ValueError
            target = index
            if not branch:
                target = visit(stmt.child_by_field_name("update"), index, loop)
            enter = visit(yes, after if branch else target, loop if branch else (target, after))
            leave = visit(alternative, after, loop)
            edges.extend([(index, "yes", enter), (index, "no", leave)])
            return visit(stmt.child_by_field_name("initializer"), index, loop)
        if kind in ("continue_statement", "break_statement"):
            if not loop:
                raise ValueError
            after = loop[int(kind == "break_statement")]
        if kind in STOP:
            after = exit_id
        index = add(
            "return" if kind.startswith("return") else kind if kind in STOP else "stmt", stmt
        )
        edges.append((index, "next", after))
        return index

    entry = visit(body, exit_id)
    links = defaultdict(list)
    for src, label, dst in edges:
        links[src].append((label, dst))
    # Number reachable statements by edge order. Ignore unreachable trailing code.
    order = [entry]
    ids = {entry: 0}
    for src in order:
        for _, dst in links[src]:
            if dst not in ids:
                ids[dst] = len(order)
                order.append(dst)
    control = [
        (ids[src], nodes[src][0], label, ids[dst]) for src in order for label, dst in links[src]
    ]
    writes, reads = {}, {}
    for src in order:
        expr = nodes[src][1]
        if expr and any(
            item.type in UNSUPPORTED
            or item.type
            in (
                "lambda",
                "lambda_expression",
                "function_definition",
                "function_declaration",
                "arrow_function",
            )
            for item in walk(expr)
        ):
            raise ValueError
        variables = identifiers(expr, walk)
        targets = [item for item in walk(expr) if item.type in WRITES] if expr else []
        if len(targets) > 1 or len(variables) > 64:
            raise ValueError
        if targets:
            op = targets[0]
            lhs = next(
                (
                    op.child_by_field_name(field)
                    for field in ("left", "name", "declarator", "pattern", "argument")
                    if op.child_by_field_name(field)
                ),
                None,
            )
            names = identifiers(lhs, walk)
            if len(names) == 1 and names[0] in variables:
                writes[src] = names[0]
                if op.type not in ("update_expression", "augmented_assignment") and not any(
                    c.type.endswith("=") and c.type != "=" for c in op.children
                ):
                    variables.remove(names[0])
        reads[src] = variables
    reaching = defaultdict(dict)
    reaching[entry] = {k: {v} for k, v in params.items()}
    queue = deque(order)
    visits = 0
    while queue:
        src = queue.popleft()
        visits += 1
        if visits > 4096:
            raise ValueError
        state = reaching[src].copy()
        if src in writes:
            state[writes[src]] = {str(ids[src])}
        for _, dst in links[src]:
            changed = False
            for name, defs in state.items():
                pool = reaching[dst].setdefault(name, set())
                if not defs <= pool:
                    pool.update(defs)
                    changed = True
            if changed:
                queue.append(dst)
    data = [
        (origin, ids[src], position)
        for src in order
        for position, name in enumerate(reads[src])
        for origin in sorted(reaching[src].get(name, ()))
    ]
    if ordered_nodes is not None:
        ordered_nodes.extend(nodes[i] for i in order)
    return control, data


def record(result, body, params, walk, path, line):
    if result["count"] >= 1024:
        result["skipped"] += 1
        return
    result["count"] += 1
    try:
        cfg, dfg = graph(body, params, walk)
    except (RecursionError, ValueError):
        result["skipped"] += 1
        return
    for label, edges in [("cfg", cfg), ("dfg", dfg)]:
        if len(edges) < 2 or (label == "cfg" and not any(edge[2] == "yes" for edge in edges)):
            continue
        key = sha256(repr(edges).encode()).hexdigest()
        result[label].setdefault(key, [path, line, len(edges)])
