# -*- coding: utf-8 -*-
########################################################################################################################

import abc
import argparse
import json
import logging
import pathlib
import time

########################################################################################################################

import nyx_pipeline_pf.nyx_context as context
import nyx_pipeline_pf.nyx_descriptor as descriptor
import nyx_pipeline_pf.nyx_slot as slot

########################################################################################################################

class ProcessingFunction(abc.ABC):
    """Base class of an independently executable Processing Function."""

    DESCRIPTOR: descriptor.Descriptor

    ####################################################################################################################

    @abc.abstractmethod
    def process(self, ctx: context.Context) -> None:
        """Perform scientific processing using the resolved task context.

        Parameters
        ----------
        ctx : context.Context
            Validated input and output paths, parameters and execution services.
        """

    ####################################################################################################################

    def _parse_args(self, argv: list[str] | None) -> argparse.Namespace:
        """Parse the standard command line and validate execution options.

        Parameters
        ----------
        argv : list[str] or None
            Arguments to parse. None uses the process command line.

        Returns
        -------
        argparse.Namespace
            Parsed and validated command-line arguments.
        """

        ################################################################################################################
        # DECLARE OPTIONS                                                                                              #
        ################################################################################################################

        parser = argparse.ArgumentParser(description = self.DESCRIPTOR.description)

        parser.add_argument('--describe', action = 'store_true')
        parser.add_argument('--version', action = 'version', version = self.DESCRIPTOR.version)
        parser.add_argument('--workdir', type = pathlib.Path)
        parser.add_argument('--config', type = pathlib.Path)
        parser.add_argument('--logfile', type = pathlib.Path)
        parser.add_argument('--loglevel', default = 'INFO', choices = ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'))
        parser.add_argument('--threads', type = int, default = 1)

        ################################################################################################################
        # VALIDATE OPTIONS                                                                                             #
        ################################################################################################################

        args = parser.parse_args(argv)

        if not args.describe:

            if args.workdir is None or args.config is None or args.threads < 1:
                parser.error('--workdir, --config and a positive --threads are required')

        return args

    ####################################################################################################################

    def _execute(self, args: argparse.Namespace, logger: logging.Logger) -> int:
        """Validate the configuration, process the data and verify the outputs.

        Parameters
        ----------
        args : argparse.Namespace
            Validated execution arguments.
        logger : logging.Logger
            Logger dedicated to the current execution attempt.

        Returns
        -------
        int
            Zero on success, one on processing failure, two on invalid input.
        """

        ################################################################################################################
        # INITIALIZE CONTEXT                                                                                           #
        ################################################################################################################

        try:

            config = json.loads(args.config.read_text(encoding = 'utf-8'))

            ctx = context.Context(
                config = config,
                descriptor = self.DESCRIPTOR,
                workdir = args.workdir,
                logger = logger,
                threads = args.threads
            )

        except (ValueError, KeyError, TypeError, OSError):

            logger.exception('Invalid configuration')

            return 2

        ################################################################################################################
        # PROCESS DATA                                                                                                 #
        ################################################################################################################

        try:

            self.process(ctx)

            ############################################################################################################
            # VALIDATE OUTPUTS                                                                                         #
            ############################################################################################################

            for name, output_slot in self.DESCRIPTOR.outputs.items():

                slot.check_path(ctx.outputs[name], output_slot)

            return 0

        except Exception:

            logger.exception('Processing failed')

            return 1

    ####################################################################################################################

    def main(self, argv: list[str] | None = None) -> int:
        """Run the standard PF command-line interface.

        Parameters
        ----------
        argv : list[str] or None
            Arguments to parse. None uses the process command line.

        Returns
        -------
        int
            Process exit code.
        """

        ################################################################################################################
        # DESCRIBE PF                                                                                                  #
        ################################################################################################################

        args = self._parse_args(argv)

        if args.describe:

            print(self.DESCRIPTOR.model_dump_json(exclude_none = True))

            return 0

        ################################################################################################################
        # PREPARE EXECUTION                                                                                            #
        ################################################################################################################

        args.workdir.mkdir(parents = True, exist_ok = True)

        logfile = args.logfile or args.workdir / 'pf.log'
        logfile.parent.mkdir(parents = True, exist_ok = True)

        ################################################################################################################
        # CONFIGURE LOGGER                                                                                             #
        ################################################################################################################

        logger = logging.getLogger(self.DESCRIPTOR.id)
        logger.setLevel(args.loglevel)
        logger.propagate = False

        formatter = logging.Formatter(
            '%(asctime)s.%(msecs)03dZ %(levelname)s %(message)s',
            datefmt = '%Y-%m-%dT%H:%M:%S'
        )
        formatter.converter = time.gmtime

        handler = logging.FileHandler(logfile, encoding = 'utf-8')
        handler.setFormatter(formatter)

        logger.addHandler(handler)

        ################################################################################################################
        # EXECUTE PF                                                                                                   #
        ################################################################################################################

        try:

            return self._execute(args, logger)

        finally:

            logger.removeHandler(handler)
            handler.close()

########################################################################################################################
