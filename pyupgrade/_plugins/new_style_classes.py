from __future__ import annotations

import ast
import functools
from collections.abc import Iterable

from tokenize_rt import NON_CODING_TOKENS
from tokenize_rt import Offset
from tokenize_rt import Token

from pyupgrade._ast_helpers import ast_to_offset
from pyupgrade._data import register
from pyupgrade._data import State
from pyupgrade._data import TokenFunc
from pyupgrade._token_helpers import delete_argument
from pyupgrade._token_helpers import parse_call_args
from pyupgrade._token_helpers import remove_base_class


def _remove_type_object_bases(
        i: int,
        tokens: list[Token],
        *,
        idxs: tuple[int, ...],
) -> None:
    args, end = parse_call_args(tokens, i)
    if len(args) == len(idxs):
        del tokens[i + 1:end - 1]
    else:
        if len(args) - len(idxs) == 1 and tokens[args[-1][1]].src != ',':
            j = args[-1][1] - 1
            while tokens[j].name in NON_CODING_TOKENS:
                j -= 1
            tokens.insert(j + 1, Token('OP', ','))
            args[-1] = (args[-1][0], j + 1)
        for idx in reversed(idxs):
            delete_argument(idx, tokens, args)


@register(ast.ClassDef)
def visit_ClassDef(
        state: State,
        node: ast.ClassDef,
        parent: ast.AST,
) -> Iterable[tuple[Offset, TokenFunc]]:
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id == 'object':
            yield ast_to_offset(base), remove_base_class


@register(ast.Call)
def visit_Call(
        state: State,
        node: ast.Call,
        parent: ast.AST,
) -> Iterable[tuple[Offset, TokenFunc]]:
    if (
            isinstance(node.func, ast.Name) and
            node.func.id == 'type' and
            len(node.args) == 3 and
            not any(isinstance(a, ast.Starred) for a in node.args) and
            isinstance(node.args[1], ast.Tuple)
    ):
        idxs = tuple(
            i for i, elt in enumerate(node.args[1].elts)
            if isinstance(elt, ast.Name) and elt.id == 'object'
        )
        if idxs:
            func = functools.partial(_remove_type_object_bases, idxs=idxs)
            yield ast_to_offset(node.args[1]), func
