.. _cli-reference:

Command Line Interface
======================

``asimov-gwdata`` provides a command-line interface for downloading gravitational wave data.

gwdata Command
--------------

The main command-line tool for downloading gravitational wave data.

.. click:: datafind.main:get_data
   :prog: gwdata
   :nested: full

asimov gw Commands
-------------------

``asimov-gwdata`` also registers a ``gw`` command group with asimov itself
(via the ``asimov.commands`` plugin hook), providing higher-level project
setup and event/analysis discovery on top of the `asimov/data
<https://git.ligo.org/asimov/data>`_ blueprint repository.

The blueprint repository
~~~~~~~~~~~~~~~~~~~~~~~~

The first time an ``asimov gw`` command needs it, the blueprint repository is
cloned to ``~/.asimov/gwdata/asimov-data`` from
``https://git.ligo.org/asimov/data.git``. The clone is anonymous over HTTPS,
so no git configuration, SSH key or LIGO credentials are needed: only the
``git`` command on your ``PATH``. The checkout is refreshed with ``git pull``
when it is more than a week old (the time of the last update is kept in
``~/.asimov/gwdata/metadata.yaml``), or straight away with ``--update`` on the
``events list`` and ``analyses list`` commands.

To use a different checkout, for example a branch you are editing or a copy
on a machine without network access, set ``ASIMOV_DATA_PATH`` to its
directory. It is used as it is: it is never cloned or updated.

.. code-block:: console

   $ export ASIMOV_DATA_PATH=$HOME/src/asimov-data
   $ asimov gw analyses list --type gwdata

``asimov gw quickstart`` uses `questionary
<https://pypi.org/project/questionary/>`_ for its prompts when it is
installed (``pip install "asimov-gwdata[interactive]"``), and plain prompts
otherwise.

.. click:: datafind.cli:gw
   :prog: asimov gw
   :nested: full

Usage Examples
--------------

Basic Usage
~~~~~~~~~~~

To download data using a configuration file:

.. code-block:: console

   $ gwdata --settings config.yaml

Example Configuration Files
---------------------------

Downloading Frames
~~~~~~~~~~~~~~~~~~

Example configuration for downloading gravitational wave strain data:

.. code-block:: yaml

   interferometers:
     - H1
     - L1
   time:
     start: 1126259462
     end: 1126259478
     duration: 4096
   data:
     - frames

Downloading Posterior Samples
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Example configuration for extracting posterior samples from a PESummary metafile:

.. code-block:: yaml

   data:
     - posterior
   source:
     type: pesummary
     location: /path/to/posterior_samples.h5
     analysis: C01:IMRPhenomXPHM

Downloading PSDs
~~~~~~~~~~~~~~~~

Example configuration for extracting PSDs from a PESummary metafile:

.. code-block:: yaml

   data:
     - psds
   source:
     type: pesummary
     location: /path/to/posterior_samples.h5
     analysis: C01:IMRPhenomXPHM

Downloading Calibration
~~~~~~~~~~~~~~~~~~~~~~~

Example configuration for downloading calibration uncertainty envelopes:

.. code-block:: yaml

   interferometers:
     - H1
     - L1
     - V1
   time:
     start: 1126259462
     end: 1126259478
     duration: 32
   data:
     - calibration
   locations:
     calibration directory: /home/cal/archive/
   calibration version: v1

Combined Download
~~~~~~~~~~~~~~~~~

You can download multiple data types in a single configuration:

.. code-block:: yaml

   interferometers:
     - H1
     - L1
   time:
     start: 1126259462
     end: 1126259478
     duration: 4096
   data:
     - frames
     - calibration
     - psds
   source:
     type: pesummary
     location: /path/to/posterior_samples.h5
     analysis: C01:IMRPhenomXPHM
   locations:
     calibration directory: /home/cal/archive/
   calibration version: v1
