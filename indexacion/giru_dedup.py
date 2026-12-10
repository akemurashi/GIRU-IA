"""Corrección en memoria de `apply_merges` (GRAIL v0.1.7, grail/indexing/entity_dedup.py).

Reemplaza a `parche_dedup.py`, que editaba el archivo instalado de GRAIL. Este
módulo no toca la librería: cambia la función en memoria al indexar, así que
sirve igual en cualquier máquina donde se instale GRAIL desde pip.

Corrige dos defectos de la fusión de entidades duplicadas (dedup con juez LLM):

1. Sobrescritura (el de "VECES TOMADO EL RAMO (VTR)", 01-10-2026). Si el juez
   elige como nombre canónico el nombre de uno de los alias, la entidad
   renombrada pisa a ese alias y luego el bucle de alias la borra a ella misma:
   desaparecen todas las entidades del grupo. Ahora se fusionan.

2. Relaciones colgando (la "otra variante" que quedó abierta tras el primer
   parche: 108 nombres huérfanos y 668 relaciones colgando en GIRU_IA_72b).
   Cuando el canónico es un nombre NUEVO, la entidad original se renombra, pero
   `canonical_original` no está en `aliases` y las relaciones que apuntaban a
   ella no se re-mapean: quedan apuntando a un nombre que ya no existe. Ahora el
   nombre original también se re-mapea al canónico.

El resto de la función es idéntico al original.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("giru.dedup")
_ORIGINAL = None


def _absorber(canon_ent: Any, alias_ent: Any) -> None:
    canon_ent.text_unit_ids |= alias_ent.text_unit_ids
    canon_ent.document_ids |= alias_ent.document_ids
    if alias_ent.descriptions and (
        not canon_ent.descriptions
        or len(alias_ent.descriptions[0]) > len(canon_ent.descriptions[0])
    ):
        canon_ent.descriptions = alias_ent.descriptions[:1]


def apply_merges(entities: dict[str, Any], rels: dict[tuple, Any], merge_groups: list):
    alias_to_canonical: dict[str, str] = {}
    for group in merge_groups:
        for alias in group.aliases:
            alias_to_canonical[alias] = group.canonical_name
        # CORRECCIÓN 2: el nombre original del elegido también apunta al canónico
        if group.canonical_original != group.canonical_name:
            alias_to_canonical[group.canonical_original] = group.canonical_name

    for group in merge_groups:
        canonical = group.canonical_name
        original = group.canonical_original

        if canonical != original and original in entities:
            movida = entities.pop(original)
            if canonical in entities:
                # CORRECCIÓN 1: el canónico coincide con un alias -> fusionar
                _absorber(entities[canonical], movida)
            else:
                entities[canonical] = movida
                movida.name = canonical

        if canonical not in entities:
            continue

        canon_ent = entities[canonical]
        for alias in group.aliases:
            if alias == canonical:          # CORRECCIÓN 1: no fusionarse consigo misma
                continue
            if alias in entities:
                _absorber(canon_ent, entities.pop(alias))

    new_rels: dict[tuple, Any] = {}
    for old_key, rel in rels.items():
        if len(old_key) == 3:
            src, tgt, rel_type = old_key
        else:
            src, tgt = old_key
            rel_type = getattr(rel, "relationship_type", None) or "RELATED"
        new_src = alias_to_canonical.get(src, src)
        new_tgt = alias_to_canonical.get(tgt, tgt)
        if new_src == new_tgt:
            continue
        pair = tuple(sorted((new_src, new_tgt)))
        new_key = (pair[0], pair[1], rel_type)
        rel.source = pair[0]
        rel.target = pair[1]
        if new_key in new_rels:
            existing = new_rels[new_key]
            if len(rel.descriptions[0]) > len(existing.descriptions[0]):
                existing.descriptions = rel.descriptions[:1]
            existing.weights.extend(rel.weights)
            existing.text_unit_ids |= rel.text_unit_ids
            existing.document_ids |= rel.document_ids
        else:
            new_rels[new_key] = rel

    return entities, new_rels


def activar() -> None:
    """Idempotente. entities_relationships.py importa apply_merges DENTRO de la
    función que lo usa, así que basta con reemplazar el atributo del módulo."""
    global _ORIGINAL
    import grail.indexing.entity_dedup as m
    if getattr(m.apply_merges, "_giru", False):
        return
    _ORIGINAL = m.apply_merges
    apply_merges._giru = True  # type: ignore[attr-defined]
    m.apply_merges = apply_merges
    log.info("giru_dedup activo")
