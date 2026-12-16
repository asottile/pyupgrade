from __future__ import annotations

import sys
from textwrap import indent

import pytest

from pyupgrade._data import Settings
from pyupgrade._main import _fix_plugins


def test_noop_before_315():
    s = '''\
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from typing import LiteralString
'''
    assert _fix_plugins(s, settings=Settings(min_version=(3, 14))) == s


@pytest.mark.parametrize(
    's',
    (
        pytest.param(
            'from typing import TYPE_CHECKING\n'
            'if TYPE_CHECKING:\n'
            '    from typing import Protocol\n'
            'else:\n'
            '    Protocol = runtime_protocol()\n',
            id='with else',
        ),
        pytest.param(
            'from typing import TYPE_CHECKING\n'
            'if TYPE_CHECKING:\n'
            '    from typing import LiteralString\n'
            '    class SomeClass: pass\n',
            id='has other junk',
        ),
        pytest.param(
            'from typing import TYPE_CHECKING\n'
            'def f():\n'
            '    if TYPE_CHECKING:\n'
            '        from typing import LiteralString\n',
            id='not at module scope',
        ),
    ),
)
def test_noop(s):
    assert _fix_plugins(s, settings=Settings(min_version=(3, 15))) == s


@pytest.mark.parametrize(
    ('s', 'expected'),
    (
        pytest.param(
            'from typing import TYPE_CHECKING\n'
            'if TYPE_CHECKING:\n'
            '    from typing import LiteralString\n',

            'from typing import TYPE_CHECKING\n'
            'lazy from typing import LiteralString\n',

            id='simple case',
        ),
        pytest.param(
            'from typing_extensions import TYPE_CHECKING\n'
            'if TYPE_CHECKING:\n'
            '    from typing import LiteralString\n',

            'from typing import TYPE_CHECKING\n'
            'lazy from typing import LiteralString\n',

            id='via typing_extensions',
        ),
        pytest.param(
            'from typing import TYPE_CHECKING\n'
            'if TYPE_CHECKING:\n'
            '    import typing as T\n',

            'from typing import TYPE_CHECKING\n'
            'lazy import typing as T\n',

            id='import-import',
        ),
        pytest.param(
            'if False:\n'
            '    from typing import LiteralString\n',

            'lazy from typing import LiteralString\n',

            id='old-style type checking block',
        ),
    ),
)
def test_fix(s, expected):
    ret = _fix_plugins(s, settings=Settings(min_version=(3, 15)))
    assert ret == expected


@pytest.mark.skipif(sys.version_info < (3, 15), reason='py315+')
def test_already_lazy():  # pragma: >=3.15 cover
    s = '''\
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    lazy from typing import LiteralString
'''
    expected = '''\
from typing import TYPE_CHECKING
lazy from typing import LiteralString
'''
    ret = _fix_plugins(s, settings=Settings(min_version=(3, 15)))
    assert ret == expected


_TYPE_CHECKING_IMPORT = 'from typing import TYPE_CHECKING\n'
_PROTOCOL_FALLBACK = '''\
if TYPE_CHECKING:
    from typing import Protocol
else:
    Protocol = object
'''


def test_protocol_fallback():
    s = '''\
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from typing import Protocol
else:
    Protocol = object
'''
    expected = _TYPE_CHECKING_IMPORT + 'from typing import Protocol\n'
    assert _fix_plugins(s, settings=Settings(min_version=(3, 7))) == s
    assert _fix_plugins(
        s, settings=Settings(min_version=(3, 8), keep_runtime_typing=True),
    ) == s
    for version in ((3, 8), (3, 15)):
        settings = Settings(min_version=version)
        assert _fix_plugins(s, settings=settings) == expected
        assert _fix_plugins(expected, settings=settings) == expected

    s = '''\
import typing as t
from typing import TYPE_CHECKING
from typing import TYPE_CHECKING as TC

if t.TYPE_CHECKING:
    # The import keeps this comment.
    from typing import (
 Protocol as P,
    )
else:
    P = object

if TC: from typing import Protocol
else: Protocol = object
'''
    expected = '''\
import typing as t
from typing import TYPE_CHECKING
from typing import TYPE_CHECKING as TC

# The import keeps this comment.
from typing import (
 Protocol as P,
)

from typing import Protocol
'''
    for version in ((3, 8), (3, 15)):
        settings = Settings(min_version=version)
        ret = _fix_plugins(s, settings=settings)
        assert ret == expected
        assert _fix_plugins(ret, settings=settings) == ret

    backport = _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
        'from typing import', 'from typing_extensions import',
    )
    assert _fix_plugins(
        backport, settings=Settings(min_version=(3, 12)),
    ) == backport
    settings = Settings(min_version=(3, 13))
    ret = _fix_plugins(backport, settings=settings)
    assert ret == _TYPE_CHECKING_IMPORT + 'from typing import Protocol\n'
    assert _fix_plugins(ret, settings=settings) == ret


@pytest.mark.parametrize(
    's',
    (
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'Protocol = object', 'Protocol = object  # compatibility note',
            ),
            id='fallback comment',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'if TYPE_CHECKING:', 'if TYPE_CHECKING:  # explain the guard',
            ),
            id='guard comment',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'Protocol = object', 'other = object',
            ),
            id='different target',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'Protocol = object', 'Protocol = object; initialize_runtime()',
            ),
            id='extra statement',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'from typing import Protocol', 'from .typing import Protocol',
            ),
            id='relative import',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'import Protocol', 'import Protocol, Literal',
            ),
            id='mixed import',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'Protocol = object', 'Protocol = other = object',
            ),
            id='chained assignment',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + 'TYPE_CHECKING = True\n' +
            _PROTOCOL_FALLBACK,
            id='rebound guard',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + 'object = str\n' + _PROTOCOL_FALLBACK,
            id='rebound object',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(
                'if TYPE_CHECKING:', 'if TYPE_CHECKING and enabled:',
            ),
            id='compound guard',
        ),
        pytest.param(
            'typing = config\n' + _PROTOCOL_FALLBACK.replace(
                'if TYPE_CHECKING:', 'if typing.TYPE_CHECKING:',
            ),
            id='unrelated module',
        ),
        pytest.param(
            'def f():\n    from typing import TYPE_CHECKING\n' +
            _PROTOCOL_FALLBACK,
            id='guard import in a function',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT + 'def f():\n' +
            indent(_PROTOCOL_FALLBACK, '    '),
            id='nested block',
        ),
        pytest.param(
            _TYPE_CHECKING_IMPORT +
            'if supplied:\n    Protocol = supplied\nel' + _PROTOCOL_FALLBACK,
            id='elif fallback',
        ),
    ),
)
def test_protocol_fallback_noop(s):
    assert _fix_plugins(s, settings=Settings(min_version=(3, 8))) == s


@pytest.mark.parametrize(
    ('line', 'continued'),
    (
        (
            '    from typing import Protocol\n',
            '    \\\n    from typing import Protocol\n',
        ),
        (
            'if TYPE_CHECKING:\n',
            'if TYPE_CHECKING: \\\n',
        ),
        (
            'if TYPE_CHECKING:\n',
            'if \\\n    TYPE_CHECKING:\n',
        ),
        (
            '    from typing import Protocol\n',
            '    from typing import \\\n        Protocol  # keep this\n',
        ),
        (
            '    Protocol = object\n',
            '    Protocol = \\\n        object\n',
        ),
    ),
)
def test_protocol_fallback_escaped_newline(line, continued):
    s = _TYPE_CHECKING_IMPORT + _PROTOCOL_FALLBACK.replace(line, continued)
    settings = Settings(min_version=(3, 8))
    ret = _fix_plugins(s, settings=settings)
    compile(ret, '<output>', 'exec')
    assert ret == s


@pytest.mark.parametrize(
    'rebind',
    (
        'import config as TYPE_CHECKING\n',
        'from .typing import TYPE_CHECKING\n',
        'from typing import Any as TYPE_CHECKING\n',
        'from config import *\n',
        'from config import object\n',
        'if enabled:\n    from config import *\n',
        'if enabled:\n    import config as TYPE_CHECKING\n',
        'def TYPE_CHECKING(): pass\n',
        'try:\n    run()\nexcept Exception as TYPE_CHECKING:\n    pass\n',
        'match value:\n    case TYPE_CHECKING:\n        pass\n',
        'match value:\n    case [*TYPE_CHECKING]:\n        pass\n',
        'match value:\n    case {"key": _, **TYPE_CHECKING}:\n        pass\n',
    ),
)
def test_protocol_fallback_guard_rebinding(rebind):
    s = _TYPE_CHECKING_IMPORT + rebind + _PROTOCOL_FALLBACK
    assert _fix_plugins(s, settings=Settings(min_version=(3, 8))) == s


def test_protocol_fallback_qualified_guard_rebinding():
    s = (
        'import typing as t\n'
        't.TYPE_CHECKING = enabled\n' +
        _PROTOCOL_FALLBACK.replace('if TYPE_CHECKING:', 'if t.TYPE_CHECKING:')
    )
    assert _fix_plugins(s, settings=Settings(min_version=(3, 8))) == s
