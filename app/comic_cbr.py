"""Convert a publisher's RAR comic into a bounded image-only CBZ."""
import io
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE = 900 * 1024 * 1024
MAX_TOTAL = 1500 * 1024 * 1024
MAX_PAGE = 32 * 1024 * 1024
MAX_PAGES = 400
MAGIC = (b'Rar!\x1a\x07\x00', b'Rar!\x1a\x07\x01\x00')
FORMATS = {'jpg':('JPEG','image/jpeg'),'jpeg':('JPEG','image/jpeg'),
           'png':('PNG','image/png'),'gif':('GIF','image/gif'),'webp':('WEBP','image/webp')}


def archive_kind(path):
    with path.open('rb') as f:
        magic=f.read(8)
    if magic.startswith(MAGIC[0]):return 'rar'
    if magic.startswith(MAGIC[1]):return 'rar5'
    raise ValueError('Comic source did not return a RAR archive')


def natural(name):
    return tuple((1,int(s)) if s.isascii() and s.isdecimal() else (0,s)
                 for s in re.split(r'([0-9]+)',name.casefold()))


def convert(source, dest, expected, check=lambda:None):
    args=[sys.executable,str(Path(__file__).resolve()),str(source),str(dest),str(expected)]
    deadline=time.monotonic()+240
    with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
        try:
            while proc.poll() is None:
                check()
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    raise subprocess.TimeoutExpired(args,240)
                try:
                    proc.wait(timeout=min(.25,remaining))
                except subprocess.TimeoutExpired:
                    pass
            check()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        if proc.returncode:
            raise ValueError('CBR could not be converted to a complete comic')


def _convert(source, dest, expected):
    import libarchive
    from PIL import Image
    if not 2<=expected<=MAX_PAGES or source.stat().st_size>MAX_ARCHIVE:
        raise ValueError('Comic exceeds archive limits')
    kind=archive_kind(source)
    def entries(arc):
        for count,entry in enumerate(arc,1):
            name=entry.pathname
            if count>600 or not isinstance(name,str) or len(name)>250 or '\\' in name or ':' in name:
                raise ValueError('Invalid comic archive member')
            path=PurePosixPath(name)
            if path.is_absolute() or '..' in path.parts or entry.issym or entry.islnk or entry.linkpath:
                raise ValueError('Invalid comic archive member')
            if entry.isdir:continue
            if not entry.isreg:raise ValueError('Invalid comic archive member')
            ext=path.suffix.lower().lstrip('.')
            if ext not in FORMATS:continue
            if not 0<entry.size<=MAX_PAGE:raise ValueError('Comic page exceeds size limit')
            yield name,ext,entry
    with libarchive.file_reader(str(source),format_name=kind,filter_name='none') as arc:
        indexes={}
        total=0
        for name,ext,entry in entries(arc):
            key=natural(name)
            if key in indexes or len(indexes)>=expected:raise ValueError('Duplicate or extra comic page')
            total+=entry.size
            if total>MAX_TOTAL:raise ValueError('Comic exceeds decoded size limit')
            indexes[key]=ext
    if len(indexes)!=expected:raise ValueError('Incomplete comic archive')
    order={k:n for n,k in enumerate(sorted(indexes),1)}
    with libarchive.file_reader(str(source),format_name=kind,filter_name='none') as arc, zipfile.ZipFile(dest,'x') as out:
        for name,ext,entry in entries(arc):
            raw=bytearray()
            for block in entry.get_blocks(65536):
                if len(raw)+len(block)>entry.size:raise ValueError('Invalid comic page size')
                raw.extend(block)
            if len(raw)!=entry.size:raise ValueError('Incomplete comic page')
            with Image.open(io.BytesIO(raw),formats=[FORMATS[ext][0]]) as image:
                w,h=image.size
                if not 0<w*h<=32_000_000 or max(w,h)>12000:raise ValueError('Comic page exceeds image limits')
                image.verify()
            canonical='jpg' if ext=='jpeg' else ext
            out.writestr(f'{order[natural(name)]:04d}.{canonical}',raw)


def pages(archive, expected):
    found={}
    for entry in archive.infolist():
        match=re.fullmatch(r'([0-9]{4})\.(jpg|png|gif|webp)',entry.filename)
        if not match or entry.flag_bits&1 or not 0<entry.file_size<=MAX_PAGE:
            raise ValueError('Invalid saved comic page')
        n=int(match[1])
        if n in found:raise ValueError('Duplicate saved comic page')
        found[n]=(entry,FORMATS[match[2]][1])
    if set(found)!=set(range(1,expected+1)):
        raise ValueError('Incomplete saved comic')
    return found


if __name__=='__main__':
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(800*1024*1024,800*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU,(180,180))
    resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_TOTAL+1024*1024,MAX_TOTAL+1024*1024))
    _convert(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
