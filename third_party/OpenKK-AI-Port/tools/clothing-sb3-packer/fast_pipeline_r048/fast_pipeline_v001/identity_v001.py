from __future__ import annotations

import hashlib
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from zipmod_index import Reservation, ReservationRequest, ZipmodIndex


def _slug(value: str) -> str:
    ascii_tokens = re.findall(r"[A-Za-z0-9]+", value)
    if ascii_tokens:
        result = "-".join(token.lower() for token in ascii_tokens)
    else:
        result = "character-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
    return result[:48].strip("-") or "character"


def reserve_identity(index: ZipmodIndex, document: dict[str, Any]) -> tuple[Reservation, dict[str, Any]]:
    identity = document["identity"]
    character = str(identity["character"])
    author = str(identity["author"])
    slug = _slug(character)
    digest = hashlib.sha256((author + "\0" + character).encode("utf-8")).hexdigest()[:12]
    stable_owner = "openkk:" + hashlib.sha256(
        (author.casefold() + "\0" + character.casefold()).encode("utf-8")
    ).hexdigest()
    category_slots: dict[str, list[dict[str, Any]]] = {}
    for slot in document["slots"]:
        category_slots.setdefault(str(slot["maker"]["category"]), []).append(slot)
    requested: dict[str, list[int]] = {}
    automatic: dict[str, int] = {}
    for category, slots in category_slots.items():
        explicit = [int(slot["maker"]["listId"]) for slot in slots if slot["maker"].get("listId") is not None]
        requested[category] = explicit
        automatic[category] = len(slots) - len(explicit)
    output_directory = Path(document["paths"]["outputDirectory"]).resolve()
    request = ReservationRequest(
        display_namespace="openkk:" + character.casefold(),
        requested_display=identity.get("increment"),
        guid=identity.get("guid"),
        guid_template=f"com.openkk.kk.{slug}.{digest}",
        stable_guid_owner=stable_owner,
        mod_name=identity.get("modName"),
        mod_name_template="【openkk】" + character + "{display}",
        list_categories=automatic,
        requested_list_ids=requested,
        minimum_list_id=int(document.get("allocation", {}).get("minimumListId", 900000)),
        target_path=str(output_directory),
    )
    reservation = index.reserve(request)
    available = {category: list(values) for category, values in reservation.list_ids.items()}
    list_ids: dict[str, int] = {}
    for category, slots in category_slots.items():
        values = available[category]
        explicit_values = [int(slot["maker"]["listId"]) for slot in slots if slot["maker"].get("listId") is not None]
        automatic_values = [value for value in values if value not in explicit_values]
        automatic_index = 0
        for slot in slots:
            if slot["maker"].get("listId") is not None:
                list_ids[slot["id"]] = int(slot["maker"]["listId"])
            else:
                list_ids[slot["id"]] = automatic_values[automatic_index]
                automatic_index += 1
    asset_stem = f"{slug}_{reservation.display_no:06d}_{digest}"
    resolved = {
        **identity,
        "guid": reservation.guid,
        "modName": reservation.mod_name,
        "increment": reservation.display_no,
        "assetStem": asset_stem,
        "listIds": list_ids,
        "stableGuidOwner": stable_owner,
        "reservation": asdict(reservation),
    }
    return reservation, resolved
