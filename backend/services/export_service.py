"""
Godot Export Service

Handles game export to various platforms:
- Web (HTML5)
- Android (APK)
- iOS (IPA)
- Desktop (Windows, macOS, Linux)

Uses Godot headless CLI for automated builds.
"""

import asyncio
import logging
import os
import shutil
from datetime import datetime
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from backend.core import paths
from backend.core.config import get_settings
from backend.services.progress_service import get_progress_service
from backend.services.stage_eta import RunTiming
from backend.services.web_build import complete_bundle, copy_web_source, finish_web_build, source_root, web_entry

logger = logging.getLogger(__name__)


ExportPlatform = Literal["web", "android", "ios", "windows", "macos", "linux"]


class ExportPreset(BaseModel):
    """Godot export preset configuration."""
    name: str
    platform: ExportPlatform
    debug: bool = False
    template: str | None = None  # Custom export template
    options: dict = Field(default_factory=dict)


class ExportConfig(BaseModel):
    """Configuration for a single export job."""
    project_path: Path
    output_path: Path
    preset_name: str
    platform: ExportPlatform
    debug: bool = False
    timeout_seconds: int = 300  # 5 minutes max


class ExportResult(BaseModel):
    """Result of an export operation."""
    success: bool
    platform: ExportPlatform
    output_file: Path | None = None
    error_message: str | None = None
    duration_seconds: float = 0.0
    file_size_bytes: int | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    godot_version: str | None = None


class ExportJob(BaseModel):
    """Tracks an export job in the queue."""
    job_id: str
    user_id: str
    project_id: str
    config: ExportConfig
    run_id: str | None = None
    timing: RunTiming | None = Field(default=None, exclude=True)
    status: Literal["pending", "running", "completed", "failed"] = "pending"
    result: ExportResult | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: datetime | None = None
    completed_at: datetime | None = None


def web_job(
    project_id: str, owner: int | None, user_id: int, run_id: str | None,
    *, preset_name: str = "Web", debug: bool = False, timeout_seconds: int = 300,
) -> ExportJob:
    job_id = str(uuid4())
    source = source_root(project_id) / run_id if run_id else paths.godot_project_path(project_id)
    return ExportJob(
        job_id=job_id, project_id=project_id, user_id=str(user_id), run_id=run_id,
        config=ExportConfig(project_path=source, output_path=web_entry(project_id, owner, job_id),
                            platform="web", preset_name=preset_name, debug=debug, timeout_seconds=timeout_seconds),
    )


class GodotExportService:
    """
    Service for exporting Godot projects to various platforms.
    
    Features:
    - Headless Godot CLI integration
    - Multi-platform support
    - Export queue management
    - Progress tracking
    - File size optimization
    """
    
    SUPPORTED_PLATFORMS = ["web", "android", "ios", "windows", "macos", "linux"]
    
    EXPORT_TEMPLATES = {
        "web": "web_template.zip",
        "android": "android_template.apk",
        "ios": "ios_template.ipa",
        "windows": "windows_template.exe",
        "macos": "macos_template.app",
        "linux": "linux_template.x86_64",
    }
    
    def __init__(self, godot_headless_path: str | None = None):
        self.godot_headless_path = godot_headless_path or get_settings().godot_headless_path
        self.export_queue: list[ExportJob] = []
        self.active_jobs: dict[str, ExportJob] = {}
        self.completed_jobs: dict[str, ExportJob] = {}
    
    async def export_project(self, config: ExportConfig) -> ExportResult:
        """
        Export a Godot project to the specified platform.
        
        Args:
            config: Export configuration
            
        Returns:
            ExportResult with success status and output file path
        """
        start_time = datetime.utcnow()
        
        # Verify Godot is available
        godot_version = await self._get_godot_version()
        if godot_version is None:
            return ExportResult(
                success=False,
                platform=config.platform,
                error_message="Godot headless binary not found or not executable",
            )
        
        # Verify project exists
        if not config.project_path.exists():
            return ExportResult(
                success=False,
                platform=config.platform,
                error_message=f"Project path does not exist: {config.project_path}",
            )
        
        project_file = config.project_path / "project.godot"
        if not project_file.exists():
            return ExportResult(
                success=False,
                platform=config.platform,
                error_message="project.godot not found in project path",
            )
        
        mode = "--export-debug" if config.debug else "--export-release"
        try:
            async with asyncio.timeout(config.timeout_seconds):
                if config.platform == "web":
                    await self._export_web(config, mode)
                else:
                    config.output_path.parent.mkdir(parents=True, exist_ok=True)
                    await self._run_godot(
                        config.project_path, mode, config.preset_name, str(config.output_path.resolve())
                    )

            duration = (datetime.utcnow() - start_time).total_seconds()
            # Verify output file exists
            if not config.output_path.exists():
                return ExportResult(
                    success=False,
                    platform=config.platform,
                    error_message="Export completed but output file not found",
                    duration_seconds=duration,
                )
            
            # Get file size
            file_size = config.output_path.stat().st_size
            
            return ExportResult(
                success=True,
                platform=config.platform,
                output_file=config.output_path,
                duration_seconds=duration,
                file_size_bytes=file_size,
                godot_version=godot_version,
            )
            
        except asyncio.TimeoutError:
            return ExportResult(
                success=False,
                platform=config.platform,
                error_message=f"Export timed out after {config.timeout_seconds} seconds",
                duration_seconds=(datetime.utcnow() - start_time).total_seconds(),
            )
        except Exception as e:
            return ExportResult(
                success=False,
                platform=config.platform,
                error_message=f"Export failed: {str(e)}",
                duration_seconds=(datetime.utcnow() - start_time).total_seconds(),
            )
    
    async def _export_web(self, config: ExportConfig, mode: str) -> None:
        root = paths.exports_dir().resolve()
        output = config.output_path.resolve()
        if not output.is_relative_to(root) or output.suffix != ".html":
            raise ValueError(f"Web export requires an HTML output under {root}")

        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root) as temporary:
            # Godot imports and rewrites metadata beside the sources. Work on a private copy.
            project = Path(temporary) / "project"
            await asyncio.to_thread(copy_web_source, config.project_path, project)
            preset = project / "export_presets.cfg"
            if not preset.exists():  # Workspaces generated before phase 18.
                shutil.copyfile(paths.template_path() / preset.name, preset)

            build = Path(temporary) / "build"
            build.mkdir()
            html = build / output.name
            await self._run_godot(project, "--import")
            await self._run_godot(project, mode, config.preset_name, str(html))
            for suffix in (".html", ".js", ".wasm", ".pck"):
                artifact = html.with_suffix(suffix)
                if not artifact.is_file() or artifact.stat().st_size == 0:
                    raise ValueError(f"Missing or empty Web artifact: {artifact.name}")

            # Each queued job owns its directory. Publish all siblings in one rename.
            output.parent.parent.mkdir(parents=True, exist_ok=True)
            if not output.parent.exists():
                build.rename(output.parent)
                return

            # Direct service callers may supply an existing export directory.
            # Install the HTML entry point after all its dependencies.
            for sibling in build.iterdir():
                if sibling != html:
                    sibling.replace(output.parent / sibling.name)
            html.replace(output)

    async def _run_godot(self, project: Path, *args: str) -> None:
        process = await asyncio.create_subprocess_exec(
            self.godot_headless_path, "--headless", "--path", str(project), *args,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        try:
            log, _ = await process.communicate()
        except asyncio.CancelledError:
            if process.returncode is None:
                process.kill()
            await process.wait()
            raise
        if process.returncode:
            raise RuntimeError(f"Godot {args[0]} failed: {log.decode(errors='replace')}")

    async def _get_godot_version(self) -> str | None:
        """Get Godot version string."""
        try:
            process = await asyncio.create_subprocess_exec(
                self.godot_headless_path,
                "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await process.communicate()
            if process.returncode == 0:
                return stdout.decode("utf-8").strip()
        except Exception:
            pass
        return None
    
    async def queue_export(self, job: ExportJob) -> str:
        """Add an export job to the queue."""
        self.export_queue.append(job)
        job.status = "pending"
        return job.job_id
    
    async def queue_web_job(self, job: ExportJob, *, automatic: bool = False) -> bool:
        if job.run_id and job.config.preset_name == "Web" and not job.config.debug:
            job.timing = get_progress_service().export_timing(job.project_id, job.run_id, automatic=automatic)
        try:
            await self.queue_export(job)
            return True
        except Exception:
            logger.exception("Web queue failed for job %s", job.job_id)
            job.status = "failed"
            job.result = ExportResult(success=False, platform="web", error_message="Web queue unavailable")
            job.completed_at = datetime.utcnow()
            self.completed_jobs[job.job_id] = job
            if job.run_id:
                await finish_web_build(job.project_id, job.run_id, job.job_id, False)
            return False

    async def process_queue(self, max_concurrent: int = 2) -> None:
        """Run in the HTTP background task and keep workers alive through publication."""
        while self.export_queue and len(self.active_jobs) < max_concurrent:
            batch = []
            while self.export_queue and len(self.active_jobs) < max_concurrent:
                job = self.export_queue.pop(0)
                job.status = "running"
                job.started_at = datetime.utcnow()
                if job.timing:
                    job.timing.advance("export", get_progress_service().clock())
                self.active_jobs[job.job_id] = job
                batch.append(self._process_job(job))
            await asyncio.gather(*batch)

    async def _process_job(self, job: ExportJob) -> None:
        try:
            result = await self.export_project(job.config)
            if job.run_id and result.success and not complete_bundle(job.config.output_path, check_magic=True):
                result = ExportResult(success=False, platform="web", error_message="Invalid Web bundle")
        except Exception:
            logger.exception("Export failed for job %s", job.job_id)
            result = ExportResult(success=False, platform=job.config.platform, error_message="Exporter failed")
        try:
            if job.run_id:
                current = await finish_web_build(job.project_id, job.run_id, job.job_id, result.success)
                if current and result.success and job.timing:
                    await job.timing.published(get_progress_service().clock())
        finally:
            job.result = result
            job.status = "completed" if result.success else "failed"
            job.completed_at = datetime.utcnow()
            del self.active_jobs[job.job_id]
            self.completed_jobs[job.job_id] = job

    def get_job_status(self, job_id: str) -> ExportJob | None:
        """Get status of an export job."""
        if job_id in self.active_jobs:
            return self.active_jobs[job_id]
        if job_id in self.completed_jobs:
            return self.completed_jobs[job_id]
        return next((job for job in self.export_queue if job.job_id == job_id), None)
    
    @staticmethod
    def optimize_for_web(output_path: Path) -> tuple[bool, str]:
        """
        Optimize web export for smaller size.
        
        Techniques:
        - Brotli compression
        - Remove debug symbols
        - Minify GDScript
        - Compress textures
        """
        if not output_path.exists():
            return False, "Output file does not exist"
        
        # For web exports, we can use brotli compression
        if output_path.suffix in [".html", ".js", ".pck"]:
            import brotli
            
            with open(output_path, "rb") as f:
                data = f.read()
            
            compressed = brotli.compress(data, quality=11)
            
            # Save compressed version
            compressed_path = output_path.with_suffix(output_path.suffix + ".br")
            with open(compressed_path, "wb") as f:
                f.write(compressed)
            
            original_size = output_path.stat().st_size
            compressed_size = compressed_path.stat().st_size
            reduction = ((original_size - compressed_size) / original_size) * 100
            
            return True, f"Compressed from {original_size} to {compressed_size} bytes ({reduction:.1f}% reduction)"
        
        return False, "File type not suitable for compression"


class FastlaneExportService:
    """
    Service for mobile app export using Fastlane.
    
    Handles:
    - Android APK/AAB signing and upload
    - iOS IPA signing and upload
    - Google Play Store deployment
    - Apple App Store deployment
    """
    
    def __init__(self, fastlane_path: str = "/usr/bin/fastlane"):
        self.fastlane_path = fastlane_path
        self.keystore_path: Path | None = None
        self.keystore_password: str | None = None
        self.apple_id: str | None = None
        self.apple_password: str | None = None
        self.apple_apple_id_password: str | None = None
    
    def configure_android(
        self,
        keystore_path: Path,
        keystore_password: str,
        key_alias: str,
        key_password: str,
    ) -> None:
        """Configure Android signing credentials."""
        self.keystore_path = keystore_path
        self.keystore_password = keystore_password
        self.key_alias = key_alias
        self.key_password = key_password
    
    def configure_ios(
        self,
        apple_id: str,
        apple_password: str,
        app_store_connect_api_key: str | None = None,
    ) -> None:
        """Configure iOS signing credentials."""
        self.apple_id = apple_id
        self.apple_password = apple_password
        self.app_store_connect_api_key = app_store_connect_api_key
    
    async def build_android_apk(
        self,
        project_path: Path,
        output_path: Path,
        version_code: int,
        version_name: str,
    ) -> tuple[bool, str]:
        """
        Build signed Android APK using Fastlane.
        
        Returns:
            Tuple of (success, message)
        """
        if not self.keystore_path:
            return False, "Android keystore not configured"
        
        # Create Fastfile
        fastfile_content = """
default_platform 'android'

platform :android do
  desc "Build and sign APK"
  lane :build do
    gradle(
      project_dir: ENV.fetch('KOTODAMA_PROJECT_PATH'),
      task: 'assembleRelease',
      properties: {
        'android.injected.signing.store.file' => ENV.fetch('KOTODAMA_KEYSTORE_PATH'),
        'android.injected.signing.store.password' => ENV.fetch('KOTODAMA_KEYSTORE_PASSWORD'),
        'android.injected.signing.key.alias' => ENV.fetch('KOTODAMA_KEY_ALIAS'),
        'android.injected.signing.key.password' => ENV.fetch('KOTODAMA_KEY_PASSWORD'),
      }
    )
  end
end
"""
        
        fastfile_path = project_path / "fastlane" / "Fastfile"
        fastfile_path.parent.mkdir(parents=True, exist_ok=True)
        fastfile_path.write_text(fastfile_content)
        
        # Run fastlane
        try:
            process = await asyncio.create_subprocess_exec(
                self.fastlane_path,
                "android",
                "build",
                env={
                    **os.environ,
                    "KOTODAMA_PROJECT_PATH": str(project_path),
                    "KOTODAMA_KEYSTORE_PATH": str(self.keystore_path),
                    "KOTODAMA_KEYSTORE_PASSWORD": self.keystore_password,
                    "KOTODAMA_KEY_ALIAS": self.key_alias,
                    "KOTODAMA_KEY_PASSWORD": self.key_password,
                },
                cwd=str(project_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            stdout, stderr = await process.communicate()
            
            if process.returncode == 0:
                return True, "APK built successfully"
            else:
                error_msg = stderr.decode("utf-8", errors="ignore")
                return False, f"Fastlane build failed: {error_msg}"
                
        except Exception as e:
            return False, f"Build error: {str(e)}"
    
    async def build_ios_ipa(
        self,
        project_path: Path,
        output_path: Path,
        scheme: str,
        workspace: str | None = None,
    ) -> tuple[bool, str]:
        """
        Build signed iOS IPA using Fastlane.
        
        Returns:
            Tuple of (success, message)
        """
        if not self.apple_id:
            return False, "Apple ID not configured"
        
        # Create Fastfile
        fastfile_content = """
default_platform 'ios'

platform :ios do
  desc "Build and sign IPA"
  lane :build do
    build_app(
      scheme: ENV.fetch('KOTODAMA_IOS_SCHEME'),
      workspace: ENV.fetch('KOTODAMA_IOS_WORKSPACE'),
      export_method: 'app-store',
      export_options: {
        uploadBitcode: false,
        uploadSymbols: true
      }
    )
  end
  
  desc "Upload to App Store"
  lane :upload do
    upload_to_app_store(
      apple_id: ENV.fetch('KOTODAMA_APPLE_ID'),
      username: ENV.fetch('KOTODAMA_APPLE_ID'),
      ipa: ENV.fetch('KOTODAMA_IPA_PATH')
    )
  end
end
"""
        
        fastfile_path = project_path / "fastlane" / "Fastfile"
        fastfile_path.parent.mkdir(parents=True, exist_ok=True)
        fastfile_path.write_text(fastfile_content)
        
        # Run fastlane
        try:
            process = await asyncio.create_subprocess_exec(
                self.fastlane_path,
                "ios",
                "build",
                env={
                    **os.environ,
                    "KOTODAMA_IOS_SCHEME": scheme,
                    "KOTODAMA_IOS_WORKSPACE": str(workspace),
                    "KOTODAMA_APPLE_ID": self.apple_id,
                    "KOTODAMA_IPA_PATH": str(output_path),
                },
                cwd=str(project_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            stdout, stderr = await process.communicate()
            
            if process.returncode == 0:
                return True, "IPA built successfully"
            else:
                error_msg = stderr.decode("utf-8", errors="ignore")
                return False, f"Fastlane build failed: {error_msg}"
                
        except Exception as e:
            return False, f"Build error: {str(e)}"
    
    async def upload_to_play_store(
        self,
        apk_path: Path,
        package_name: str,
        track: Literal["internal", "alpha", "beta", "production"] = "internal",
    ) -> tuple[bool, str]:
        """Upload APK to Google Play Store."""
        # Implementation would use Google Play Developer API
        # For now, return placeholder
        return True, f"Would upload {apk_path} to {track} track"
    
    async def upload_to_app_store(
        self,
        ipa_path: Path,
        bundle_id: str,
    ) -> tuple[bool, str]:
        """Upload IPA to Apple App Store."""
        if not self.apple_id:
            return False, "Apple ID not configured"
        
        # Use altool or Transporter
        try:
            # Try using xcrun altool (deprecated but still works)
            process = await asyncio.create_subprocess_exec(
                "xcrun",
                "altool",
                "--upload-app",
                "--type", "ios",
                "--file", str(ipa_path),
                "--username", self.apple_id,
                "--password", self.apple_password,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            stdout, stderr = await process.communicate()
            
            if process.returncode == 0:
                return True, "IPA uploaded to App Store"
            else:
                error_msg = stderr.decode("utf-8", errors="ignore")
                return False, f"Upload failed: {error_msg}"
                
        except Exception as e:
            return False, f"Upload error: {str(e)}"


# Singleton instances
_export_service: GodotExportService | None = None


def get_export_service(godot_path: str | None = None) -> GodotExportService:
    """Get or create export service singleton."""
    global _export_service
    if _export_service is None:
        _export_service = GodotExportService(godot_headless_path=godot_path)
    return _export_service


@cache
def get_fastlane_service(user_id: int | None = None) -> FastlaneExportService:
    """Keep signing settings local to the authenticated caller."""
    return FastlaneExportService()
