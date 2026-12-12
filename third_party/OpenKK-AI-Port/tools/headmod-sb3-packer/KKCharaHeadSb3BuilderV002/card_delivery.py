"""Final character/version naming and the two configurable author-tag delivery locations."""
import hashlib
import os

DEFAULT_AUTHOR_TAG = os.environ.get('OPENKK_AUTHOR_TAG', 'openkk')
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from head_builder import require, keys, path


def validate(value, base, check_files=True):
    keys(value, ['characterName', 'iteration', 'versioned', 'gameRoot', 'zipmods'],
         ['characterName', 'gameRoot'], 'delivery')
    name = value['characterName']
    require(isinstance(name, str) and name and name == name.strip()
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            and not name.endswith('.') and name not in ('.', '..')
            and not re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', name),
            'characterName must be a safe character folder/name')
    require('versioned' not in value or type(value['versioned']) is bool, 'versioned must be boolean')
    version = value.get('iteration', 'next' if value.get('versioned') else 'same-name')
    require(version in ('same-name', 'next') or type(version) is int and version > 0,
            'iteration must be a positive integer, next, or same-name')
    if value.get('versioned') and version == 'same-name':
        version = 'next'
    game = Path(path(value['gameRoot'], base))
    if check_files: require(game.is_dir(), 'delivery gameRoot missing')
    bundles = value.get('zipmods', [])
    require(isinstance(bundles, list), 'delivery.zipmods must be a list')
    bundles = [path(p, base) for p in bundles]
    require(len({Path(p).name.casefold() for p in bundles}) == len(bundles), 'Duplicate zipmod filenames')
    for p in map(Path, bundles):
        require(p.suffix.lower() == '.zipmod', 'delivery zipmod must end in .zipmod')
        if check_files:
            require(p.is_file(), 'delivery zipmod missing: ' + str(p))
            with zipfile.ZipFile(p) as archive:
                require('manifest.xml' in archive.namelist() and archive.testzip() is None, 'Invalid zipmod archive')
        # Installed packages must be moved by the deployment tool, never duplicated.
        mods = game / 'mods'
        require(not p.is_relative_to(mods) or p.parent == mods / DEFAULT_AUTHOR_TAG / name,
                'Installed zipmod belongs to a different folder; relocate with the deployment tool first')
    return dict(characterName=name, iteration=version, gameRoot=str(game), zipmods=bundles)


def destinations(delivery):
    game = Path(delivery['gameRoot'])
    return (game / 'UserData/chara/female/openkk',
            game / 'mods/openkk' / delivery['characterName'])


def resolve(delivery):
    result = dict(delivery)
    if result['iteration'] == 'next':
        pattern = re.compile(re.escape(result['characterName']) + r'_v([0-9]+)\.png', re.I)
        versions = [int(match[1]) for folder in destinations(result) if folder.is_dir()
                    for p in folder.iterdir() if p.is_file() and (match := pattern.fullmatch(p.name))]
        result['iteration'] = max(versions, default=0) + 1
    return result


def filename(delivery):
    return (f"{delivery['characterName']}.png" if delivery['iteration'] == 'same-name'
            else f"{delivery['characterName']}_v{delivery['iteration']}.png")


def plan(delivery):
    return dict(characterName=delivery['characterName'], iteration=delivery['iteration'],
                cards=[str(p / filename(delivery)) for p in destinations(delivery)],
                zipmods=[str(destinations(delivery)[1] / Path(p).name) for p in delivery['zipmods']])


def sha(p):
    with Path(p).open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest().upper()


def stage_file(source, directory, temporary_paths):
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, prefix='.card-delivery-', delete=False) as output:
        staged = Path(output.name)
        temporary_paths.append(staged)
        with source.open('rb') as input_file:
            shutil.copyfileobj(input_file, output)
        output.flush()
        os.fsync(output.fileno())
    return staged


def publish(source_card, delivery):
    targets = plan(delivery)
    pairs = [(Path(source_card), Path(p), 'card') for p in targets['cards']]
    pairs += [(Path(src), Path(dst), 'zipmod') for src, dst in zip(delivery['zipmods'], targets['zipmods'])]
    prepared = []
    same_name = delivery['iteration'] == 'same-name'
    # Check both locations and all package collisions before writing either copy.
    for src, dst, kind in pairs:
        digest = sha(src)
        before = None
        if dst.exists():
            require(dst.is_file(), 'Delivery destination is not a file: ' + str(dst))
            before = sha(dst)
            require(before == digest or same_name and kind == 'card', 'Versioned delivery conflict: ' + str(dst))
        prepared.append((src, dst, kind, digest, before))
    staged, applied, records, temporary_paths = [], [], [], []
    try:
        for src, dst, kind, digest, before in prepared:
            if before == digest:
                records.append(dict(path=str(dst), kind=kind, sha256=digest, status='UNCHANGED'))
                continue
            staged_copy = stage_file(src, dst.parent, temporary_paths)
            require(sha(staged_copy) == digest, 'Source bytes changed: ' + str(src))
            backup = stage_file(dst, dst.parent, temporary_paths) if before else None
            if backup:
                require(sha(backup) == before, 'Destination changed: ' + str(dst))
            staged.append((staged_copy, dst, kind, digest, before, backup))
        for staged_copy, dst, kind, digest, before, backup in staged:
            if backup:
                require(dst.is_file() and sha(dst) == before, 'Destination changed: ' + str(dst))
                staged_copy.replace(dst)
            else:
                os.link(staged_copy, dst)
            applied.append((dst, backup))
            records.append(dict(path=str(dst), kind=kind, sha256=digest, status='REPLACED' if backup else 'SAVED'))
        for row in records:
            require(sha(row['path']) == row['sha256'], 'Delivery bytes changed: ' + row['path'])
    except Exception:
        for dest, backup in reversed(applied):
            if backup:
                backup.replace(dest)
            else:
                dest.unlink()
        raise
    finally:
        for temporary in temporary_paths:
            temporary.unlink(missing_ok=True)
    return dict(status='PASS_DUAL_LOCATION_CARD_DELIVERY', **targets, files=records,
                gameWritten=bool(applied), zipmodChanged=any(r['kind'] == 'zipmod' and r['status'] == 'SAVED' for r in records))
