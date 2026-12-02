"""
Manager for the asimov-data repository.

This module downloads, caches and reads blueprints from the asimov-data
repository. The repository is fetched as a snapshot over GitLab's REST API,
so neither git nor any credentials are needed.
"""

import os
import tarfile
import tempfile
import logging
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import quote, urlparse

import requests
import yaml

logger = logging.getLogger("gwdata.repository")


class AsimovDataRepository:
    """
    Manages a local cache of asimov-data blueprints.

    The repository is downloaded to ~/.asimov/gwdata/asimov-data/ on first
    use, as a snapshot of its default branch fetched anonymously over
    GitLab's REST API. It is refreshed when it is more than
    ``UPDATE_INTERVAL`` old, or on demand, and only downloaded again if the
    branch has a new commit. Users can point at a local checkout instead by
    setting the ASIMOV_DATA_PATH environment variable; that directory is
    used as it is, and never downloaded or updated.

    Attributes:
        cache_dir: Base cache directory (~/.asimov/gwdata/)
        repo_dir: The cached copy of the repository
        project_url: Web URL of the GitLab project
        ref: The branch (or tag) to fetch
    """

    DEFAULT_PROJECT = "https://git.ligo.org/asimov/data"
    DEFAULT_REF = "main"
    UPDATE_INTERVAL = timedelta(days=7)  # Check for updates weekly
    TIMEOUT = 30  # seconds, for each HTTP request

    def __init__(self, project_url=None, ref=None, cache_dir=None):
        """
        Initialize the repository manager.

        Args:
            project_url: Web URL of the GitLab project (defaults to the
                official asimov/data repository)
            ref: Branch or tag to fetch (defaults to ``main``)
            cache_dir: Where to keep the cached copy (defaults to
                ~/.asimov/gwdata)
        """
        self.cache_dir = Path(cache_dir) if cache_dir else Path.home() / ".asimov" / "gwdata"
        self.repo_dir = self.cache_dir / "asimov-data"
        self.project_url = (project_url or self.DEFAULT_PROJECT).rstrip("/")
        self.ref = ref or self.DEFAULT_REF
        self.metadata_file = self.cache_dir / "metadata.yaml"

    @property
    def api_url(self):
        """The GitLab REST API URL for the project."""
        parsed = urlparse(self.project_url)
        project = quote(parsed.path.strip("/"), safe="")
        return f"{parsed.scheme}://{parsed.netloc}/api/v4/projects/{project}"

    def ensure_available(self, update=False):
        """
        Ensure the repository is available locally.

        Args:
            update: Check for a newer version now, even if the cache was
                refreshed recently

        Returns:
            Path to the repository directory
        """
        # Check for user override
        override_path = os.environ.get("ASIMOV_DATA_PATH")
        if override_path:
            override = Path(override_path)
            if not override.exists():
                logger.warning(
                    f"ASIMOV_DATA_PATH set to {override_path} but directory does not exist"
                )
            else:
                logger.info(f"Using asimov-data from: {override_path}")
                return override

        # Download if there is no cached copy yet
        if not self.repo_dir.exists():
            logger.info("Asimov-data repository not found locally, downloading...")
            try:
                self._download(self._latest_commit())
            except (requests.RequestException, tarfile.TarError, OSError, ValueError) as e:
                raise RuntimeError(
                    f"Could not download asimov-data from {self.project_url}: {e}. "
                    "Check your network connection, or set ASIMOV_DATA_PATH to a "
                    "local copy."
                ) from e
            return self.repo_dir

        # Update if requested or stale
        if update or self._needs_update():
            logger.info("Checking for updates to asimov-data...")
            self._update()

        return self.repo_dir

    def _get(self, url, **params):
        response = requests.get(url, params=params or None, timeout=self.TIMEOUT)
        response.raise_for_status()
        return response

    def _latest_commit(self):
        """The id of the latest commit on ``ref``."""
        response = self._get(f"{self.api_url}/repository/commits/{quote(self.ref, safe='')}")
        return response.json()["id"]

    def _download(self, commit):
        """
        Download a snapshot of the repository at ``commit`` and replace the
        cached copy with it.
        """
        response = self._get(f"{self.api_url}/repository/archive.tar.gz", sha=commit)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(dir=self.cache_dir) as tmp:
            archive = Path(tmp) / "snapshot.tar.gz"
            archive.write_bytes(response.content)
            extracted = Path(tmp) / "extracted"
            with tarfile.open(archive) as tar:
                # The "data" filter refuses absolute paths, links out of the
                # destination and special files.
                tar.extractall(extracted, filter="data")
            # GitLab archives contain a single top-level directory.
            tops = list(extracted.iterdir())
            if len(tops) != 1 or not tops[0].is_dir():
                raise ValueError("Unexpected layout in the asimov-data snapshot")

            # Swap the new copy in, keeping the old one until that succeeds.
            old = None
            if self.repo_dir.exists():
                old = Path(tmp) / "previous"
                self.repo_dir.rename(old)
            try:
                tops[0].rename(self.repo_dir)
            except OSError:
                if old is not None:
                    old.rename(self.repo_dir)
                raise

        logger.info(f"Downloaded asimov-data at {commit[:12]} to {self.repo_dir}")
        self._update_metadata(commit)

    def _update(self):
        """Refresh the cached copy if the branch has moved on."""
        try:
            commit = self._latest_commit()
            if commit == self._cached_commit():
                logger.info("asimov-data is up to date")
                self._update_metadata(commit)
            else:
                self._download(commit)
        except (requests.RequestException, tarfile.TarError, OSError, ValueError) as e:
            logger.warning(f"Failed to update asimov-data: {e}")
            logger.info("Continuing with cached version")

    def _read_metadata(self):
        with open(self.metadata_file, "r") as f:
            return yaml.safe_load(f) or {}

    def _cached_commit(self):
        try:
            return self._read_metadata().get("commit")
        except Exception:
            return None

    def _needs_update(self):
        """Check if repository needs updating based on metadata."""
        if not self.metadata_file.exists():
            return True

        try:
            metadata = self._read_metadata()
            last_update = datetime.fromisoformat(metadata.get("last_update", ""))
            return datetime.now() - last_update > self.UPDATE_INTERVAL
        except Exception as e:
            # If the last update time can't be read, staleness can't be
            # judged; refresh rather than never updating again.
            logger.debug(f"Could not read metadata: {e}")
            return True

    def _update_metadata(self, commit):
        """Record when the cache was last checked, and which commit it holds."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        metadata = {
            "last_update": datetime.now().isoformat(),
            "commit": commit,
            "project_url": self.project_url,
            "ref": self.ref,
        }
        with open(self.metadata_file, "w") as f:
            yaml.dump(metadata, f)

    def list_events(self, catalog=None):
        """
        List available event blueprints.

        Args:
            catalog: Filter by catalog (gwtc-2-1, gwtc-3, ias, or None for all)

        Returns:
            List of dicts with event information
        """
        repo = self.ensure_available()
        events_dir = repo / "events"

        if not events_dir.exists():
            logger.warning(f"Events directory not found in {repo}")
            return []

        events = []

        # Determine which catalogs to search
        if catalog:
            catalogs = [catalog]
        else:
            catalogs = ["gwtc-2-1", "gwtc-3", "ias"]

        for cat in catalogs:
            cat_dir = events_dir / cat
            if not cat_dir.exists():
                continue

            for event_file in cat_dir.glob("*.yaml"):
                # Skip bulk files
                if "events.yaml" in event_file.name:
                    continue

                try:
                    with open(event_file, "r") as f:
                        event_data = yaml.safe_load(f)

                    if event_data.get("kind") == "event":
                        events.append({
                            "name": event_data.get("name", event_file.stem),
                            "catalog": cat,
                            "file": event_file,
                            "time": event_data.get("event time"),
                            "ifos": event_data.get("interferometers", []),
                        })
                except Exception as e:
                    logger.debug(f"Could not parse {event_file}: {e}")

        # Events without a time (missing or null) sort last, rather than
        # breaking the comparison between floats and None.
        return sorted(
            events,
            key=lambda x: (x.get("time") is None, x.get("time") or 0),
        )

    def get_event(self, name):
        """
        Get event blueprint by name.

        Args:
            name: Event name (e.g., GW150914_095045)

        Returns:
            Dict with event data and file path, or None if not found
        """
        events = self.list_events()
        for event in events:
            if event["name"] == name:
                # Load full event data
                with open(event["file"], "r") as f:
                    event_data = yaml.safe_load(f)
                return {
                    "data": event_data,
                    "file": event["file"],
                    "catalog": event["catalog"],
                }
        return None

    def list_analyses(self, analysis_type=None):
        """
        List available analysis templates.

        Args:
            analysis_type: Only return analyses whose type or pipeline
                contains this text, case-insensitively (for example
                ``bilby``, ``rift``, ``pe-configurator`` or ``gwdata``).
                None returns every analysis.

        Returns:
            List of dicts with analysis information
        """
        repo = self.ensure_available()
        analyses_dir = repo / "analyses"

        if not analyses_dir.exists():
            logger.warning(f"Analyses directory not found in {repo}")
            return []

        analyses = []

        # Search in root analyses directory
        for analysis_file in analyses_dir.glob("*.yaml"):
            try:
                with open(analysis_file, "r") as f:
                    analysis_data = yaml.safe_load(f)

                if isinstance(analysis_data, list):
                    # Multiple analyses in one file
                    for item in analysis_data:
                        if item.get("kind") == "analysis":
                            analyses.append({
                                "name": item.get("name", analysis_file.stem),
                                "type": self._infer_type(item),
                                "file": analysis_file,
                                "pipeline": item.get("pipeline"),
                            })
                elif analysis_data.get("kind") == "analysis":
                    analyses.append({
                        "name": analysis_data.get("name", analysis_file.stem),
                        "type": self._infer_type(analysis_data),
                        "file": analysis_file,
                        "pipeline": analysis_data.get("pipeline"),
                    })
            except Exception as e:
                logger.debug(f"Could not parse {analysis_file}: {e}")

        # Search in subdirectories
        for subdir in analyses_dir.iterdir():
            if subdir.is_dir():
                for analysis_file in subdir.glob("*.yaml"):
                    try:
                        with open(analysis_file, "r") as f:
                            analysis_data = yaml.safe_load(f)

                        if analysis_data.get("kind") == "analysis":
                            analyses.append({
                                "name": analysis_data.get("name", analysis_file.stem),
                                "type": subdir.name,
                                "file": analysis_file,
                                "pipeline": analysis_data.get("pipeline"),
                            })
                    except Exception as e:
                        logger.debug(f"Could not parse {analysis_file}: {e}")

        # Filter by type if specified
        if analysis_type:
            wanted = analysis_type.lower()
            analyses = [
                a for a in analyses
                if wanted in str(a.get("type") or "").lower()
                or wanted in str(a.get("pipeline") or "").lower()
            ]

        return analyses

    def analysis_documents(self, path):
        """
        The analysis documents in a blueprint file.

        Handles multi-document YAML (``---``) and files holding a list of
        documents, which ``list_analyses`` can't index.
        """
        try:
            with open(path, "r") as f:
                loaded = list(yaml.safe_load_all(f))
        except (OSError, yaml.YAMLError) as e:
            logger.debug(f"Could not parse {path}: {e}")
            return []
        documents = []
        for item in loaded:
            items = item if isinstance(item, list) else [item]
            documents.extend(
                d for d in items if isinstance(d, dict) and d.get("kind") == "analysis"
            )
        return documents

    def analysis_index(self):
        """
        Map each analysis name in the repository to the blueprint files which
        define an analysis of that name.

        Names aren't unique across asimov-data (several templates are called
        ``get-priors`` or ``Prod0``), so each maps to a list.
        """
        root = self.ensure_available()
        index = {}
        for path in sorted((root / "analyses").rglob("*.y*ml")):
            for document in self.analysis_documents(path):
                if document.get("name"):
                    index.setdefault(document["name"], [])
                    if path not in index[document["name"]]:
                        index[document["name"]].append(path)
        return index

    def resolve_dependencies(self, files):
        """
        Work out which other blueprint files the given ones need.

        Follows the ``needs:`` of every analysis in ``files``, recursively.
        A need is satisfied if an analysis of that name is already being
        applied (in any of ``files``, including the same file, or in a
        dependency added earlier). Otherwise, if exactly one blueprint in the
        repository defines it, that file is added. If several do, or none, or
        the need is a condition rather than a name, nothing is added and a
        note says why.

        Args:
            files: The blueprint files the user chose, in order.

        Returns:
            (ordered, notes): ``ordered`` is a list of ``(path, needed_by)``
            pairs with every dependency before the analyses needing it;
            ``needed_by`` is None for the files the user chose, and otherwise
            names the analysis which needed it. ``notes`` is a list of
            ``(level, message)`` pairs, ``level`` being ``"info"`` or
            ``"warning"``.
        """
        index = self.analysis_index()
        root = self.ensure_available()
        chosen = [Path(f) for f in files]

        def names_in(path):
            return {d.get("name") for d in self.analysis_documents(path)}

        def label(path):
            try:
                return str(Path(path).relative_to(root / "analyses"))
            except ValueError:
                return str(path)

        provided = set()
        for path in chosen:
            provided |= names_in(path)

        ordered, notes, done, visiting = [], [], set(), set()

        def visit(path, needed_by):
            if path in done or path in visiting:
                return
            visiting.add(path)
            for document in self.analysis_documents(path):
                who = document.get("name", label(path))
                for need in document.get("needs") or []:
                    if not isinstance(need, str):
                        notes.append((
                            "warning",
                            f"{who} has a conditional dependency ({need!r}), which "
                            "can't be added automatically; check the project satisfies it.",
                        ))
                        continue
                    if need in provided:
                        continue
                    candidates = index.get(need, [])
                    if len(candidates) == 1:
                        provided.update(names_in(candidates[0]))
                        notes.append((
                            "info",
                            f"Adding {need} ({label(candidates[0])}), which {who} needs.",
                        ))
                        visit(candidates[0], who)
                    elif candidates:
                        notes.append((
                            "warning",
                            f"{who} needs {need}, which more than one blueprint defines ("
                            + ", ".join(label(c) for c in candidates)
                            + "); add the one you want with --analyses.",
                        ))
                    else:
                        notes.append((
                            "warning",
                            f"{who} needs {need}, which isn't in asimov-data; "
                            "make sure the project has it.",
                        ))
            visiting.discard(path)
            done.add(path)
            ordered.append((path, needed_by))

        for path in chosen:
            visit(path, None)
        return ordered, notes

    def get_analysis(self, name):
        """
        Get analysis blueprint by name.

        Args:
            name: Analysis name or file stem

        Returns:
            Dict with analysis data and file path, or None if not found
        """
        analyses = self.list_analyses()
        for analysis in analyses:
            if analysis["name"] == name or analysis["file"].stem == name:
                # Load full analysis data (including multi-document YAML)
                with open(analysis["file"], "r") as f:
                    # Use safe_load_all to handle multi-document YAML
                    docs = list(yaml.safe_load_all(f))
                    # If multiple documents, return all
                    if len(docs) > 1:
                        analysis_data = docs
                    else:
                        analysis_data = docs[0] if docs else None

                return {
                    "data": analysis_data,
                    "file": analysis["file"],
                    "type": analysis["type"],
                }
        return None

    def list_bundles(self):
        """
        List available analysis bundles.

        Returns:
            List of dicts with bundle information
        """
        repo = self.ensure_available()
        bundles_dir = repo / "analyses" / "bundles"

        if not bundles_dir.exists():
            logger.debug(f"Bundles directory not found in {repo}")
            return []

        bundles = []
        for bundle_file in bundles_dir.glob("*.yaml"):
            try:
                with open(bundle_file, "r") as f:
                    bundle_data = yaml.safe_load(f)

                if bundle_data and bundle_data.get("kind") == "analysisbundle":
                    bundles.append({
                        "name": bundle_data.get("name", bundle_file.stem),
                        "description": bundle_data.get("description", ""),
                        "comment": bundle_data.get("comment", ""),
                        "analyses": bundle_data.get("analyses", []),
                        "file": bundle_file,
                    })
            except Exception as e:
                logger.debug(f"Could not parse {bundle_file}: {e}")

        return bundles

    def get_bundle(self, name):
        """
        Get bundle by name or file stem.

        Args:
            name: Bundle name or file stem

        Returns:
            Dict with bundle data and file path, or None if not found
        """
        bundles = self.list_bundles()
        for bundle in bundles:
            if bundle["name"] == name or bundle["file"].stem == name:
                with open(bundle["file"], "r") as f:
                    bundle_data = yaml.safe_load(f)

                return {
                    "data": bundle_data,
                    "file": bundle["file"],
                    "name": bundle["name"],
                    "description": bundle.get("description", ""),
                    "analyses": bundle.get("analyses", []),
                }
        return None

    def list_defaults(self):
        """
        List available default configurations.

        Returns:
            List of dicts with default configuration information
        """
        repo = self.ensure_available()
        defaults_dir = repo / "defaults"

        if not defaults_dir.exists():
            logger.warning(f"Defaults directory not found in {repo}")
            return []

        defaults = []
        for default_file in defaults_dir.glob("*.yaml"):
            try:
                with open(default_file, "r") as f:
                    default_data = yaml.safe_load(f)

                defaults.append({
                    "name": default_file.stem,
                    "file": default_file,
                    "kind": default_data.get("kind", "configuration"),
                })
            except Exception as e:
                logger.debug(f"Could not parse {default_file}: {e}")

        return defaults

    def get_default(self, name):
        """
        Get default configuration by name.

        Args:
            name: Default name (e.g., production-pe, production-pe-priors)

        Returns:
            Path to the default file, or None if not found
        """
        defaults = self.list_defaults()
        for default in defaults:
            if default["name"] == name:
                return default["file"]
        return None

    @staticmethod
    def _infer_type(analysis_data):
        """Infer analysis type from pipeline name."""
        pipeline = (analysis_data.get("pipeline") or "").lower()
        if "bilby" in pipeline:
            return "bilby"
        elif "bayeswave" in pipeline:
            return "bayeswave"
        elif "rift" in pipeline:
            return "rift"
        else:
            return pipeline or "other"


# Singleton instance
_repository = None


def get_repository():
    """Get or create the global repository instance."""
    global _repository
    if _repository is None:
        _repository = AsimovDataRepository()
    return _repository
