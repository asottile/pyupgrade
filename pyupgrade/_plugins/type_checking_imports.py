from __future__ import annotations

import ast
from collections.abc import Iterable

from tokenize_rt import Offset
from tokenize_rt import Token
from tokenize_rt import UNIMPORTANT_WS

from pyupgrade._ast_helpers import ast_to_offset
from pyupgrade._ast_helpers import is_name_attr
from pyupgrade._data import register
from pyupgrade._data import State
from pyupgrade._data import TokenFunc
from pyupgrade._plugins.imports import _for_version
from pyupgrade._token_helpers import Block
from pyupgrade._token_helpers import find_end
from pyupgrade._token_helpers import to_coding_token


_TYPING_MODULES = ('typing', 'typing_extensions')
_OBJECT_FALLBACK_MIN_VERSION = {
    'Protocol': (3, 8),
}


def _to_lazy_imports(i: int, tokens: list[Token]) -> None:
    block = Block.find(tokens, i)

    to_insert = []
    i = block.block
    while i < block.end:
        token = tokens[i]
        if token.matches(name='NAME', src='lazy'):  # pragma: >=3.15 cover
            i = find_end(tokens, i)
        elif (
                token.matches(name='NAME', src='from') or
                token.matches(name='NAME', src='import')
        ):
            to_insert.append(i)
            i = find_end(tokens, i)
        else:
            i += 1

    block.dedent(tokens)
    for i in reversed(to_insert):
        tokens.insert(i, Token(name='CODE', src='lazy '))
    del tokens[block.start:block.block]


def _has_object_fallback(node: ast.If, state: State) -> bool:
    if len(node.body) != 1 or len(node.orelse) != 1:
        return False

    stmt, = node.body
    fallback, = node.orelse
    if not (
            isinstance(stmt, ast.ImportFrom) and
            stmt.level == 0 and
            stmt.module in _TYPING_MODULES and
            not getattr(stmt, 'is_lazy', False) and
            len(stmt.names) == 1 and
            isinstance(fallback, ast.Assign) and
            len(fallback.targets) == 1 and
            isinstance(fallback.value, ast.Name) and
            fallback.value.id == 'object'
    ):
        return False

    imported, = stmt.names
    target, = fallback.targets
    minimum = _OBJECT_FALLBACK_MIN_VERSION.get(imported.name)
    if (
            minimum is None or
            state.settings.min_version < minimum or
            not isinstance(target, ast.Name) or
            target.id != (imported.asname or imported.name)
    ):
        return False

    if stmt.module == 'typing':
        return True

    # Import callbacks run before the enclosing if's callback.
    _, exact, _ = _for_version(
        state.settings.min_version, keep_mock=state.settings.keep_mock,
    )
    return exact.get(('typing_extensions', imported.name)) == 'typing'


def _bound_name(alias: ast.alias) -> str:
    return alias.asname or alias.name.partition('.')[0]


def _may_rebind(node: ast.AST, names: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in names and not isinstance(node.ctx, ast.Load)
    elif isinstance(node, ast.Attribute):
        return (
            node.attr == 'TYPE_CHECKING' and
            isinstance(node.value, ast.Name) and node.value.id in names and
            not isinstance(node.ctx, ast.Load)
        )
    elif isinstance(node, ast.alias):
        return _bound_name(node) in names or node.name == '*'
    elif isinstance(
            node, (
                ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef,
                ast.ExceptHandler, ast.MatchAs, ast.MatchStar,
            ),
    ):
        return node.name in names
    elif isinstance(node, ast.MatchMapping):
        return node.rest in names
    else:
        return False


def _has_type_checking_import(node: ast.If, module: ast.Module) -> bool:
    test = node.test
    if isinstance(test, ast.Name):
        name = test.id
        qualified = False
    elif (
            isinstance(test, ast.Attribute) and
            test.attr == 'TYPE_CHECKING' and
            isinstance(test.value, ast.Name)
    ):
        name = test.value.id
        qualified = True
    else:
        return False

    # Resolve an earlier module-level import and be conservative about writes.
    imported = False
    names = {name, 'object'}
    for stmt in module.body[:module.body.index(node)]:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for alias in stmt.names:
                bound = _bound_name(alias)
                if bound == 'object' or alias.name == '*':
                    return False
                elif bound == name:
                    if isinstance(stmt, ast.Import):
                        imported = qualified and alias.name in _TYPING_MODULES
                    else:
                        imported = (
                            not qualified and stmt.level == 0 and
                            stmt.module in _TYPING_MODULES and
                            alias.name == 'TYPE_CHECKING'
                        )
        elif any(_may_rebind(child, names) for child in ast.walk(stmt)):
            return False
    return imported


def _lift_typing_import(i: int, tokens: list[Token]) -> None:
    if_block = Block.find(tokens, i)
    i = to_coding_token(tokens, if_block.end)
    else_block = Block.find(tokens, i, trim_end=True)
    # Lifting across an explicit continuation can make the indentation invalid.
    if any(
            token.name == 'ESCAPED_NL'
            for token in tokens[if_block.start:else_block.end]
    ):
        return

    removed = (
        tokens[if_block.start:if_block.block] +
        tokens[if_block.end:else_block.end]
    )
    if any(token.name == 'COMMENT' for token in removed):
        return

    if not if_block.line:
        body = tokens[if_block.block:if_block.end]
        indent = next(token.src for token in body if token.name == 'INDENT')
        # Continuation lines can have less indentation than the suite.
        for j in range(if_block.block, if_block.end):
            token = tokens[j]
            if (
                    tokens[j - 1].name in {'NL', 'NEWLINE', 'DEDENT'} and
                    token.name in {'INDENT', UNIMPORTANT_WS}
            ):
                tokens[j] = token._replace(src=token.src.removeprefix(indent))

    del tokens[if_block.end:else_block.end]
    del tokens[if_block.start:if_block.block]


@register(ast.If)
def visit_If(
        state: State,
        node: ast.If,
        parent: ast.AST,
) -> Iterable[tuple[Offset, TokenFunc]]:
    if node.col_offset != 0:
        return

    if (
            isinstance(parent, ast.Module) and
            not state.settings.keep_runtime_typing and
            _has_object_fallback(node, state) and
            _has_type_checking_import(node, parent)
    ):
        yield ast_to_offset(node), _lift_typing_import
    elif (
            state.settings.min_version >= (3, 15) and
            not node.orelse and
            (
                (
                    isinstance(node.test, ast.Constant) and
                    not node.test.value
                ) or
                is_name_attr(
                    node.test,
                    state.from_imports,
                    _TYPING_MODULES,
                    {'TYPE_CHECKING'},
                )
            ) and
            all(
                isinstance(child, (ast.ImportFrom, ast.Import))
                for child in node.body
            )
    ):
        yield ast_to_offset(node), _to_lazy_imports
