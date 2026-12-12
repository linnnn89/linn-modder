"""Resolve Maker MainData against the final bundle, before publishing any ZIP.

SB3 hierarchy validity does not prove that AssetBundle.LoadAsset(MainData)
can find a prefab. Container asset names, not GameObject display names, own
this lookup. This check applies equally to newly built and reused bundles.
"""
from pathlib import Path, PurePosixPath


def _prefab_entries(bundle: Path) -> list[dict]:
    import UnityPy
    # Metadata inspection must not retain a Windows file handle through UnityPy's
    # reader graph: the builder moves/removes its temporary bundles after packing.
    # Streamed texture sidecars are not needed to resolve the prefab container.
    environment = UnityPy.load(bundle.read_bytes())
    rows = []
    for name, reader in environment.container.items():
        # SB3 also serializes legitimate named GameObject entries without a
        # .prefab suffix (for example native head roots). Runtime type and the
        # actual container key own resolution, not the filename extension.
        if reader.type.name == 'GameObject' or name.casefold().endswith('.prefab'):
            rows.append({'assetPath': name, 'type': reader.type.name,
                         'pathId': reader.path_id})
    return rows


def validate_maker_prefab_reference(bundle: Path, slot_id: str, main_data: str) -> dict:
    requested = str(main_data).replace('\\', '/').casefold()
    rows = _prefab_entries(bundle)
    matches = []
    for row in rows:
        name = row['assetPath'].replace('\\', '/').casefold()
        path = PurePosixPath(name)
        if requested in {name, path.name, path.stem}:
            matches.append(row)
    if len(matches) != 1 or matches[0]['type'] != 'GameObject':
        available = sorted(row['assetPath'] for row in rows)
        raise ValueError(
            f'MAKER_PREFAB_REFERENCE_INVALID: slot={slot_id}, MainData={main_data!r}, '
            f'matches={len(matches)}; expected one prefab GameObject in {bundle}; '
            f'available={available}. Derive MainData from the generated prefab asset name.')
    return {'status': 'PASS_MAKER_PREFAB_REFERENCE_V001', 'mainData': main_data,
            **matches[0]}
