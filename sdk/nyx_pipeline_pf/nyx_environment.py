# -*- coding: utf-8 -*-
########################################################################################################################

import typing

import pydantic

########################################################################################################################

import nyx_pipeline_pf.nyx_model as model

########################################################################################################################

EnvironmentName = typing.Annotated[str, pydantic.StringConstraints(pattern = r'^[A-Za-z_][A-Za-z0-9_]{0,127}$')]

RESERVED_NAMES = frozenset((
    'PATH', 'HOME', 'TMPDIR', 'TMP', 'TEMP', 'LANG', 'LANGUAGE', 'SHELL', 'ENV', 'BASH_ENV', 'IFS',
    'GCONV_PATH', 'LOCPATH', 'GLIBC_TUNABLES', 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
    'MKL_NUM_THREADS', 'NUMBA_NUM_THREADS', 'NUMEXPR_NUM_THREADS',
))

RESERVED_PREFIXES = ('LD_', 'DYLD_', 'PYTHON', 'BASH_', 'NYX_PIPELINE_')

########################################################################################################################

class EnvironmentBinding(model.Model):
    """Literal value configured in the workflow editor."""

    value: str = pydantic.Field(max_length = 65536, repr = False)

    ####################################################################################################################

    @pydantic.field_validator('value')
    @classmethod
    def validate_value(cls, value: str) -> str:
        """Reject values that cannot be passed to an operating-system process."""

        if '\x00' in value:
            raise ValueError('Environment values cannot contain NUL')

        return value

########################################################################################################################

def validate_environment(values: dict) -> dict:
    """Protect runtime-managed environment variables from overrides."""

    for name in values:

        if name in RESERVED_NAMES or name.startswith(RESERVED_PREFIXES):
            raise ValueError(f'Reserved environment variable: {name}')

    return values

########################################################################################################################

Environment = typing.Annotated[
    dict[EnvironmentName, EnvironmentBinding],
    pydantic.AfterValidator(validate_environment),
]

########################################################################################################################
