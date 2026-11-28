# -*- coding: utf-8 -*-
# ==============================================================================
# Adaptive Underworld Recon Array (A.U.R.A.)
# Copyright (C) 2026 JeffTheNerdDev96
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
# ==============================================================================
"""Generate PyInstaller VSVersionInfo files with publisher metadata."""
import os
import re
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
SOURCE_DIR = os.path.dirname(TOOLS_DIR)
sys.path.insert(0, SOURCE_DIR)

from core.version import VERSION, PUBLISHER, PRODUCT_NAME


def parse_version_tuple(version: str) -> tuple[int, int, int, int]:
    """Extract the numeric (major, minor, patch, 0) tuple for Windows version fields."""
    match = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?", version.strip())
    if not match:
        return (0, 2, 0, 0)
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3)) if match.group(3) is not None else 0
    return (major, minor, patch, 0)


def write_version_file(path: str, file_description: str) -> str:
    """Write a PyInstaller-compatible version file and return its path."""
    filevers = parse_version_tuple(VERSION)
    ver_str = ".".join(str(part) for part in filevers)

    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={filevers},
    prodvers={filevers},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        u'040904B0',
        [StringStruct(u'CompanyName', u'{PUBLISHER}'),
        StringStruct(u'FileDescription', u'{file_description}'),
        StringStruct(u'FileVersion', u'{ver_str}'),
        StringStruct(u'InternalName', u'AURA'),
        StringStruct(u'LegalCopyright', u'Copyright (C) 2026 {PUBLISHER} - GNU AGPLv3'),
        StringStruct(u'OriginalFilename', u''),
        StringStruct(u'ProductName', u'{PRODUCT_NAME}'),
        StringStruct(u'ProductVersion', u'{VERSION}')])
      ]),
    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])
  ]
)
"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    return path


def version_file_for(description: str, name: str = "file_version_info.txt") -> str:
    """Return path to a generated version file under tools/build_temp."""
    out_dir = os.path.join(TOOLS_DIR, "build_temp")
    path = os.path.join(out_dir, name)
    return write_version_file(path, description)
