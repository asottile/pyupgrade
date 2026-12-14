from __future__ import annotations

import pytest
from tokenize_rt import src_to_tokens
from tokenize_rt import tokens_to_src

from pyupgrade._token_helpers import constant_fold_except_tuple
from pyupgrade._token_helpers import find_name
from pyupgrade._token_helpers import to_coding_token


@pytest.mark.parametrize(
    ('s', 'expected'),
    (
        (
            'try: ...\nexcept A, A: ...\n',
            'try: ...\nexcept A: ...\n',
        ),
        (
            'try: ...\nexcept A,: ...\n',
            'try: ...\nexcept A: ...\n',
        ),
        (
            'try: ...\nexcept (A), B: ...\n',
            'try: ...\nexcept (A), B: ...\n',
        ),
        (
            'try: ...\nexcept(A), B: ...\n',
            'try: ...\nexcept (A), B: ...\n',
        ),
    ),
)
def test_constant_fold_except_tuple_unparenthesized(s, expected):
    tokens = src_to_tokens(s)
    i = to_coding_token(tokens, find_name(tokens, 0, 'except') + 1)
    constant_fold_except_tuple(i, tokens)
    assert tokens_to_src(tokens) == expected
