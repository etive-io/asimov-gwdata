"""
Data find logic for locating frame files.
"""

from gwosc.locate import get_urls
from gwdatafind import find_urls
from igwn_auth_utils import Session
from requests_pelican import PelicanAdapter
from .utils import download_file
import glob
import os
import logging
import numpy as np
from gwpy.timeseries import TimeSeries, TimeSeriesDict
from gwpy.io.gwf import get_channel_names

from .plotting import plot_spectrogram

logger = logging.getLogger("gwdata")


class Frame:
    """
    A lightweight class to represent a data Frame.
    """

    def __init__(self, framefile):
        self.framefile = framefile

    @property
    def channels(self):
        return get_channel_names(self.framefile)
        
    def __contains__(self, time):
        channel = get_channel_names(self.framefile)[0]
        times = TimeSeries.read(self.framefile, channel=channel).times.value
        if times[0] <= time <= times[-1]:
            return True
        else:
            return False

    def spectrogram(self, channel=None, time=None):

        channels = get_channel_names(self.framefile)

        if time is None:
            data = TimeSeries.read(self.framefile, channel=channel)
            time = data.times.value[len(data)//2]

        spec_f = None
        if channel is None:
            for channel in channels:
                try:
                    spec_f = plot_spectrogram(self.framefile, channel, time=time)
                    break
                except Exception as e:
                    logger.warning(f"Failed to plot spectrogram for channel {channel}: {e}")
        else:
            spec_f = plot_spectrogram(self.framefile, channel, time=time)

        return spec_f

    def nearest_calibration(
        self, time, channel="V1:Hrec_hoft_U00_lastWriteGPS"
    ):
        """
        Find the nearest calibration data in the file to a given time, and return in.

        Parameters
        ----------
        time : float
           A GPS time for which the calibration should be returned.
        channel: str
           The channel which should be checked to find the nearest calibration envelope.

        Returns
        -------
        array-like: If the calibration is in this file it is returned as an array.
        None: If the calibration is not present in this file None is returned.
        """        
        data = TimeSeries.read(self.framefile, channel=channel)
        times = data.times
        nearest = np.argmin(np.abs(times.value - time))
        # # Check if the nearest value is actually one end of the timeseries
        # # and then check that it definitely isn't that time
        # # before returning None
        # if ((nearest == 0) or (nearest == len(times))) and (
        #     (times.value - time) > (times[1] - times[0]).value
        # ):
        #     return None
        # else:
        return data[nearest].value


def _write_cache_files(files):
    """
    Write a LAL-format cache file, ``cache/{detector}.cache``, for each detector.

    Parameters
    ----------
    files : dict
      The names of the files in ``frames/``, indexed by detector name.
    """
    os.makedirs("cache", exist_ok=True)
    for detector, frame_files in files.items():
        cache_string = ""
        for frame_file in frame_files:
            cf = frame_file.split(".")[0].split("-")
            path = os.path.abspath(os.path.join("frames", frame_file))
            cache_string += f"{cf[0]}\t{cf[1]}\t{cf[2]}\t{cf[3]}\tfile://localhost{path}\n"
        with open(os.path.join("cache", f"{detector}.cache"), "w") as cache_file:
            cache_file.write(cache_string)


def get_data_frames_private(
    types, start, end, download=False, host="datafind.igwn.org", write_cache=True
):
    """
    Gather data frames which are not available via GWOSC.

    Parameters
    ----------
    types : list
      The list of frame types to search for.
    start : int
      The starting GPS time.
    end : int
      The ending GPS time.
    download : bool, optional
      Choose whether to download the frame files, or
      simply return the URL.
      Defaults to False (will not download the files.)
    host : str, optional
      The datafind server to query.
    write_cache : bool, optional
      Write cache files for downloaded frames. Defaults to True.

    Returns
    -------
    urls : dict
      The dictionary of urls indexed by the detector name.
    files : dict
      The dictionary of downloaded files indexed by detector name.
    """

    urls = {}
    files = {}
    detectors = [type.split(":")[0] for type in types]
    logger.info(f"Searching {host} for frame types {types} from {start} to {end}")
    with Session() as sess:
        sess.mount("osdf://", PelicanAdapter("osdf"))
        for ifo, type in zip(detectors, types):
            urls[ifo] = find_urls(
                ifo[0],
                type.split(":")[-1],
                start,
                end,
                host=host,
                session=sess,
                urltype="osdf",
            )
    for ifo, det_urls in urls.items():
        if not det_urls:
            logger.warning(f"No frames found for {ifo} between {start} and {end}")
        logger.info(f"{ifo}: found {len(det_urls)} frame URL(s)")
        logger.debug(f"{ifo} URLs: {det_urls}")
    if download:
        for ifo, det_urls in urls.items():
            files[ifo] = []
            for url in det_urls:
                files[ifo].append(download_file(url, directory="frames"))
        if write_cache:
            _write_cache_files(files)
    return urls, files


def _cached_gwosc_frames(detector, start, end, duration):
    """
    Find GWOSC frames for ``detector`` already present in ``frames/`` that
    cover ``[start, end]`` with at least the requested ``duration``.

    Lets a repeat request for the same window reuse what's on disk instead
    of re-querying GWOSC - notably, an HTCondor-submitted job has no network
    access of its own, so this is what allows it to pick up a frame that was
    pre-fetched outside the job.
    """
    matches = []
    for path in sorted(glob.glob(os.path.join("frames", f"{detector[0]}-{detector}_*.gwf"))):
        filename = os.path.basename(path)
        stem = filename.rsplit(".", 1)[0]
        try:
            frame_start = int(stem.split("-")[-2])
            frame_duration = int(stem.split("-")[-1])
        except (IndexError, ValueError):
            continue
        if frame_start <= start and (frame_start + frame_duration) >= end and frame_duration >= duration:
            matches.append(filename)
    return matches


def get_data_frames_gwosc(detectors, start, end, duration):
    """
    Get data frames from GWOSC.
    """
    urls = {}
    files = {}
    for detector in detectors:
        cached = _cached_gwosc_frames(detector, start, end, duration)
        if cached:
            logger.info(f"Using already-downloaded GWOSC frame(s) for {detector}: {cached}")
            urls[detector] = []
            files[detector] = cached
            continue

        logger.info(f"Querying GWOSC for {detector} frames from {start} to {end}")
        det_urls = get_urls(
            detector=detector, start=start, end=end, sample_rate=16384, format="gwf"
        )
        logger.debug(f"GWOSC returned {len(det_urls)} URL(s) for {detector}")
        det_urls_dur = []
        det_files = []
        for url in det_urls:
            duration_u = int(url.split("/")[-1].split(".")[0].split("-")[-1])
            filename = url.split("/")[-1]
            if duration_u >= duration:
                det_urls_dur.append(url)
                download_file(url)
                det_files.append(filename)
        if not det_files:
            logger.warning(
                f"No GWOSC frames for {detector} with duration >= {duration} s "
                f"covering {start}-{end}"
            )
        urls[detector] = det_urls_dur
        files[detector] = det_files

    _write_cache_files(files)

    logger.info("Frames found")
    for det, url in files.items():
        logger.info(f"{det}: {url[0] if url else 'no frames'}")
    return urls, files
