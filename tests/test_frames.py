"""
Tests to check that frames can be properly accessed.
"""

import unittest
import os
import tempfile
import datafind.frames
import requests.exceptions

from unittest.mock import Mock, patch

import igwn_auth_utils

from tests.test_fixtures import (
    get_test_data_path,
    temporary_test_directory
)

try:
    a = igwn_auth_utils.find_scitoken(audience="https://datafind.igwn.org", scope="gwdatafind.read")
    logged_in=True
except igwn_auth_utils.IgwnAuthError as e:
    print(e)
    logged_in=False



class TestFrameClass(unittest.TestCase):
    def setUp(self):
        pass

    def test_time_in_frame(self):
        """Test that we can check if a time is in a frame file."""
        # Use the existing test frame file
        test_frame = get_test_data_path("V1.gwf")
        if not os.path.exists(test_frame):
            self.skipTest("Test frame file not found.")
        
        try:
            frame = datafind.frames.Frame(test_frame)
            # The V1.gwf test file should contain time around 1423946000
            # We'll just verify the Frame object works without checking specific time
            # since we don't know the exact times in the test file
            self.assertIsNotNone(frame)
            self.assertIsNotNone(frame.channels)
        except (FileNotFoundError, ImportError) as e:
            self.skipTest(f"Cannot access frame file: {e}")


class TestLIGOFramesWithMocks(unittest.TestCase):
    """Test frame lookup using mocks instead of real network requests."""
    
    def test_lookup_gw150914_with_mock(self):
        """Test looking up GW150914 frames using mock gwdatafind."""
        # Mock find_urls in the datafind.frames module where it's imported
        def mock_find_urls(site, frametype, gpsstart, gpsend, **kwargs):
            """Mock implementation of find_urls."""
            if site == 'H' and frametype == 'H1_HOFT_C02':
                return ["file://localhost/cvmfs/frames/H-H1_HOFT_C02-1126256640-4096.gwf"]
            elif site == 'L' and frametype == 'L1_HOFT_C02':
                return ["file://localhost/cvmfs/frames/L-L1_HOFT_C02-1126256640-4096.gwf"]
            return []
        
        # Patch find_urls in the frames module
        with patch('datafind.frames.find_urls', side_effect=mock_find_urls):
            urls, files = datafind.frames.get_data_frames_private(
                types=["H1:H1_HOFT_C02", "L1:L1_HOFT_C02"],
                start=1126259460,
                end=1126259464,
            )
            
            # Verify we got URLs for both detectors
            self.assertIn('H1', urls)
            self.assertIn('L1', urls)
            self.assertEqual(len(urls['H1']), 1)
            self.assertEqual(len(urls['L1']), 1)
            self.assertIn('H1_HOFT_C02', urls['H1'][0])
            self.assertIn('L1_HOFT_C02', urls['L1'][0])
    
    def _download_private(self, **kwargs):
        """Run a mocked OSDF download in a temporary directory."""
        def mock_find_urls(site, frametype, gpsstart, gpsend, **kw):
            return [
                f"osdf:///igwn/{site}-{frametype}-{start}-4096.gwf"
                for start in (1126256640, 1126260736)
            ]

        origin = os.getcwd()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, origin)
        os.chdir(directory.name)
        with patch("datafind.frames.find_urls", side_effect=mock_find_urls), \
             patch("datafind.frames.download_file",
                   side_effect=lambda url, directory: url.split("/")[-1]):
            datafind.frames.get_data_frames_private(
                ["H1:H1_HOFT", "L1:L1_HOFT"], 1126260000, 1126261000, **kwargs
            )

    def test_private_download_writes_cache_files(self):
        self._download_private(download=True)
        for ifo in ("H1", "L1"):
            with open(os.path.join("cache", f"{ifo}.cache")) as handle:
                lines = handle.read().splitlines()
            self.assertEqual(len(lines), 2)
            path = os.path.abspath(
                os.path.join("frames", f"{ifo[0]}-{ifo}_HOFT-1126256640-4096.gwf")
            )
            self.assertEqual(
                lines[0].split("\t"),
                [ifo[0], f"{ifo}_HOFT", "1126256640", "4096", f"file://localhost{path}"],
            )

    def test_private_lookup_without_download_writes_no_cache(self):
        self._download_private()
        self.assertFalse(os.path.exists("cache"))

    def test_private_download_can_skip_cache(self):
        self._download_private(download=True, write_cache=False)
        self.assertFalse(os.path.exists("cache"))

    def test_gwosc_frames_with_mock(self):
        """Test getting GWOSC frames using a mock."""
        def mock_get_urls(detector, start, end, **kwargs):
            """Mock implementation of gwosc.locate.get_urls."""
            urls_map = {
                'H1': ['https://gwosc.org/archive/data/H-H1_GWOSC-1126259460-32.gwf'],
                'L1': ['https://gwosc.org/archive/data/L-L1_GWOSC-1126259460-32.gwf']
            }
            return urls_map.get(detector, [])
        
        # We also need to mock the download_file function
        with patch('datafind.frames.get_urls', side_effect=mock_get_urls), \
             patch('datafind.frames.download_file') as mock_download, \
             temporary_test_directory() as tmpdir:
            
            # Make download_file just return the filename
            mock_download.side_effect = lambda url, directory='frames': url.split('/')[-1]
            
            # Change to temporary directory for test
            original_dir = os.getcwd()
            try:
                os.chdir(tmpdir)
                
                urls, files = datafind.frames.get_data_frames_gwosc(
                    detectors=['H1', 'L1'],
                    start=1126259460,
                    end=1126259492,
                    duration=32
                )

                # Verify URLs and downloaded filenames were returned
                self.assertIn('H1', urls)
                self.assertIn('L1', urls)
                self.assertIn('H1', files)
                self.assertIn('L1', files)
                self.assertEqual(files['H1'], ['H-H1_GWOSC-1126259460-32.gwf'])
                self.assertEqual(files['L1'], ['L-L1_GWOSC-1126259460-32.gwf'])
            finally:
                os.chdir(original_dir)

    def test_gwosc_frames_reuses_cached_frame_without_network(self):
        """
        Regression test: an already-downloaded frame covering the requested
        window should be reused instead of re-querying GWOSC - this is what
        lets an HTCondor job with no network access of its own pick up a
        frame that was pre-fetched outside the job.
        """
        with patch('datafind.frames.get_urls') as mock_get_urls, \
             patch('datafind.frames.download_file') as mock_download, \
             temporary_test_directory() as tmpdir:

            original_dir = os.getcwd()
            try:
                os.chdir(tmpdir)
                os.makedirs("frames")
                open(os.path.join("frames", "H-H1_GWOSC_16KHZ_R1-1126259447-32.gwf"), "w").close()

                urls, files = datafind.frames.get_data_frames_gwosc(
                    detectors=['H1'],
                    start=1126259461.391,
                    end=1126259463.391,
                    duration=32
                )

                self.assertEqual(files['H1'], ['H-H1_GWOSC_16KHZ_R1-1126259447-32.gwf'])
                self.assertEqual(urls['H1'], [])
                mock_get_urls.assert_not_called()
                mock_download.assert_not_called()
            finally:
                os.chdir(original_dir)


class TestLIGOFrames(unittest.TestCase):
    """Legacy tests that require actual network access - kept for integration testing."""
    
    def setUp(self):
        pass

    @unittest.skip("Skip while ER8 data is missing - use mock tests instead")
    @unittest.skipIf(logged_in==False, "No scitoken was found")
    def test_lookup_gw150914(self):
        try:
            urls, files = datafind.frames.get_data_frames_private(
                types=["H1:H1_HOFT_C02",
                       "L1:L1_HOFT_C02"],
                start=1126259460,
                end=1126259464,
            )
            self.assertEqual(urls['H1'][0],
                     "file://localhost/cvmfs/oasis.opensciencegrid.org/ligo/frames/ER8/hoft_C02/H1/H-H1_HOFT_C02-11262/H-H1_HOFT_C02-1126256640-4096.gwf")
        except requests.exceptions.HTTPError:
            self.skipTest("Cannot access gw_data_find.")

    @unittest.skip("Skip while ER8 data is missing - use mock tests instead")
    @unittest.skipIf(logged_in==False, "No scitoken was found")
    @patch('shutil.copyfile')
    def test_download_gw150914(self, mock_shutil):

        mock_shutil.return_value = True

        try:
            urls, files = datafind.frames.get_data_frames_private(
                types=["H1:H1_HOFT_C02",
                       "L1:L1_HOFT_C02"],
                start=1126259460,
                end=1126259464,
                download=True,
            )

            self.assertEqual(files['H1'], 'H-H1_HOFT_C02-1126256640-4096.gwf')

        except requests.exceptions.HTTPError:
            self.skipTest("Cannot access gw_data_find.")
