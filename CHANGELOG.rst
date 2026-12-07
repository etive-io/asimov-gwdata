0.8.0
=====

This is a feature release which adds support for asimov 0.8, new ways of
finding data, and the ``asimov gw`` commands. It is the first release made from
GitHub.

Breaking changes
----------------

+ Python 3.12 or later is now required.
+ asimov 0.7.0 or later is now required.

New features
------------

+ Support for asimov 0.8: gwdata's settings are registered in the asimov vocabulary, and the pipeline declares the outputs it produces so that ``needs:`` dependencies can be checked.
+ Jobs are submitted through asimov's scheduler abstraction, so they are no longer tied to HTCondor.
+ A new ``asimov gw`` command group to set up projects (``setup`` and ``quickstart``) and to browse events and analysis templates from asimov-data. Install ``asimov-gwdata[interactive]`` for richer prompts.
+ Calibration uncertainty envelopes can be downloaded from the public LIGO DCC with ``source: {type: public}``. This covers H1 and L1 from O1 to O4b, and V1 for O2 and O3.
+ A single analysis can retrieve calibration for several interferometers, with a different ``calibration version`` for each. Virgo falls back to frame files if it is not in the local archive.
+ GWOSC frames which have already been downloaded are reused.
+ A utility function to download files from Zenodo.
+ A ``--verbose`` option for the ``gwdata`` command, and much more logging.
+ Expanded documentation.

Bug fixes
---------

+ ``asimov manage submit --dryrun`` no longer submits gwdata jobs.
+ The project-wide HTCondor accounting group is now used if an analysis does not set one.
+ Collecting assets no longer fails if the event has no ``data`` section.
+ Calibration downloads no longer fail if ``source`` is omitted, or for O1 event times.
+ The ``datafind server`` location is no longer written to the configuration as ``calibration directory``.
+ A missing PESummary metafile and an empty frame search now give clear messages.
+ Failures of ``convert_psd_ascii2xml`` are now detected.

Merges
------

+ `#4 <https://github.com/etive-io/asimov-gwdata/pull/4>`_: Adds mock-based tests, including a mock GWDataFind server.
+ `#6 <https://github.com/etive-io/asimov-gwdata/pull/6>`_: Adds Sphinx documentation, published to GitHub Pages.
+ `#10 <https://github.com/etive-io/asimov-gwdata/pull/10>`_: Fixes the return value of GWOSC frame retrieval.
+ `#11 <https://github.com/etive-io/asimov-gwdata/pull/11>`_: Adds end-to-end and unit tests.
+ `#12 <https://github.com/etive-io/asimov-gwdata/pull/12>`_: Fixes calibration configuration bugs.
+ `#13 <https://github.com/etive-io/asimov-gwdata/pull/13>`_: Adopts asimov's scheduler abstraction.
+ `#14 <https://github.com/etive-io/asimov-gwdata/pull/14>`_: Ports OSDF frame download and HTML reports to the GitHub codebase.
+ `#15 <https://github.com/etive-io/asimov-gwdata/pull/15>`_: Allows one analysis to retrieve calibration for several interferometers.
+ `#16 <https://github.com/etive-io/asimov-gwdata/pull/16>`_: Removes unused posterior extraction code.
+ `#17 <https://github.com/etive-io/asimov-gwdata/pull/17>`_: Adds calibration downloads from the public DCC.
+ `#18 <https://github.com/etive-io/asimov-gwdata/pull/18>`_: Fixes the documentation workflow.
+ `#19 <https://github.com/etive-io/asimov-gwdata/pull/19>`_: Adds the ``asimov gw`` command group.
+ `#20 <https://github.com/etive-io/asimov-gwdata/pull/20>`_: Adds a Zenodo download utility.
+ `#21 <https://github.com/etive-io/asimov-gwdata/pull/21>`_: Adds logging.
+ `#22 <https://github.com/etive-io/asimov-gwdata/pull/22>`_: Pins the HTCondor version used in CI.
+ `#23 <https://github.com/etive-io/asimov-gwdata/pull/23>`_: Adds support for asimov 0.8.

0.7.1
=====

This is a bug fix release.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Bug fixes
---------

+ `ligo!39 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/39>`_: Fixes the indexing of downloaded frame files when extracting calibration from frames.

0.7.0
=====

This is a minor feature release which introduces new functionality.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Bug fixes
---------

+ Fixed a bug where multiple downloaded frame files were not iterated over correctly when generating cache files.

Merges
------

+ `ligo!29 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/29>`_: Adds the ability to download frames via OSDF.
+ `ligo!30 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/30>`_: Adds HTML reports for data jobs.
+ `ligo!33 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/33>`_: Refactors frame retrieval to correctly handle multiple downloaded frame files and fixes cache file generation.
+ `ligo!34 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/34>`_: Fixes the end time for the O4c observing run.
+ `ligo!35 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/35>`_: Allows calibration data for O4-era engineering run events to be downloaded.
+ `ligo!37 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/37>`_: Fixes a bug where multiple downloaded frame files were not iterated over correctly when generating cache files.

0.6.3
=====

This is a bug fix release.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

+ `ligo!27 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/27>`_: Fixes an issue with scitokens authentication when downloading frame files.

0.6.2
=====

This is a bug fix release.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

+ `ligo!25 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/25>`_: Fixes an error where the frame files from calibration are passed from this task.

0.6.1
=====

This is a bug fix release.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

+ `ligo!24 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/24>`_: Fixes an error related to htcondor authentication.



0.6.0
=====

This is a feature release which introduces new functionality.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

New Features
------------

+ Ability to read calibration uncertainty data from GW Frame files in addition to ascii text files. At present this is only supported for Virgo as LIGO do not distribute data in this format.
+ Ability to download frames which are behind authentication using scitokens.

Merges
------

+ `ligo!20 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/20>`_: Updated the mechanism by which asimov-gwdata finds and downloads frame files which require authentication.
+ `ligo!21 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/21>`_: Created a workflow to extract calibration uncertainty envelopes from frame files.

0.5.0
=====

This is a feature release which introduces new functionality.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.


New feature
-----------

+ Ability to read PSD files from PESummary metafiles (e.g. existing data releases) and turn these into ASCII or XML format representations as required by parameter estimation pipelines.

Merges
------

+ `ligo!15 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/15>`_: Allows PSD files to be read from PESummary metafiles and converted for use in pipelines.
+ `ligo!17 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/17>`_: Corrected the dates of O4 observing runs.
+ `ligo!18 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/18>`_: Adds provisional support for reading calibration uncertainty envelopes from frame files.

0.4.1
=====

This is a bug fix release.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

+ `ligo!16 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/16>`_: Allows units to be added to memory and disk requests, and these to be specified in blueprints.

0.4.0
=====

This is a feature release which introduces new functionality.

Breaking changes
-----------------

This release is not believed to introduce any backwards-incompatible changes.

New feature
-----------

+ Ability to specify the calibration version for multiple interferometers independently (e.g. specifying v1 for L1 and v0 for H1)

Merges
------

+ `ligo!13 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/13>`_: Allows calibration version to be specified by dictionary.


0.3.4
=====


This is a minor bug-fix release, and does not introduce new functionality.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

+ `ligo!12<https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/12>`_: Fixes a mistake in the calibration file path.


0.3.3
=====

This is a minor bug-fix release, and does not introduce new functionality.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

+ `ligo!10<https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/10>`_: This code fixes issues with the location of calibration uncertainty envelopes on IGWN resources.




0.3.2
=====

This is a minor bug-fix release, and does not introduce new functionality.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Fixes
-----

This release reverts the removal of cache file generation when frame files are downloaded.

0.3.1
=====

This is a minor bug-fix release, and does not introduce new functionality.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

`ligo!8 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/8>`_: Removes an extraneous print to stdout.


0.3.0
=====

This is a feature release which introduces new functionality.

Breaking changes
-----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------

+ `ligo!6 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/6>`_: Allows the use of the CBCFlow IllustrativeResult when searching for posteriors.
+ `ligo!5 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/5>`_: Allows the base directory to be specified for the calibration file search.

0.2.0
=====

This is a feature release which introduces new functionality to help facilitate LIGO parameter estimation analyses conducted on the LIGO Data Grid.

Breaking changes
----------------

This release is not believed to introduce any backwards-incompatible changes.

Merges
------
+ `ligo!3 <https://git.ligo.org/asimov/pipelines/gwdata/-/merge_requests/3>`_: Introduces the ability to find calibration files on the Caltech cluster.


