from __future__ import annotations

import sys

import pytest

from pyupgrade._data import Settings
from pyupgrade._main import _fix_plugins


def test_noop_before_315():
    s = 'itertools.chain.from_iterable(x)'
    assert _fix_plugins(s, settings=Settings(min_version=(3, 14))) == s


@pytest.mark.parametrize(
    's',
    (
        pytest.param(
            'itertools.chain.from_iterable(it=x)',
            id='from_iterable named argument',
        ),
        pytest.param(
            'itertools.chain.from_iterable(*x)',
            id='from_iterable starred argument',
        ),
        pytest.param(
            'itertools.chain(it=x)',
            id='chain named argument',
        ),
        pytest.param(
            'itertools.chain.from_iterable(x := y)',
            id='from_iterable, assignment expression',
        ),
        pytest.param(
            'itertools.chain.from_iterable(f(x := y))',
            id='from_iterable, nested assignment expression',
        ),
        pytest.param(
            'itertools.chain.from_iterable((x := y for y in z))',
            id='from_iterable, parenthesized genexp, assignment expression',
        ),
        pytest.param(
            'itertools.chain(*(x := y))',
            id='chain, starred assignment expression',
        ),
        pytest.param(
            'itertools.chain(a, x := y)',
            id='chain, multiple arguments, assignment expression',
        ),
    ),
)
def test_noop(s):
    assert _fix_plugins(s, settings=Settings(min_version=(3, 15))) == s


@pytest.mark.parametrize(
    ('s', 'expected'),
    (
        pytest.param(
            'itertools.chain.from_iterable(x)',
            '(*it for it in x)',
            id='from_iterable',
        ),
        pytest.param(
            'itertools.chain(*x)',
            '(*it for it in x)',
            id='chain, one star arg',
        ),
        pytest.param(
            'itertools.chain( *x )',
            '(*it for it in x)',
            id='chain star with whitespace',
        ),
        pytest.param(
            'itertools.chain(*x, *y)',
            '(*it for it in (*x, *y))',
            id='chain, multiple starred',
        ),
        pytest.param(
            'itertools.chain(a, b, c)',
            '(*it for it in (a, b, c))',
            id='chain, multiple arguments',
        ),
        pytest.param(
            'from itertools import chain\n'
            'chain.from_iterable(x)\n',

            'from itertools import chain\n'
            '(*it for it in x)\n',

            id='from import',
        ),
        pytest.param(
            'itertools.chain(x)\n',
            'iter(x)\n',
            id='single arg to iter',
        ),
        pytest.param(
            'itertools.chain(\n'
            '    x,\n'
            '    # comment\n'
            ')\n',

            'iter(x)\n',

            id='comment after single arg',
        ),
        pytest.param(
            'itertools.chain.from_iterable(f(x) for x in y)',
            '(*f(x) for x in y)',
            id='from_iterable, generator expression',
        ),
        pytest.param(
            'itertools.chain.from_iterable(f(x, y) for x, y in z)',
            '(*f(x, y) for x, y in z)',
            id='from_iterable, generator expression with tuple target',
        ),
        pytest.param(
            'itertools.chain.from_iterable(\n'
            '    # comment\n'
            '    f(x)\n'
            '    for x in y\n'
            ')\n',

            '(\n'
            '    # comment\n'
            '    *f(x)\n'
            '    for x in y\n'
            ')\n',

            id='from_iterable, multi-line generator expression',
        ),
        pytest.param(
            'itertools.chain.from_iterable(x or y for x in z)',
            '(*(x or y) for x in z)',
            id='from_iterable, generator expression, boolean element',
        ),
        pytest.param(
            'itertools.chain.from_iterable(\n'
            '    [x] if c else []  # comment\n'
            '    async for x in y\n'
            ')\n',

            '(\n'
            '    *([x] if c else [])  # comment\n'
            '    async for x in y\n'
            ')\n',

            id='from_iterable, async generator expression, conditional',
        ),
        pytest.param(
            'itertools.chain.from_iterable(not x for x in y)',
            '(*(not x) for x in y)',
            id='from_iterable, generator expression, not element',
        ),
        pytest.param(
            'itertools.chain.from_iterable((f(x) for x in y))',
            '(*it for it in (f(x) for x in y))',
            id='from_iterable, parenthesized generator expression',
        ),
        pytest.param(
            'itertools.chain.from_iterable(x if c else y)',
            '(*it for it in (x if c else y))',
            id='from_iterable, conditional expression',
        ),
        pytest.param(
            'itertools.chain.from_iterable(x := y for y in z)',
            '(*(x := y) for y in z)',
            id='from_iterable, generator expression, assignment expression',
        ),
        pytest.param(
            'itertools.chain(*x if c else y)',
            '(*it for it in (x if c else y))',
            id='chain, starred conditional expression',
        ),
        pytest.param(
            'itertools.chain(f(x, y) for x, y in z)',
            'iter(f(x, y) for x, y in z)',
            id='chain, generator expression with tuple target',
        ),
    ),
)
def test_fix(s, expected):
    ret = _fix_plugins(s, settings=Settings(min_version=(3, 15)))
    assert ret == expected


@pytest.mark.skipif(sys.version_info < (3, 15), reason='py315+')
def test_fix_starred_generator_expression():  # pragma: >=3.15 cover
    s = 'itertools.chain.from_iterable(*x for x in y)'
    expected = '(*it for it in (*x for x in y))'
    ret = _fix_plugins(s, settings=Settings(min_version=(3, 15)))
    assert ret == expected
