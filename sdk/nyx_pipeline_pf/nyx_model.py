# -*- coding: utf-8 -*-
########################################################################################################################

import typing

import pydantic

########################################################################################################################

Identifier = typing.Annotated[str, pydantic.StringConstraints(pattern = r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$')]

########################################################################################################################

class Model(pydantic.BaseModel):
    """Strict, versioned public JSON contract."""

    model_config = pydantic.ConfigDict(extra = 'forbid', allow_inf_nan = False, hide_input_in_errors = True)

########################################################################################################################
