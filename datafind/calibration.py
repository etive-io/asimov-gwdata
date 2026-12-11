"""
Code to work with calibration files.
"""
import logging
import os
import glob
import re
import shutil
import tarfile

import click

from gwpy.timeseries import TimeSeriesDict

import lal, lalframe

import numpy as np
import matplotlib.pyplot as plt

from .frames import Frame, get_data_frames_private
from .utils import download_file


logger = logging.getLogger("gwdata")
logger.setLevel(logging.DEBUG)

def copy_file(path, rename, directory):
    os.makedirs(directory, exist_ok=True)
    local_filename = rename
    shutil.copyfile(path, os.path.join(directory, local_filename))
    return local_filename


class CalibrationUncertaintyEnvelope:
    """
    A class to represent an uncertainty envelope.
    """

    def __init__(self):
        pass

    @classmethod
    def from_array(cls, data, *args, **kwargs):
        """
        Create an envelope from a data array.
        """
        instance = cls(*args, **kwargs)
        instance.data = np.array(data).T

        return instance

    @classmethod
    def from_file(cls, filename, *args, **kwargs):
        """
        Turn an ascii file into a CalibrationUncertaintyEnvelope
        """
        instance = cls(*args, **kwargs)
        instance.data = np.genfromtxt(filename)

        return instance

    @classmethod
    def from_frame(cls, frame, *args, **kwargs):
        """
        Create an envelope by extracting it from a frame file.
        """
        instance = cls()
        instance.data = instance.frequency_domain_envelope(frame=frame, *args, **kwargs)

        return instance

    def _frame_to_envelopes(self,
                            frame,
                            prefix="V1:Hrec_hoft_U00",
                            timestamp_channel=None):
        """
        Read the representation of the calibration uncertainty envelope.

        Parameters
        ----------
        frame : str
           The path to the frame file which contains the calibration uncertainty envelope.
        prefix: str
           The prefix for the channel names to be looked-up.
           Defaults to `V1:Hrec_hoft_U00`.
        timestamp_channel: str
           The channel to use to identify the nearest uncertainty envelope for a given datum.
           This defaults to ``{prefix}_las

        Returns
        -------
        envelope : `numpy.ndarray`
          The calibration uncertainty envelope in bilby-compatible column ordering.

        Notes
        -----
        At present this function will only work with Virgo frames, as
        LIGO uncertainty envelopes are not currently distributed using this mechanism.
        Instead they are distributed as text files which can be ingested directly by bilby
        and other inference codes.

        Uncertainty data is stored in channels with names such as
        ``V1:Hrec_hoftRepro1AR_U00_mag_bias``, where there is limited standardisation of the
        "prefix" component. As such this is configurable using the ``prefix`` argument. NB that
        this can change based on things other than just changes in the calibration
        (the ``U00`` component) so the user should be aware of this possibility.

        
        """

        if timestamp_channel is None:
            timestamp_channel = f"{prefix}_lastWriteGPS"
        
        channel_map = {
            "amplitude":    f"{prefix}_mag_bias",
            "amplitude-1s": f"{prefix}_mag_minus1sigma",
            "amplitude+1s": f"{prefix}_mag_plus1sigma",
            "phase":        f"{prefix}_phase_bias",
            "phase+1s":     f"{prefix}_phase_plus1sigma",
            "phase-1s":     f"{prefix}_phase_minus1sigma",
        }

        data = {}
        frfile = lalframe.FrOpen(os.path.dirname(frame), os.path.basename(frame))
        epoch = frfile.epoch

        time = Frame(frame).nearest_calibration(time=epoch, channel=timestamp_channel)
        logger.info(f"Using the calibration data at {time}")
        stream = lalframe.FrStreamOpen(os.path.dirname(frame), os.path.basename(frame))
        for name, channel in channel_map.items():
            data[channel] = lalframe.FrStreamReadREAL8FrequencySeries(stream, channel, time)
            f0 = data[channel].f0
            delta_f = data[channel].deltaF
            n_bins = data[channel].data.length
            frequencies = np.linspace(f0, f0 + delta_f * (n_bins - 1), n_bins)
            # Only include frequencies greater than 10Hz
            mask = (frequencies >= 10.0)

        amp = data[channel_map["amplitude"]].data.data
        phase = data[channel_map["phase"]].data.data
        envelope = np.vstack(
            [
                frequencies,
                amp,
                phase,
                amp + data[channel_map["amplitude-1s"]].data.data,
                phase + data[channel_map["phase-1s"]].data.data,
                amp + data[channel_map["amplitude+1s"]].data.data,
                phase + data[channel_map["phase+1s"]].data.data,
            ]
        )
        return envelope.T[mask].T

    def frequency_domain_envelope(self, frame=None, **kwargs):
        """
        Compute the frequency-domain representation of the envelope.

        Parameters
        ----------
        frame : str
          The filepath of the frame file.
        """
        if frame:
            td_data = self._frame_to_envelopes(frame, **kwargs)
        else:
            logger.error("No source specified for the calibration data.")
        return td_data

    def to_file(self, filename):
        """
        Write the envelope to an ascii file in the format expected by e.g. bilby.

        Parameters
        ----------
        filename: str
          The location the file should be written to.
        """
        envelope = self.data
        os.makedirs("calibration", exist_ok = True)
        np.savetxt(
            filename,
            envelope.T,
            header="\t".join([
                "Frequency",
                "Median mag",
                "Median phase (Rad)",
                "16th percentile mag",
                "16th percentile phase",
                "84th percentile mag",
                "84th percentile phase",
            ]),
            comments="# "  # or "" if you want no prefix at all

        )

    def plot(self, filename, save=True):
        """
        Plot the calibration envelope.
        """

        f, ax = plt.subplots(2, 1, dpi=300, figsize=(4*np.sqrt(2), 4),
                             sharey=True,
                             layout="constrained")

        xaxis = self.data[0, :]

        ax[0].plot(xaxis, self.data[1, :])
        ax[0].fill_between(xaxis, self.data[3, :], self.data[5, :], alpha=0.5)
        ax[0].set_title("magnitude")
        ax[0].set_xlabel("Frequency / Hz")
        ax[1].plot(xaxis, self.data[2, :])
        ax[1].fill_between(xaxis, self.data[4, :], self.data[6, :], alpha=0.5)
        ax[1].set_title("phase")
        ax[1].set_xlabel("Frequency / Hz")
        if save:
            f.savefig(filename)

        return f

def get_calibration_from_frame(
        ifo,
        time,
        host="datafind.igwn.org",
        prefix="V1:Hrec_hoft_U00",
        timestamp_channel=None,
        frametype="V1:HoftAR1"):
    """
    Retrieve a calibration file from a frame file.

    Parameters
    ----------
    ifo : str
      The interferometer to get the calibration data for.
    time: int
      The gpstime which calibration is required for.
    host : str, optional
      The URL of the datafind server which should be queried to retrieve frame file information.
      Defaults to datafind.igwn.org
    timestamp_channel: str
      The channel to check the location of the nearest calibration uncertainty envelope from.
    frametype : str, optional
      The frametype to be used to retrieve calibration uncertainty data from.
    """

    if timestamp_channel is None:
        timestamp_channel = f"{prefix}_lastWriteGPS"

    start = time - 60
    end = time + 60
    frame = get_data_frames_private([frametype], start, end, download=True, host=host, write_cache=False)[1][ifo][0]
    frame_o = Frame(os.path.join("frames", frame))
    nearest = frame_o.nearest_calibration(time=start, channel=timestamp_channel)
    logger.info(f"The nearest calibration is at {nearest}")
    if not nearest in frame_o:
        frame = get_data_frames_private([frametype], nearest-1, nearest+1, download=True, host=host, write_cache=False)[1][ifo][0]

    envelope = CalibrationUncertaintyEnvelope.from_frame(
        frame=os.path.join("frames", frame),
        prefix=prefix,
        timestamp_channel=timestamp_channel)

    output = os.path.join("calibration", f"{ifo}.txt")
    
    envelope.to_file(output)


def get_o3_style_calibration(dir, time, interferometers=None):
    """
    Find O3-style calibration uncertainty envelopes for H1 and/or L1.

    Parameters
    ----------
    dir : str
       The base directory to search for calibration envelopes.
    time : number
       The GPS time for which the nearest calibration should be returned.
    interferometers : list, optional
       Restrict the lookup to these interferometers.
       Defaults to ``["H1", "L1"]``.
    """
    if interferometers is None:
        interferometers = ["H1", "L1"]

    data = {}

    if "L1" in interferometers:
        data_llo = glob.glob(os.path.join(f"{dir}", "L1", "*LLO*FinalResults.txt"))
        times_llo = {
            int(datum.split("GPSTime_")[1].split("_C0")[0]): datum for datum in data_llo
        }
        if times_llo:
            keys_llo = np.array(list(times_llo.keys()))
            data["L1"] = times_llo[keys_llo[np.argmin(np.abs(keys_llo - time))]]

    if "H1" in interferometers:
        data_lho = glob.glob(os.path.join(f"{dir}", "H1", "*LHO*FinalResults.txt"))
        times_lho = {
            int(datum.split("GPSTime_")[1].split("_C0")[0]): datum for datum in data_lho
        }
        if times_lho:
            keys_lho = np.array(list(times_lho.keys()))
            data["H1"] = times_lho[keys_lho[np.argmin(np.abs(keys_lho - time))]]

    return data


def get_o4_style_calibration(dir, time, version="v1", interferometers=None):
    """
    Find O4-style calibration uncertainty envelopes for H1 and/or L1.

    Parameters
    ----------
    dir : str
       The base directory to search for calibration envelopes.
    time : number
       The GPS time for which the nearest calibration should be returned.
    version : str or dict
       The version number to use. Either a single version applied to every
       requested interferometer, or a dict mapping interferometer to version
       (e.g. ``{"H1": "v2", "L1": "v1"}``), letting different interferometers
       use different calibration versions within a single call.
    interferometers : list, optional
       Restrict the lookup to these interferometers. Only ``H1`` and ``L1``
       are meaningful here; any others are ignored (Virgo calibration is
       retrieved separately, from a frame file, via
       :func:`get_calibration_from_frame`). Defaults to the keys of
       ``version`` if it is a dict, otherwise to ``["H1", "L1"]``.
    """
    if interferometers is None:
        if isinstance(version, dict):
            interferometers = list(version.keys())
        else:
            interferometers = ["H1", "L1"]

    data = {}
    for ifo in interferometers:
        if ifo not in ("H1", "L1"):
            continue
        if isinstance(version, dict):
            ifo_version = version.get(ifo)
            if ifo_version is None:
                logger.warning(
                    f"No calibration version specified for {ifo}; skipping."
                )
                continue
        else:
            ifo_version = version
        file_list_globbed = glob.glob(
            os.path.join(
                f"{dir}",
                f"{ifo}",
                "uncertainty",
                f"{ifo_version}",
                "*",
                "*",
                f"calibration_uncertainty_{ifo}_*[0-9].txt",
            )
        )
        regex_string = fr".*\/calibration_uncertainty_{ifo}_([0-9]{{1,}}).txt"
        regex = re.compile(regex_string)
        files_by_time = {}
        for calib_file in file_list_globbed:
            m = regex.match(calib_file)
            if m:
                files_by_time[int(m.group(1))] = calib_file
        if len(files_by_time) > 0:
            times = np.array(list(files_by_time.keys())) - time
            data_file = list(files_by_time.items())[np.argmin(np.abs(times))]
            data[ifo] = data_file[1]
    return data


# Public LIGO/Virgo calibration uncertainty envelope archives, from
# https://dcc.ligo.org/LIGO-T2100313/public (O1-O3) and
# https://dcc.ligo.org/LIGO-T2500288/public (ER16, O4a, O4b). The DCC path
# segment before the document number encodes an internal document ID and
# isn't derivable from the document number itself, and the version segment
# increments whenever the document is revised -- if a download starts
# 404ing, check the relevant DCC page above for a new version and update
# these URLs.
DCC_LIGO_ARCHIVES = {
    "O1": "https://dcc.ligo.org/public/0177/T2100313/003/LIGO_O1_cal_uncertainty.tgz",
    "O2": "https://dcc.ligo.org/public/0177/T2100313/003/LIGO_O2_cal_uncertainty.tgz",
    "O3a": "https://dcc.ligo.org/public/0177/T2100313/003/LIGO_O3_cal_uncertainty.tgz",
    "O3b": "https://dcc.ligo.org/public/0177/T2100313/003/LIGO_O3_cal_uncertainty.tgz",
    "ER16": "https://dcc.ligo.org/public/0202/T2500288/005/LIGO_ER16_cal_uncertainty.tgz",
    "O4a": "https://dcc.ligo.org/public/0202/T2500288/005/LIGO_O4a_cal_uncertainty.tgz",
    "O4b": "https://dcc.ligo.org/public/0202/T2500288/005/LIGO_O4b_cal_uncertainty.tgz",
}

# Virgo is only distributed through the public DCC as a single static
# envelope per run (O2, O3 -- O3a and O3b share one archive with one file
# each). From O4 onward Virgo's uncertainty is embedded in frame files
# instead (see get_calibration_from_frame).
DCC_VIRGO_ARCHIVES = {
    "O2": "https://dcc.ligo.org/public/0177/T2100313/003/Virgo_O2_cal_uncertainty.tgz",
    "O3a": "https://dcc.ligo.org/public/0177/T2100313/003/Virgo_O3_cal_uncertainty.tgz",
    "O3b": "https://dcc.ligo.org/public/0177/T2100313/003/Virgo_O3_cal_uncertainty.tgz",
}

# GPS time ranges covered by the two public DCC documents above. Kept
# separate from find_calibrations_on_cit's own observing-run table below:
# that one also spans ER15/O4c, which the public DCC doesn't (yet)
# distribute, and duplicating the shared ranges here is simpler than
# threading a "public" mode through the existing lookup ladder.
DCC_OBSERVING_RUNS = {
    # O1's start here is the true GWOSC/O1 run boundary (2015-09-12), not
    # the later 1126623617 used by find_calibrations_on_cit's own table --
    # that later value excludes GW150914 (1126259462), but the real O1 DCC
    # archive does contain hourly files back to the actual run start (the
    # earliest sampled during development was 1126417277), so there's no
    # reason to exclude it here too.
    "O1":   (1126051217, 1137254417),
    "O2":   (1164556817, 1187733618),
    "O3a":  (1238166018, 1253977218),
    "O3b":  (1256655618, 1269363618),
    "ER16": (1394982018, 1396792818),
    "O4a":  (1368975618, 1389456018),
    "O4b":  (1396792818, 1422118818),
}


def _identify_dcc_run_from_gpstime(time):
    for run, (start, end) in DCC_OBSERVING_RUNS.items():
        if start < time < end:
            return run
    return None


def _download_and_extract_dcc_archive(url, cache_dir):
    """
    Download and extract a DCC calibration archive, caching both the
    downloaded tarball (via ``download_file``) and its extracted contents,
    so repeat requests for the same run don't re-download or re-extract.
    """
    archive_name = os.path.basename(url)
    extract_dir = os.path.join(cache_dir, archive_name[: -len(".tgz")])

    if not os.path.isdir(extract_dir):
        local_name = download_file(url, directory=cache_dir, name=archive_name)
        os.makedirs(extract_dir, exist_ok=True)
        with tarfile.open(os.path.join(cache_dir, local_name)) as tar:
            tar.extractall(extract_dir, filter="data")

    return extract_dir


def _select_nearest_hourly_file(extract_dir, ifo, time):
    """
    Find the ``calibration_uncertainty_{ifo}_{gps}.txt`` file nearest to
    ``time`` inside an extracted ER16/O4a/O4b-style DCC archive, wherever
    in the archive it happens to sit (the enclosing folder is named e.g.
    "H1_ER16", but that convention isn't documented, so this doesn't rely
    on it).
    """
    pattern = os.path.join(extract_dir, "**", f"calibration_uncertainty_{ifo}_*.txt")
    regex = re.compile(rf"calibration_uncertainty_{ifo}_([0-9]+)\.txt$")
    files_by_time = {}
    for candidate in glob.glob(pattern, recursive=True):
        m = regex.search(candidate)
        if m:
            files_by_time[int(m.group(1))] = candidate
    if not files_by_time:
        return None
    keys = np.array(list(files_by_time.keys()))
    return files_by_time[keys[np.argmin(np.abs(keys - time))]]


def get_calibration_from_dcc(time, run=None, interferometers=("H1", "L1"), cache_dir=None):
    """
    Download calibration uncertainty envelopes from the public LIGO DCC.

    Unlike ``find_calibrations_on_cit``, this doesn't need IGWN
    credentials or CIT filesystem access -- the envelopes are published on
    public DCC pages precisely so they can be used outside the
    collaboration. Coverage is O1-O4b for LIGO (H1, L1) and O2-O3 for
    Virgo (V1); from O4 onward Virgo's envelope is only available embedded
    in frame files (see ``get_calibration_from_frame``).

    Parameters
    ----------
    time : number
       The GPS time for which the nearest calibration should be returned.
    run : str, optional
       The observing run (e.g. "O4a"). If not given, it's inferred from
       ``time``.
    interferometers : iterable of str, optional
       Which interferometers to fetch. Defaults to ``("H1", "L1")``.
    cache_dir : str, optional
       Where to cache downloaded/extracted archives between calls.
       Defaults to ``calibration/.dcc_archives``.

    Returns
    -------
    data : dict
       Mapping of interferometer to the local path of the downloaded
       calibration file, for interferometers that were found.
    """
    if cache_dir is None:
        cache_dir = os.path.join("calibration", ".dcc_archives")

    if run is None:
        run = _identify_dcc_run_from_gpstime(time)

    if run is None or run not in DCC_LIGO_ARCHIVES:
        logger.warning(
            "The requested time is not inside an observing run covered by "
            "the public DCC calibration archives (O1-O4b). No calibration "
            "envelopes will be returned."
        )
        return {}

    data = {}

    ligo_ifos = [ifo for ifo in interferometers if ifo in ("H1", "L1")]
    if ligo_ifos:
        extract_dir = _download_and_extract_dcc_archive(DCC_LIGO_ARCHIVES[run], cache_dir)
        if run in ("O1", "O2", "O3a", "O3b"):
            found = get_o3_style_calibration(extract_dir, time)
        else:
            found = {}
            for ifo in ligo_ifos:
                path = _select_nearest_hourly_file(extract_dir, ifo, time)
                if path:
                    found[ifo] = path
        for ifo in ligo_ifos:
            if ifo in found:
                data[ifo] = found[ifo]
            else:
                logger.warning(f"No public DCC calibration envelope found for {ifo} at {run}.")

    if "V1" in interferometers:
        if run in DCC_VIRGO_ARCHIVES:
            extract_dir = _download_and_extract_dcc_archive(DCC_VIRGO_ARCHIVES[run], cache_dir)
            candidates = sorted(glob.glob(os.path.join(extract_dir, "V1", "*.txt")))
            if run in ("O3a", "O3b"):
                candidates = [c for c in candidates if f"_{run}_" in os.path.basename(c)]
            if candidates:
                data["V1"] = candidates[0]
            else:
                logger.warning(f"No public DCC calibration envelope found for V1 at {run}.")
        else:
            logger.warning(
                f"The public DCC doesn't distribute Virgo calibration envelopes for {run}; "
                "use source: {type: frame} instead."
            )

    for ifo, envelope in data.items():
        copy_file(envelope, rename=f"{ifo}.txt", directory="calibration")

    if len(data) == 0:
        logger.error("No calibration uncertainty envelopes could be downloaded from the public DCC.")
    else:
        click.echo("Public calibration uncertainty envelopes downloaded")
        click.echo("-----------------------------------------------------")
        for det, path in data.items():
            click.echo(click.style(f"{det}: ", bold=True), nl=False)
            click.echo(f"{path}")

    return data


def find_calibrations_on_cit(time,
                      base_dir=None,
                      version=None,
                      datafind_host="datafind.igwn.org",
                      virgo_prefix="V1:Hrec_hoft_U00",
                      timestamp_channel=None,
                      frametype="V1:HoftAR1",
                      interferometers=None,
                      ):
    """
    Find the calibration file for a given time.

    Parameters
    ----------
    time : number
       The GPS time for which the nearest calibration should be returned.
    base_dir: str
       The base directory to search for calibration envelopes.
       By default will use the default location.
    version : str or dict
       The version number for LIGO (L1 and H1) calibration. Either a single
       version applied to every requested LIGO interferometer, or a dict
       mapping interferometer to version (e.g. ``{"H1": "v2", "L1": "v1"}``)
       so that different interferometers can use different versions within
       a single call, without clobbering each other.
    datafind_host: str
       The URL to use for frame lookup using gw_data_find.
       Defaults to ``datafind.igwn.org``.
    virgo_prefix : str
       The prefix to use for Virgo channels.
       Defaults to ``V1:Hrec_hoft_U00``.
    timestamp_channel : str
       The channel to be used to look up the correct time for an uncertainty envelope.
       Defaults to using ``{virgo_prefix}__lastWriteGPS``.
    frametype : str
       The frametype to use for extracting uncertainty envelopes.
       Defaults to ``V1:HoftAR1``.
    interferometers : list, optional
       Restrict the lookup to these interferometers. If not given, defaults
       to the keys of ``version`` if it is a dict, otherwise to
       ``["H1", "L1"]`` (Virgo's O2/O3 envelope is only included if ``V1``
       is explicitly listed here, since O4-era Virgo calibration is
       retrieved separately, from a frame file, via
       :func:`get_calibration_from_frame`).
    """
    if interferometers is None:
        if isinstance(version, dict):
            interferometers = list(version.keys())
        else:
            interferometers = ["H1", "L1"]
    elif isinstance(version, dict):
        missing = [i for i in interferometers if i in ("H1", "L1") and i not in version]
        if missing:
            raise ValueError(
                f"No calibration version given in `version` for {missing}; "
                f"`version` has keys {sorted(version)} but `interferometers` "
                f"requests {sorted(interferometers)}."
            )
        unused = sorted(set(version) - set(interferometers))
        if unused:
            logger.warning(
                f"Calibration versions given for {unused}, which are not in "
                f"the requested interferometers {sorted(interferometers)}; ignoring them."
            )

    observing_runs = {
        "O1":   [1126623617, 1136649617],
        "O2":   [1164556817, 1187733618],
        "O3a":  [1238166018, 1253977218],
        "O3b":  [1256655618, 1269363618],
        "ER15": [1366556418, 1368975618], #  2023-04-26 15:00 to 2023-05-24 15:00
        "O4a":  [1368975618, 1389456018], #  2023-05-24 15:00 to 2024-01-16 16:00
        "ER16": [1394982018, 1396792818], #  2024-03-20 15:00 to 2024-04-10 14:00
        "O4b":  [1396792818, 1422118818], #  2024-04-10 14:00 to 2025-01-28 17:00
        "O4c":  [1422118818, 1447516818], #  2025-01-28 17:00 to 2025-11-18 16:00
    }

    def identify_run_from_gpstime(time):
        for run, (start, end) in observing_runs.items():
            if start < time < end:
                return run
        return None

    run = identify_run_from_gpstime(time)
    data = {}

    if run == "O1":
        logger.error("Cannot retrieve calibration uncertainty envelopes for O1 events")

    elif run == "O2":
        # This looks like an O2 time
        logger.info("Retrieving O2 calibration envelopes")
        dir = os.path.join(
            os.path.sep, "home", "cal", "public_html", "uncertainty", "O2C02"
        )
        virgo = os.path.join(
            os.path.sep,
            "home",
            "carl-johan.haster",
            "projects",
            "O2",
            "C02_reruns",
            "V_calibrationUncertaintyEnvelope_magnitude5p1percent_phase40mraddeg20microsecond.txt",
        )  # NoQA
        data = get_o3_style_calibration(dir, time, interferometers=interferometers)
        if "V1" in interferometers:
            data["V1"] = virgo
        logger.debug(f"Found envelopes: {data}")

    elif run in ("O3a", "O3b"):
        # This looks like an O3 time
        logger.info("Retrieving O3 calibration envelopes")
        dir = os.path.join(
            os.path.sep, "home", "cal", "public_html", "uncertainty", "O3C01"
        )
        virgo = os.path.join(
            os.path.sep,
            "home",
            "cbc",
            "pe",
            "O3",
            "calibrationenvelopes",
            "Virgo",
            "V_O3a_calibrationUncertaintyEnvelope_magnitude5percent_phase35milliradians10microseconds.txt",
        )  # NoQA
        data = get_o3_style_calibration(dir, time, interferometers=interferometers)
        if "V1" in interferometers:
            data["V1"] = virgo
        logger.debug(f"Found envelopes: {data}")

    elif run in ("O4a", "O4b", "O4c"):
        # This looks like an O4 time
        logger.info("Retrieving O4 calibration envelopes")
        if base_dir:
            dir = base_dir
        else:
            dir = os.path.join(os.path.sep, "home", "cal", "public_html", "archive")
        data = get_o4_style_calibration(dir, time, version, interferometers=interferometers)

        logger.debug(f"Found envelopes: {data}")

    elif run in ("ER15", "ER16"):
        # This looks like an O4 time but during an engineering run
        logger.info("Retrieving O4 calibration envelopes")
        logger.warning("This event is during an engineering run.")
        if base_dir:
            dir = base_dir
        else:
            dir = os.path.join(os.path.sep, "home", "cal", "public_html", "archive")
        data = get_o4_style_calibration(dir, time, version, interferometers=interferometers)

        logger.debug(f"Found envelopes: {data}")

    elif not run:
        # This time is outwith a valid observing run
        logger.warning("The requested time is not inside a recognised observing run. No calibration envelopes will be returned.")

    for ifo, envelope in data.items():
        copy_file(envelope, rename=f"{ifo}.txt", directory="calibration")

    if len(data) == 0:
        logger.error(f"No calibration uncertainty envelopes found.")
    else:

        click.echo("Calibration uncertainty envelopes found")
        click.echo("---------------------------------------")
        for det, url in data.items():
            click.echo(click.style(f"{det}: ", bold=True), nl=False)
            click.echo(f"{url}")

    return data
