"""Read-only image lookup after folder reorganization; no page renumbering."""
from functools import lru_cache
from pathlib import Path, PureWindowsPath
import re

IMAGE_SUFFIXES={'.jpg','.jpeg','.png','.bmp','.tif','.tiff','.webp'}


def safe_path(root, name):
    root=Path(root).resolve();name=str(name).replace('\\','/')
    if not name or PureWindowsPath(name).drive or name.startswith('/') or any(p in ('','..','.') for p in name.split('/')):
        raise ValueError('source must be a relative path inside input')
    path=(root/name).resolve()
    if root not in path.parents:raise ValueError('source path escapes input')
    return path


@lru_cache(maxsize=8)
def image_index(root):
    root=Path(root).resolve();index={}
    for path in root.rglob('*'):
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            path=safe_path(root,path.relative_to(root).as_posix())
            index.setdefault(path.name.casefold(),[]).append(path)
    return index


def refresh_sources():
    image_index.cache_clear()


def resolve_source(root, name):
    """Exact paths win; old bare names require a unique relocated match.

    Missing sources return their safe original path so exists()/SkipTest and
    normal FileNotFoundError behavior remain available to callers.
    """
    root=Path(root).resolve();path=safe_path(root,name)
    if path.exists() or '/' in str(name).replace('\\','/'):return path
    key=str(name).casefold()
    matches=image_index(root).get(key,[])
    if matches and not all(p.is_file() for p in matches):
        refresh_sources()
        matches=image_index(root).get(key,[])
    if len(matches)>1:
        raise ValueError('ambiguous relocated source '+str(name)+': '+', '.join(p.relative_to(root).as_posix() for p in matches))
    if matches:
        return safe_path(root,matches[0].relative_to(root).as_posix())
    return path


def image_files(root):
    """Stable filename order across folders; never infer printed exam metadata."""
    refresh_sources()
    root=Path(root).resolve();index=image_index(root)
    if any(len(paths)>1 for paths in index.values()):
        raise ValueError('duplicate image basename; use unique source names before scanning')
    key=lambda name:[int(x) if x.isdigit() else x.casefold() for x in re.split(r'(\d+)',name)]
    return [index[name][0] for name in sorted(index,key=key)]


def excluded_tail(record, exam, exclusions, last_present):
    """Only explicitly declared, empty trailing pages may be omitted.

    A missing middle/numbered page is fatal; no placeholder image or adjacency
    across a missing page is fabricated.
    """
    rule=exclusions.get(record['source'])
    if not rule:return False
    if (rule.get('sha256')!=record['sourceSha256'] or rule.get('page')!=record['index']
            or rule.get('nonQuestion') is not True or not str(rule.get('reason','')).strip()):
        raise ValueError('invalid excluded-source evidence: '+record['source'])
    if (record['numbers'] or record['regions'] or record['index']<=last_present
            or record['index']<=exam.get('number80Page',exam['endBeforeNextHeading'])):
        raise ValueError('cannot exclude a numbered, intermediate or unbounded source page: '+record['source'])
    return True
