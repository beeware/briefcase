from __future__ import annotations

import datetime
from collections.abc import Collection
from typing import TYPE_CHECKING

from briefcase.config import DraftAppConfig, FinalizedAppConfig
from briefcase.integrations.xcode import Xcode

if TYPE_CHECKING:
    from briefcase.commands.base import BaseCommand

    _MixinBase = BaseCommand
else:
    _MixinBase = object

DEFAULT_OUTPUT_FORMAT = "Xcode"


class iOSMixin(_MixinBase):
    platform = "iOS"
    supported_host_os: Collection[str] = {"Darwin"}
    supported_host_os_reason = (
        "iOS applications require Xcode, which is only available on macOS."
    )
    # 0.3.20 introduced PEP 730-style dynamic libraries.
    platform_target_version: str | None = "0.3.20"
    min_iOS_version = "17.0"

    def verify_tools(self):
        # In April each year, the iOS App Store requires that apps submitted to
        # the iOS App Store are built with the SDK that was released the
        # previous year (but has the *current* year number). For example,
        # iOS/Xcode 26 was released in September 2025; in April 2026, all apps
        # had to be built against the iOS 26 SDK.
        now = datetime.datetime.now(tz=datetime.UTC)
        major = now.year % 100
        if now.month < 4:
            major = major - 1
        Xcode.verify(self.tools, min_version=f"{major}.0")

        # Verify superclass tools *after* xcode. This ensures we get the
        # git check *after* the xcode check.
        super().verify_tools()

    def finalize_app_config(self, app: DraftAppConfig, **kwargs) -> FinalizedAppConfig:
        """Finalize the application config."""
        # Ensure that the app has a min_os_version
        if not getattr(app, "min_os_version", None):
            app.min_os_version = self.min_iOS_version

        # Ensure that the min_os_version value is a string with exactly 1
        # decimal point; 27 -> "27.0"; "15.1.2" -> "15.1"
        app.min_os_version = ".".join([*str(app.min_os_version).split("."), "0"][:2])

        return super().finalize_app_config(app, **kwargs)
