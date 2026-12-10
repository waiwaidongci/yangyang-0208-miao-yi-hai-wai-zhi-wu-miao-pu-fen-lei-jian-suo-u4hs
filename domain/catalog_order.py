"""English supply-catalogue source queries and proofing procurement orders.

The buyer queries the English supply catalogue's approved provenance and opens
a two-slot proofing identification order (校样采购识别单). The catalogue carries
256 approved entries; aggregation happens in SQL so one order never materialises
the full entry list. Counts are always collapsed by nursery taxon code (种号):
several names for one species or several same-named catalogues still count as a
single on-sale species.

The order is a frozen snapshot of the opening query. A later stock stop only
projects a live ``stopped``/``printable`` status onto each label; it never rewrites
the names, taxon codes or catalogue sources recorded on the original order.
Retrying with the same business order number returns the stored sheet instead of
creating a duplicate.
"""
import json
import tracemalloc
from functools import lru_cache
from pathlib import Path

from domain import lexicon, proofs, taxa
from domain.fields import BusinessError, found, require, stamp, text

CATALOG = "EN-SUPPLY-2026"
LOCALE = "en"
LABEL_SLOTS = 2
# The complete query-to-sheet working set for one order stays inside 64 KiB of
# traced Python allocations (aggregation is SQL-side; only result groups move).
MEMORY_BUDGET_BYTES = 64 * 1024

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "english-supply-catalog.json"


@lru_cache(maxsize=1)
def read_spec():
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def listing_rows(spec):
    """Yield compact catalogue tuples in stable seq order (never build 256 dicts)."""
    catalog = spec["catalog"]["code"]
    approved_at = int(spec["catalog"]["approved_at"])
    seq = 0
    for group in spec["groups"]:
        count = int(group["count"])
        for index in range(count):
            seq += 1
            name = group["name"]
            if count == 1:
                reference = group["reference"]
            else:
                page = int(group["page_base"]) + index // int(group["entries_per_page"])
                entry = f"{index + 1:03d}"
                reference = group["reference_template"].format(page=f"{page:03d}", entry=entry)
            yield (
                f"ESC-{seq:04d}", catalog, seq, name,
                proofs.normalize(name, LOCALE), group["taxon"], reference,
                group.get("source_kind", "catalogue"), "approved", approved_at,
            )


def install_catalog(conn):
    """Idempotently load the seeded English catalogue into catalog_listings."""
    spec = read_spec()
    conn.executemany(
        """INSERT OR IGNORE INTO catalog_listings
           (listing_id,catalog,seq,name,normalized,taxon,reference,source_kind,stance,approved_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        listing_rows(spec),
    )
    count = conn.execute(
        "SELECT count(*) FROM catalog_listings WHERE catalog=?", (spec["catalog"]["code"],)
    ).fetchone()[0]
    return {"catalog": spec["catalog"]["code"], "sources": count}


def _order_no(body):
    for key in ("order_no", "order", "sheet"):
        value = body.get(key)
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise BusinessError(f"{key} must be text", 400, code="invalid_field")
            return value.strip()
    raise BusinessError("order_no is required", 400, code="invalid_field")


def _catalog_code(body):
    return text(body, "catalog", default=CATALOG)


def _name_groups(conn, catalog):
    """Aggregate approved catalogue entries by English name and taxon in SQL."""
    return conn.execute(
        """
        SELECT l.normalized AS normalized,
               MIN(l.name) AS name,
               l.taxon AS taxon,
               COUNT(*) AS entries,
               t.scientific AS scientific,
               t.state AS state,
               t.revision AS taxon_revision
        FROM catalog_listings l
        JOIN nursery_taxa t ON t.code = l.taxon
        WHERE l.catalog = ? AND l.stance = 'approved'
        GROUP BY l.normalized, l.taxon
        ORDER BY entries DESC, name ASC, l.taxon ASC
        """,
        (catalog,),
    ).fetchall()


def _representative(conn, catalog, normalized, taxon):
    return conn.execute(
        """SELECT listing_id, reference FROM catalog_listings
           WHERE catalog=? AND normalized=? AND taxon=? AND stance='approved'
           ORDER BY seq LIMIT 1""",
        (catalog, normalized, taxon),
    ).fetchone()


def _lexicon_normalized(conn, version):
    if version is None:
        return set()
    rows = conn.execute(
        """SELECT DISTINCT e.normalized AS normalized
           FROM language_entries e
           JOIN translation_proofs p ON p.proof = e.proof
           WHERE e.version = ? AND e.locale = ? AND p.stance = 'approved'""",
        (version, LOCALE),
    ).fetchall()
    return {row["normalized"] for row in rows}


def _species_rollup(names):
    by_taxon = {}
    for item in names:
        bucket = by_taxon.setdefault(item["taxon"], {
            "taxon": item["taxon"], "scientific": item["scientific"],
            "state": item["state"], "on_sale": item["on_sale"],
            "names": [], "source_entries": 0,
        })
        bucket["names"].append(item["name"])
        bucket["source_entries"] += item["entry_count"]
        # Stock state is shared by the taxon; keep the latest grouped value.
        bucket["state"] = item["state"]
        bucket["on_sale"] = item["on_sale"]
    species = list(by_taxon.values())
    for bucket in species:
        bucket["names"] = sorted(bucket["names"])
    return sorted(species, key=lambda item: item["taxon"])


def query_sources(conn, body, role):
    """The buyer's source query: three reported English names, two on-sale species."""
    catalog = _catalog_code(body)
    clock = stamp(body)
    title = next((group_catalog["title"] for group_catalog in (read_spec().get("catalog"),)
                  if group_catalog and group_catalog.get("code") == catalog), catalog)
    edition = lexicon.active(conn)
    lex_names = _lexicon_normalized(conn, edition)
    total = conn.execute(
        "SELECT count(*) AS n FROM catalog_listings WHERE catalog=? AND stance='approved'",
        (catalog,),
    ).fetchone()["n"]
    names = []
    for row in _name_groups(conn, catalog):
        source = _representative(conn, catalog, row["normalized"], row["taxon"])
        names.append({
            "name": row["name"],
            "normalized": row["normalized"],
            "taxon": row["taxon"],
            "scientific": row["scientific"],
            "state": row["state"],
            "on_sale": row["state"] == "active",
            "entry_count": row["entries"],
            "source_listing": source["listing_id"] if source else None,
            "reference": source["reference"] if source else None,
            "in_current_lexicon": row["normalized"] in lex_names,
            "lexicon_edition": edition,
        })
    species = _species_rollup(names)
    on_sale = [item for item in species if item["on_sale"]]
    return {
        "catalog": catalog,
        "catalog_title": title,
        "locale": LOCALE,
        "as_of": clock,
        "approved_sources": total,
        "reported_name_count": len(names),
        "names": names,
        "species": species,
        "covered_species_count": len(on_sale),
        "on_sale_species_count": len(on_sale),
        "on_sale_names": [item["name"] for item in names if item["on_sale"]],
        "lexicon_edition": edition,
    }


def _validate_selection(requested, groups):
    if not isinstance(requested, list) or len(requested) != LABEL_SLOTS:
        raise BusinessError(
            f"Exactly {LABEL_SLOTS} different English names fill the two print slots",
            400, code="label_count",
        )
    by_normalized = {group["normalized"]: group for group in groups}
    chosen = []
    seen = set()
    for raw in requested:
        if not isinstance(raw, str) or not raw.strip():
            raise BusinessError("Selected label names must be non-empty text", 400, code="invalid_field")
        normalized = proofs.normalize(raw, LOCALE)
        group = by_normalized.get(normalized)
        if group is None:
            raise BusinessError(f"Name has no approved source in this catalogue: {raw}",
                                404, code="unknown_catalog_name")
        if normalized in seen:
            raise BusinessError("The two sample labels must use different English names",
                                400, code="duplicate_label_name")
        seen.add(normalized)
        chosen.append(group)
    return chosen


def _auto_select(groups, policy):
    active = [group for group in groups if group["state"] == "active"]
    if policy == "one_per_species":
        # One shelf / one label per on-sale species; for a species with several
        # catalogue names use the most sourced approved name as the print primary.
        best_by_taxon = {}
        for group in sorted(active, key=lambda item: (item["taxon"], -item["entry_count"], item["name"])):
            best_by_taxon.setdefault(group["taxon"], group)
        chosen = list(sorted(best_by_taxon.values(), key=lambda item: item["taxon"]))[:LABEL_SLOTS]
        if len(chosen) < LABEL_SLOTS:
            ranked = sorted(active, key=lambda item: (-item["entry_count"], item["name"]))
            have = {group["normalized"] for group in chosen}
            for group in ranked:
                if len(chosen) == LABEL_SLOTS:
                    break
                if group["normalized"] not in have:
                    chosen.append(group)
                    have.add(group["normalized"])
        return chosen
    if policy == "synonym_pair":
        taxa_with_names = {}
        for group in active:
            taxa_with_names.setdefault(group["taxon"], []).append(group)
        candidates = [(len(items), taxon, items) for taxon, items in taxa_with_names.items()]
        multi = [candidate for candidate in candidates if candidate[0] >= 2]
        if multi:
            _, taxon, items = sorted(multi, key=lambda candidate: (-candidate[0], candidate[1]))[0]
            return sorted(items, key=lambda item: (-item["entry_count"], item["name"]))[:LABEL_SLOTS]
        return sorted(active, key=lambda item: (-item["entry_count"], item["name"]))[:LABEL_SLOTS]
    raise BusinessError("selection must be 'one_per_species' or 'synonym_pair'",
                         400, code="invalid_field")


def _label_status(conn, taxon):
    current = taxa.load(conn, taxon)
    if current["state"] == "active":
        return {"scientific": current["scientific"], "taxon_state": "active",
                "status": "printable", "status_code": "current",
                "status_zh": "可照印", "printable": True}
    code = "taxon_hold" if current["state"] == "hold" else "taxon_retired"
    return {"scientific": current["scientific"], "taxon_state": current["state"],
            "status": "stopped", "status_code": code,
            "status_zh": "停用", "printable": False}


def _print_layout(labels):
    """Render the two authoritative sample labels as checkable text blocks."""
    layout = []
    for label in labels:
        lines = [
            f"校样样签 · 印厂位置 {label['slot']}/{LABEL_SLOTS}",
            f"英文印名: {label['name']}",
            f"种号: {label['taxon']}（{label['scientific']}）",
            f"目录出处: {label['reference']} [{label['source_listing']}]",
        ]
        peer = label.get("side_by_side")
        if peer is not None:
            lines.append(
                f"同物异名并排核对: {peer['name']} / 种号 {peer['taxon']} / "
                f"{peer['reference']} [{peer['source_listing']}]"
            )
        if label["printable"]:
            lines.append("核印状态: 可照印")
        else:
            reason = "苗圃晚到停供" if label["status_code"] == "taxon_hold" else "分类已停用"
            lines.append(f"核印状态: 停用（{reason}，本位置样签不得付印）")
        layout.append({"slot": label["slot"], "name": label["name"], "lines": lines})
    return layout


def order_view(conn, order, *, replayed, body=None):
    groups = conn.execute(
        "SELECT * FROM proof_order_groups WHERE order_no=? ORDER BY position",
        (order["order_no"],),
    ).fetchall()
    label_rows = conn.execute(
        "SELECT * FROM proof_order_labels WHERE order_no=? ORDER BY slot",
        (order["order_no"],),
    ).fetchall()
    groups_by_taxon = {}
    for group in groups:
        groups_by_taxon.setdefault(group["taxon"], []).append(group)

    labels = []
    for row in label_rows:
        health = _label_status(conn, row["taxon"])
        companions = [group for group in groups_by_taxon[row["taxon"]]
                      if group["name"] != row["name"]]
        companion = None
        if companions:
            peer = sorted(companions, key=lambda group: (-group["entry_count"], group["name"]))[0]
            companion = {
                "name": peer["name"], "taxon": peer["taxon"],
                "source_listing": peer["listing_id"], "reference": peer["reference"],
                "entry_count": peer["entry_count"],
            }
        labels.append({
            "slot": row["slot"],
            "name": row["name"],
            "normalized": row["normalized"],
            "taxon": row["taxon"],
            "source_listing": row["listing_id"],
            "reference": row["reference"],
            "entry_count": row["entry_count"],
            "side_by_side": companion,
            **health,
        })

    species = []
    for taxon, members in sorted(groups_by_taxon.items()):
        species.append({
            "taxon": taxon,
            "state_at_open": members[0]["state_at_open"],
            "names": sorted(member["name"] for member in members),
            "source_entries": sum(member["entry_count"] for member in members),
        })

    as_of = stamp(body or {})
    return {
        "order_no": order["order_no"],
        "kind": "proofing_identification_sheet",
        "catalog": order["catalog"],
        "locale": LOCALE,
        "opened": order["opened"],
        "stage": order["stage"],
        "replayed": bool(replayed),
        "selection_policy": order["selection_policy"],
        "note": order["note"],
        "reported_name_count": order["reported_name_count"],
        "covered_species_count": order["species_count"],
        "species": species,
        "name_groups": [dict(group) for group in groups],
        "labels": labels,
        "stopped_slots": [label["slot"] for label in labels if not label["printable"]],
        "printable_slots": [label["slot"] for label in labels if label["printable"]],
        "all_labels_printable": bool(labels) and all(label["printable"] for label in labels),
        "print_layout": _print_layout(labels),
        "as_of": as_of,
    }


def render_order(conn, body, role):
    """Return the two print-ready sample-label blocks decided by the order."""
    view = inspect_order(conn, body, role)
    return {
        "order_no": view["order_no"],
        "catalog": view["catalog"],
        "stage": view["stage"],
        "covered_species_count": view["covered_species_count"],
        "print_layout": view["print_layout"],
        "stopped_slots": view["stopped_slots"],
        "printable_slots": view["printable_slots"],
    }


def create_order(conn, body, role):
    """Open the sheet for an order number; retries with the same number replay it."""
    order_no = _order_no(body)
    existing = conn.execute(
        "SELECT * FROM proof_orders WHERE order_no=?", (order_no,)
    ).fetchone()
    if existing is not None:
        return order_view(conn, existing, replayed=True, body=body)

    catalog = _catalog_code(body)
    clock = stamp(body)
    report = query_sources(conn, {**body, "catalog": catalog, "at": clock}, role)
    groups = report["names"]
    require(bool(groups), "Catalogue has no approved sources to identify", code="empty_catalog")

    requested = body.get("names", body.get("labels"))
    if requested is not None:
        selected = _validate_selection(requested, groups)
        policy_record = "explicit"
    else:
        policy = body.get("selection", "one_per_species")
        if policy == "auto":
            policy = "one_per_species"
        require(policy in ("one_per_species", "synonym_pair"),
                "selection must be 'one_per_species' or 'synonym_pair'",
                code="invalid_field", status=400)
        selected = _auto_select(groups, policy)
        policy_record = f"auto:{policy}"

    for group in selected:
        require(group["state"] == "active",
                f"{group['name']} ({group['taxon']}) is not on sale when the sheet opens",
                code="taxon_not_on_sale")

    note = body.get("note", "")
    require(isinstance(note, str) and len(note.strip()) <= 360,
            "note must be text of at most 360 characters", code="invalid_field", status=400)

    conn.execute(
        """INSERT INTO proof_orders
           (order_no,catalog,opened,stage,reported_name_count,species_count,selection_policy,note)
           VALUES (?,?,?,'issued',?,?,?,?)""",
        (order_no, catalog, clock, report["reported_name_count"],
         report["on_sale_species_count"], policy_record, note.strip()),
    )
    for position, group in enumerate(groups, start=1):
        conn.execute(
            """INSERT INTO proof_order_groups
               (order_no,position,name,normalized,taxon,listing_id,reference,entry_count,state_at_open)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (order_no, position, group["name"], group["normalized"], group["taxon"],
             group["source_listing"], group["reference"], group["entry_count"], group["state"]),
        )
    for slot, group in enumerate(selected, start=1):
        conn.execute(
            """INSERT INTO proof_order_labels
               (order_no,slot,name,normalized,taxon,listing_id,reference,entry_count)
               VALUES (?,?,?,?,?,?,?,?)""",
            (order_no, slot, group["name"], group["normalized"], group["taxon"],
             group["source_listing"], group["reference"], group["entry_count"]),
        )

    order = found(
        conn.execute("SELECT * FROM proof_orders WHERE order_no=?", (order_no,)).fetchone(),
        "Proofing identification order not found",
    )
    return order_view(conn, order, replayed=False, body=body)


def inspect_order(conn, body, role):
    order_no = _order_no(body)
    order = found(
        conn.execute("SELECT * FROM proof_orders WHERE order_no=?", (order_no,)).fetchone(),
        "Proofing identification order not found",
    )
    return order_view(conn, order, replayed=False, body=body)


def run_episode(conn):
    """Replay the complete buyer episode against a freshly seeded database."""
    clock = 1_800_000_000
    query_body = {"catalog": CATALOG, "at": clock}

    tracemalloc.start()
    initial_query = query_sources(conn, query_body, "operator")
    pair_body = {
        "order_no": "PROOF-EN-2026-001",
        "catalog": CATALOG,
        "names": ["garden maple", "fullmoon maple"],
        "at": clock + 1,
    }
    pair_order = create_order(conn, pair_body, "operator")
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    pair_retry = create_order(conn, {**pair_body, "at": clock + 2}, "operator")

    # The hydrangea-selected shelf variant exercises the conditional rule:
    # after the maple stop its hydrangea label remains printable.
    shelf_body = {
        "order_no": "PROOF-EN-2026-SHELF",
        "catalog": CATALOG,
        "names": ["fullmoon maple", "bigleaf hydrangea"],
        "at": clock + 1,
    }
    shelf_order = create_order(conn, shelf_body, "operator")

    stop = taxa.revise(conn, {
        "code": "AC-002", "expected": 1, "state": "hold",
        "at": clock + 10, "explanation": "Late nursery stop-supply record for the maple",
    }, "admin")

    requery = query_sources(conn, {"catalog": CATALOG, "at": clock + 11}, "viewer")
    pair_after = inspect_order(conn, {"order_no": pair_body["order_no"], "at": clock + 12}, "operator")
    shelf_after = inspect_order(conn, {"order_no": shelf_body["order_no"], "at": clock + 12}, "operator")
    pair_retry_after = create_order(conn, {**pair_body, "at": clock + 13}, "operator")
    shelf_retry_after = create_order(conn, {**shelf_body, "at": clock + 13}, "operator")

    checks = {
        "catalog_sources_256": initial_query["approved_sources"] == 256,
        "query_reports_three_names": initial_query["reported_name_count"] == 3,
        "opening_covers_two_species": initial_query["covered_species_count"] == 2,
        "pair_order_records_two_names": [label["name"] for label in pair_order["labels"]]
            == ["garden maple", "fullmoon maple"],
        "pair_names_share_taxon": len({label["taxon"] for label in pair_order["labels"]}) == 1
            and pair_order["covered_species_count"] == 2,
        "retry_same_number_replays": pair_retry["replayed"] is True
            and [label["reference"] for label in pair_retry["labels"]]
            == [label["reference"] for label in pair_order["labels"]],
        "requery_after_maple_stop_shows_only_hydrangea":
            requery["covered_species_count"] == 1
            and requery["on_sale_names"] == ["bigleaf hydrangea"],
        "pair_maple_labels_all_stopped": pair_after["stopped_slots"] == [1, 2]
            and pair_after["printable_slots"] == [],
        "pair_snapshot_unchanged_after_stop":
            [label["name"] for label in pair_retry_after["labels"]] == ["garden maple", "fullmoon maple"]
            and pair_retry_after["covered_species_count"] == 2,
        "hydrangea_variant_maple_stopped_hydrangea_printable":
            shelf_after["stopped_slots"] == [1] and shelf_after["printable_slots"] == [2]
            and shelf_after["labels"][1]["status_zh"] == "可照印",
        "shelf_retry_replays": shelf_retry_after["replayed"] is True,
        "memory_within_64kib": peak_bytes <= MEMORY_BUDGET_BYTES,
    }
    return {
        "episode": "english-catalogue-proof-order",
        "memory_budget_bytes": MEMORY_BUDGET_BYTES,
        "memory_peak_bytes": peak_bytes,
        "story_checks": checks,
        "all_checks_passed": all(checks.values()),
        "initial_query": initial_query,
        "pair_order_opened": pair_order,
        "pair_order_retry_same_number": pair_retry,
        "shelf_variant_opened": shelf_order,
        "maple_stop_record": stop,
        "requery_after_stop": requery,
        "pair_order_after_stop": pair_after,
        "shelf_variant_after_stop": shelf_after,
        "pair_order_retry_after_stop": pair_retry_after,
        "shelf_variant_retry_after_stop": shelf_retry_after,
    }
