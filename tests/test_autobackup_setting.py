# SPDX-License-Identifier: Apache-2.0
"""``HWPX_AUTOMATION_AUTOBACKUP`` reaches every storage that saves documents (#293).

The server's storage and the in-process runtime's ops used to be built with ``auto_backup=False``
whatever the setting said, while the README promises a ``.bak`` by default.
"""

from __future__ import annotations

import pytest

from hwpx_automation.configuration import auto_backup_enabled
from hwpx_automation.runtime_services import RuntimeServices


@pytest.mark.parametrize(("value", "expected"), [(None, True), ("1", True), ("0", False)])
def test_the_setting_is_read_with_its_documented_default(monkeypatch, value, expected) -> None:
    monkeypatch.delenv("HWPX_MCP_AUTOBACKUP", raising=False)
    if value is None:
        monkeypatch.delenv("HWPX_AUTOMATION_AUTOBACKUP", raising=False)
    else:
        monkeypatch.setenv("HWPX_AUTOMATION_AUTOBACKUP", value)
    assert auto_backup_enabled() is expected
    assert RuntimeServices().ops.storage._auto_backup is expected


def test_the_server_storage_follows_the_setting(monkeypatch) -> None:
    import hwpx_automation.server as server

    built: list[object] = []

    def recording(*args, **kwargs):
        built.append(kwargs.get("auto_backup"))
        raise SystemExit(0)  # stop before the server starts

    monkeypatch.setattr(server, "LocalDocumentStorage", recording)
    monkeypatch.setenv("HWPX_AUTOMATION_AUTOBACKUP", "0")
    with pytest.raises(SystemExit):
        server.main(["--transport", "stdio"])
    assert built == [False]
