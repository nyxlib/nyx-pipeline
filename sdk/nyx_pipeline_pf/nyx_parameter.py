# -*- coding: utf-8 -*-
########################################################################################################################

import math
import typing

import pydantic

########################################################################################################################

import nyx_pipeline_pf.nyx_model as model

########################################################################################################################

class Parameter(model.Model):
    """Typed configuration value and UI metadata."""

    type: typing.Literal['bool', 'int', 'float', 'string', 'enum', 'array']
    label: str = ''
    description: str = ''
    default: typing.Any = None
    required: bool = True
    min: float | None = None
    max: float | None = None
    step: float | None = pydantic.Field(default = None, gt = 0)
    choices: list[typing.Any] = pydantic.Field(default_factory = list)
    unit: str | None = None
    items: typing.Literal['bool', 'int', 'float', 'string'] | None = None

    ####################################################################################################################

    def check(self, value):
        """Validate a concrete JSON parameter without coercion."""

        if value is None and not self.required:
            return value

        ################################################################################################################
        # VALIDATE VALUE TYPE                                                                                          #
        ################################################################################################################

        types = {'bool': (bool,), 'int': (int,), 'float': (int, float), 'string': (str,)}

        if self.type in types:

            if type(value) not in types[self.type]:
                raise ValueError(f'Expected {self.type}')

        elif self.type == 'enum':

            if not any(type(value) is type(choice) and value == choice for choice in self.choices):
                raise ValueError('Value is not in choices')

        elif self.type == 'array':

            if type(value) is not list or self.items is None:
                raise ValueError('Expected a typed array')

            declaration = Parameter(type = self.items)

            for item in value:

                declaration.check(item)

        ################################################################################################################
        # VALIDATE NUMERIC BOUNDS                                                                                      #
        ################################################################################################################

        if type(value) in (float, int):

            if not math.isfinite(value):
                raise ValueError('Non-finite number')

            if self.min is not None and value < self.min:
                raise ValueError('Value below minimum')

            if self.max is not None and value > self.max:
                raise ValueError('Value above maximum')

        return value

    ####################################################################################################################

    @pydantic.model_validator(mode = 'after')
    def validate_parameter(self):
        """Validate parameter metadata and default."""

        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError('Invalid bounds')

        if self.type == 'array' and self.items is None:
            raise ValueError('Array requires an item type')

        if self.type == 'enum' and not self.choices:
            raise ValueError('Enum requires choices')

        if self.default is not None:
            self.check(self.default)

        return self

########################################################################################################################
