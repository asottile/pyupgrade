from __future__ import annotations

import ast
import functools
from collections.abc import Iterable

from tokenize_rt import NON_CODING_TOKENS
from tokenize_rt import Offset
from tokenize_rt import Token

from pyupgrade._ast_helpers import ast_to_offset
from pyupgrade._ast_helpers import has_starargs
from pyupgrade._ast_helpers import is_name_attr
from pyupgrade._ast_helpers import needs_parens_to_splat
from pyupgrade._data import register
from pyupgrade._data import State
from pyupgrade._data import TokenFunc
from pyupgrade._token_helpers import arg_str
from pyupgrade._token_helpers import find_call
from pyupgrade._token_helpers import is_close
from pyupgrade._token_helpers import is_open
from pyupgrade._token_helpers import parse_call_args
from pyupgrade._token_helpers import to_coding_token

# the iterable of `for x in ...` must be a disjunction
_NEEDS_PARENS_AS_ITER = (ast.IfExp, ast.Lambda)


def _has_walrus(nodes: list[ast.expr]) -> bool:
    # not allowed anywhere in the iterable of a comprehension
    return any(
        isinstance(n, ast.NamedExpr)
        for node in nodes
        for n in ast.walk(node)
    )


def _sole_arg(tokens: list[Token], j: int) -> tuple[int, int, int]:
    args, end = parse_call_args(tokens, j)
    # the ast has a single argument, but a generator expression or a lambda
    # may contain commas: `f(x for x, y in z)`
    return args[0][0], args[-1][1], end


def _end_of_elt(tokens: list[Token], i: int) -> int:
    depth = 0
    while (
            depth or
            not (
                tokens[i].matches(name='NAME', src='for') or
                tokens[i].matches(name='NAME', src='async')
            )
    ):
        if is_open(tokens[i]):
            depth += 1
        elif is_close(tokens[i]):
            depth -= 1
        i += 1
    while tokens[i - 1].name in NON_CODING_TOKENS:
        i -= 1
    return i


def _splat_genexp(i: int, j: int, tokens: list[Token], parens: bool) -> None:
    # chain.from_iterable(f(x) for x in y) => (*f(x) for x in y)
    elt_start = to_coding_token(tokens, j + 1)
    if parens:
        tokens.insert(_end_of_elt(tokens, elt_start), Token('OP', ')'))
        tokens.insert(elt_start, Token('CODE', '*('))
    else:
        tokens.insert(elt_start, Token('OP', '*'))
    del tokens[i:j]


def _fix_from_iterable(
        i: int,
        tokens: list[Token],
        *,
        arg: ast.expr,
        walrus: bool,
) -> None:
    j = find_call(tokens, i)
    if (
            isinstance(arg, ast.GeneratorExp) and
            tokens[j].offset == ast_to_offset(arg)
    ):
        # a bare generator expression shares the parentheses of the call
        if not isinstance(arg.elt, ast.Starred):
            _splat_genexp(i, j, tokens, needs_parens_to_splat(arg.elt))
            return
        parens = True  # pragma: >=3.15 cover
    else:
        parens = isinstance(arg, _NEEDS_PARENS_AS_ITER)

    if walrus:
        return

    start, stop, end = _sole_arg(tokens, j)
    src = arg_str(tokens, start, stop)
    if parens:
        src = f'({src})'
    tokens[i:end] = [Token('CODE', f'(*it for it in {src})')]


def _fix_chain_starred(i: int, tokens: list[Token], *, parens: bool) -> None:
    j = find_call(tokens, i)
    start, stop, end = _sole_arg(tokens, j)

    # remove the first `*`
    for k in range(start, stop):
        if tokens[k].matches(name='OP', src='*'):
            tokens[k] = tokens[k]._replace(src='')
            break
    else:
        raise AssertionError('did not find `*`?')

    src = arg_str(tokens, start, stop)
    if parens:
        src = f'({src})'
    tokens[i:end] = [Token('CODE', f'(*it for it in {src})')]


def _fix_chain_to_iter(i: int, tokens: list[Token]) -> None:
    j = find_call(tokens, i)
    start, stop, end = _sole_arg(tokens, j)
    src = f'iter({arg_str(tokens, start, stop)})'
    tokens[i:end] = [Token('CODE', src)]


def _fix_chain_multiple(i: int, tokens: list[Token]) -> None:
    j = find_call(tokens, i)
    args, end = parse_call_args(tokens, j)
    joined = ', '.join(arg_str(tokens, *arg) for arg in args)
    src = f'(*it for it in ({joined}))'
    tokens[i:end] = [Token('CODE', src)]


@register(ast.Call)
def visit_Call(
        state: State,
        node: ast.Call,
        parent: ast.AST,
) -> Iterable[tuple[Offset, TokenFunc]]:
    if (
            state.settings.min_version >= (3, 15) and
            isinstance(node.func, ast.Attribute) and
            node.func.attr == 'from_iterable' and
            is_name_attr(
                node.func.value,
                state.from_imports,
                ('itertools',),
                ('chain',),
            ) and
            not has_starargs(node) and
            len(node.args) == 1
    ):
        func = functools.partial(
            _fix_from_iterable,
            arg=node.args[0],
            walrus=_has_walrus(node.args),
        )
        yield ast_to_offset(node), func
    elif (
            state.settings.min_version >= (3, 15) and
            is_name_attr(
                node.func,
                state.from_imports,
                ('itertools',),
                ('chain',),
            ) and
            not node.keywords
    ):
        if len(node.args) == 1 and isinstance(node.args[0], ast.Starred):
            if not _has_walrus(node.args):
                parens = isinstance(node.args[0].value, _NEEDS_PARENS_AS_ITER)
                func = functools.partial(_fix_chain_starred, parens=parens)
                yield ast_to_offset(node), func
        elif len(node.args) == 1:
            yield ast_to_offset(node), _fix_chain_to_iter
        elif not _has_walrus(node.args):
            yield ast_to_offset(node), _fix_chain_multiple
