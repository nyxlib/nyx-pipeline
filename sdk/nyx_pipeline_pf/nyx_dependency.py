# -*- coding: utf-8 -*-
########################################################################################################################

import re
import typing

import pydantic

########################################################################################################################

import nyx_pipeline_pf.nyx_model as model

########################################################################################################################

class Reference(model.Model):
    """Explicit Git reference, never an ambiguous revision expression."""

    type: typing.Literal['branch', 'tag', 'commit']
    value: str = pydantic.Field(min_length = 1, max_length = 256)

    ####################################################################################################################

    @pydantic.model_validator(mode = 'after')
    def validate_reference(self):
        """Reject unsafe Git reference syntax."""

        if self.type == 'commit':

            if re.fullmatch(r'[0-9a-fA-F]{40}|[0-9a-fA-F]{64}', self.value) is None:
                raise ValueError('A commit must be a full Git object ID')

        elif self.value.startswith(('-', '/', '.')) or re.search(r'[\s~^:?*\[\\]|\.\.|@\{', self.value):

            raise ValueError('Invalid Git reference')

        return self

########################################################################################################################

class Dependency(model.Model):
    """Local PF or an explicitly identified external PF."""

    local_pf: model.Identifier | None = None
    repository: model.Identifier | None = None
    URL: str | None = None
    ref: Reference | None = None
    pf: model.Identifier | None = None

    ####################################################################################################################

    @pydantic.model_validator(mode = 'after')
    def validate_target(self):
        """Require exactly one complete target form."""

        fields = (self.repository, self.URL, self.ref, self.pf)

        if self.local_pf is not None:

            if any(value is not None for value in fields):
                raise ValueError('Local and external dependency fields cannot be mixed')

        elif any(value is None for value in fields):

            raise ValueError('External dependency requires repository, URL, ref and pf')

        return self

########################################################################################################################
