"""Download vulkan-1.dll (the Vulkan loader) for the Windows build.

libmpv links against vulkan-1.dll. Old PCs whose graphics driver has no
Vulkan support don't have it, so libmpv fails to load. Shipping the loader
next to libmpv fixes that; Ember only plays audio, so Vulkan itself is
never used.
"""
import io
import re
import tarfile
import urllib.request

import zstandard

REPO = "https://repo.msys2.org/mingw/ucrt64/"
NAME = r"mingw-w64-ucrt-x86_64-vulkan-loader-[^\"<]*?-any\.pkg\.tar\.zst"

index = urllib.request.urlopen(REPO).read().decode()
pkg = sorted(set(re.findall(NAME, index)))[-1]
print("Using", pkg)
data = urllib.request.urlopen(REPO + pkg).read()
raw = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)).read()
with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
    dll = tar.extractfile("ucrt64/bin/vulkan-1.dll").read()
with open("vulkan-1.dll", "wb") as f:
    f.write(dll)
