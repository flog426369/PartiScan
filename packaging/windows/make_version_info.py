"""PartiScan.exe properties (Details tab of the file explorer) for PyInstaller."""
import os
import sys

root, out, publisher = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, root)
from partiscan import __version__  # noqa: E402

nums = [int(x) for x in __version__.split(".")[:3]] + [0]
while len(nums) < 4:
    nums.append(0)
t = tuple(nums[:4])
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
                    date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040C04B0', [
      StringStruct('CompanyName', {publisher!r}),
      StringStruct('FileDescription', 'PartiScan - reconnaissance de partitions'),
      StringStruct('FileVersion', {__version__!r}),
      StringStruct('InternalName', 'PartiScan'),
      StringStruct('LegalCopyright', '© 2026 Flog426369. Licence AGPL-3.0-or-later'),
      StringStruct('OriginalFilename', 'PartiScan.exe'),
      StringStruct('ProductName', 'PartiScan'),
      StringStruct('ProductVersion', {__version__!r})])]),
    VarFileInfo([VarStruct('Translation', [0x040C, 1200])])
  ]
)
""")
print(".".join(map(str, t)))
