"""Acceptance tests for the English catalogue proof-order episode.

The story contract:
* the English catalogue has 256 approved sources (254 fullmoon maple,
  one garden maple, one bigleaf hydrangea);
* the source query reports three English names but only two on-sale species,
  counted by nursery taxon code (种号), never by name or catalogue copy;
* one proofing identification order selects exactly two distinct English names
  for the two print slots, each with its taxon code and catalogue出处;
* retrying the original order number replays the frozen sheet (no duplicate);
* a late maple stop projects maple labels as 停用 while a selected hydrangea
  label stays printable; the opening snapshot remains readable;
* the query-to-sheet working set of one order stays within 64 KiB.
"""
import tracemalloc

from tests.desk import Desk
from runtime import storage
from domain import catalog_order


CATALOG = "EN-SUPPLY-2026"
T0 = 1_800_000_000


class CatalogOrderTests(Desk):
    def query(self, **over):
        body = {"catalog": CATALOG, "at": T0}
        body.update(over)
        return self.call("catalog-source-query", body, "viewer")

    def open_pair(self, order_no="PROOF-PAIR", at=T0 + 1, names=("garden maple", "fullmoon maple")):
        return self.call(
            "create-proof-order",
            {"order_no": order_no, "catalog": CATALOG, "at": at, "names": list(names)},
            "operator",
        )

    def test_seeds_256_sources_three_names_two_species(self):
        report = self.query()
        self.assertEqual(report["approved_sources"], 256)
        self.assertEqual(report["reported_name_count"], 3)
        self.assertEqual(report["covered_species_count"], 2)
        self.assertEqual(report["on_sale_species_count"], 2)

        counts = {item["name"]: item["entry_count"] for item in report["names"]}
        self.assertEqual(counts, {
            "fullmoon maple": 254,
            "garden maple": 1,
            "bigleaf hydrangea": 1,
        })

        by_name = {item["name"]: item for item in report["names"]}
        fullmoon = by_name["fullmoon maple"]
        garden = by_name["garden maple"]
        hydrangea = by_name["bigleaf hydrangea"]

        self.assertEqual(fullmoon["taxon"], "AC-002")
        self.assertEqual(fullmoon["source_listing"], "ESC-0001")
        self.assertIn("p.012", fullmoon["reference"])
        self.assertTrue(fullmoon["reference"].endswith("entry FM-001"))
        self.assertTrue(fullmoon["in_current_lexicon"])
        self.assertEqual(fullmoon["lexicon_edition"], 1)

        self.assertEqual(garden["taxon"], "AC-002")
        self.assertEqual(garden["source_listing"], "ESC-0255")
        self.assertIn("entry GM-01", garden["reference"])
        self.assertTrue(garden["in_current_lexicon"])

        self.assertEqual(hydrangea["taxon"], "HY-005")
        self.assertEqual(hydrangea["source_listing"], "ESC-0256")
        self.assertIn("entry BH-01", hydrangea["reference"])
        self.assertTrue(hydrangea["in_current_lexicon"])

        species = {item["taxon"]: item for item in report["species"]}
        self.assertEqual(sorted(species), ["AC-002", "HY-005"])
        self.assertEqual(species["AC-002"]["names"], ["fullmoon maple", "garden maple"])
        self.assertEqual(species["AC-002"]["source_entries"], 255)
        self.assertEqual(species["HY-005"]["names"], ["bigleaf hydrangea"])
        self.assertEqual(species["HY-005"]["source_entries"], 1)

        with storage.transaction(self.database, write=False) as conn:
            self.assertEqual(
                conn.execute("SELECT count(*) FROM catalog_listings WHERE catalog=? AND stance='approved'",
                             (CATALOG,)).fetchone()[0], 256)
            self.assertEqual(
                conn.execute("SELECT count(DISTINCT reference) FROM catalog_listings").fetchone()[0], 256)
            grouped = dict(conn.execute(
                """SELECT name, count(*) FROM catalog_listings
                   WHERE catalog=? GROUP BY name ORDER BY name""", (CATALOG,)).fetchall())
            self.assertEqual(grouped, {
                "bigleaf hydrangea": 1, "fullmoon maple": 254, "garden maple": 1,
            })

    def test_pair_order_records_two_distinct_names_taxon_and_sources(self):
        report = self.query()
        sources = {item["name"]: item for item in report["names"]}
        sheet = self.open_pair("PROOF-001")

        self.assertFalse(sheet["replayed"])
        self.assertEqual(sheet["kind"], "proofing_identification_sheet")
        self.assertEqual(sheet["catalog"], CATALOG)
        self.assertEqual(sheet["opened"], T0 + 1)
        self.assertEqual(sheet["stage"], "issued")
        self.assertEqual(sheet["reported_name_count"], 3)
        self.assertEqual(sheet["covered_species_count"], 2)
        self.assertEqual(sheet["selection_policy"], "explicit")

        self.assertEqual([label["slot"] for label in sheet["labels"]], [1, 2])
        self.assertEqual([label["name"] for label in sheet["labels"]],
                         ["garden maple", "fullmoon maple"])
        garden, fullmoon = sheet["labels"]

        self.assertEqual(garden["taxon"], "AC-002")
        self.assertEqual(garden["source_listing"], "ESC-0255")
        self.assertEqual(garden["reference"], sources["garden maple"]["reference"])
        self.assertEqual(garden["entry_count"], 1)
        self.assertEqual(fullmoon["taxon"], "AC-002")
        self.assertEqual(fullmoon["source_listing"], "ESC-0001")
        self.assertEqual(fullmoon["reference"], sources["fullmoon maple"]["reference"])
        self.assertEqual(fullmoon["entry_count"], 254)

        # The two maple names are the same 种号 and are presented side by side.
        self.assertEqual(garden["taxon"], fullmoon["taxon"])
        self.assertEqual(garden["side_by_side"]["name"], "fullmoon maple")
        self.assertEqual(garden["side_by_side"]["reference"], sources["fullmoon maple"]["reference"])
        self.assertEqual(fullmoon["side_by_side"]["name"], "garden maple")
        self.assertEqual(fullmoon["side_by_side"]["reference"], sources["garden maple"]["reference"])

        # The sheet keeps the whole opening query snapshot, including hydrangea.
        groups = {group["name"]: group for group in sheet["name_groups"]}
        self.assertEqual(set(groups), {"garden maple", "fullmoon maple", "bigleaf hydrangea"})
        self.assertEqual(groups["bigleaf hydrangea"]["taxon"], "HY-005")
        self.assertEqual(groups["bigleaf hydrangea"]["listing_id"], "ESC-0256")
        self.assertEqual(groups["bigleaf hydrangea"]["reference"],
                         sources["bigleaf hydrangea"]["reference"])
        self.assertEqual([item["taxon"] for item in sheet["species"]], ["AC-002", "HY-005"])

        with storage.transaction(self.database, write=False) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM proof_orders").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM proof_order_labels").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT count(*) FROM proof_order_groups").fetchone()[0], 3)

    def test_retry_with_original_order_number_does_not_duplicate(self):
        first = self.open_pair("PROOF-RETRY")
        again = self.call(
            "create-proof-order",
            {"order_no": "PROOF-RETRY", "catalog": CATALOG, "at": T0 + 9,
             "names": ["garden maple", "fullmoon maple"]},
            "operator",
        )
        self.assertTrue(again["replayed"])
        self.assertEqual(
            [(label["slot"], label["name"], label["taxon"], label["reference"]) for label in again["labels"]],
            [(label["slot"], label["name"], label["taxon"], label["reference"]) for label in first["labels"]],
        )
        self.assertEqual(again["covered_species_count"], first["covered_species_count"])
        self.assertEqual(again["opened"], first["opened"])

        inspected = self.call("inspect-proof-order", {"order_no": "PROOF-RETRY", "at": T0 + 10}, "operator")
        self.assertEqual(inspected["labels"][0]["reference"], first["labels"][0]["reference"])

        # Command aliases reach the same get-or-create sheet.
        via_alias = self.call("open-proof-sheet", {"order_no": "PROOF-RETRY", "at": T0 + 11}, "operator")
        self.assertTrue(via_alias["replayed"])

        with storage.transaction(self.database, write=False) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM proof_orders").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM proof_order_labels").fetchone()[0], 2)

    def test_late_maple_stop_freezes_history_and_projects_label_status(self):
        pair = self.open_pair("PROOF-PAIR", at=T0 + 1)
        shelf = self.call(
            "create-proof-order",
            {"order_no": "PROOF-SHELF", "catalog": CATALOG, "at": T0 + 1,
             "names": ["fullmoon maple", "bigleaf hydrangea"]},
            "operator",
        )
        self.assertEqual([label["name"] for label in shelf["labels"]],
                         ["fullmoon maple", "bigleaf hydrangea"])

        stop = self.call("revise-taxon", {
            "code": "AC-002", "expected": 1, "state": "hold", "at": T0 + 10,
            "explanation": "Late stop-supply record for the maple",
        }, "admin")
        self.assertEqual(stop["state"], "hold")
        self.assertEqual(stop["revision"], 2)

        requery = self.query(at=T0 + 11)
        self.assertEqual(requery["covered_species_count"], 1)
        self.assertEqual(requery["on_sale_species_count"], 1)
        self.assertEqual(requery["on_sale_names"], ["bigleaf hydrangea"])
        # The catalogue evidence itself is untouched: all three names still query.
        self.assertEqual(requery["reported_name_count"], 3)
        states = {item["name"]: item["state"] for item in requery["names"]}
        self.assertEqual(states["fullmoon maple"], "hold")
        self.assertEqual(states["garden maple"], "hold")
        self.assertEqual(states["bigleaf hydrangea"], "active")

        pair_after = self.call("inspect-proof-order",
                               {"order_no": "PROOF-PAIR", "at": T0 + 12}, "operator")
        self.assertEqual(pair_after["covered_species_count"], 2)
        self.assertEqual(pair_after["reported_name_count"], 3)
        self.assertEqual(pair_after["stopped_slots"], [1, 2])
        self.assertEqual(pair_after["printable_slots"], [])
        for label in pair_after["labels"]:
            self.assertEqual(label["status"], "stopped")
            self.assertEqual(label["status_code"], "taxon_hold")
            self.assertEqual(label["status_zh"], "停用")
            self.assertFalse(label["printable"])
        # Frozen opening names and sources survive the stop.
        self.assertEqual([(label["name"], label["taxon"], label["source_listing"], label["reference"])
                          for label in pair_after["labels"]],
                         [(label["name"], label["taxon"], label["source_listing"], label["reference"])
                          for label in pair["labels"]])
        self.assertEqual({item["taxon"]: item["state_at_open"] for item in pair_after["species"]},
                         {"AC-002": "active", "HY-005": "active"})

        shelf_after = self.call("inspect-proof-order",
                                {"order_no": "PROOF-SHELF", "at": T0 + 12}, "operator")
        self.assertEqual(shelf_after["stopped_slots"], [1])
        self.assertEqual(shelf_after["printable_slots"], [2])
        maple_label, hydrangea_label = shelf_after["labels"]
        self.assertEqual(maple_label["name"], "fullmoon maple")
        self.assertEqual(maple_label["status_zh"], "停用")
        self.assertFalse(maple_label["printable"])
        self.assertEqual(hydrangea_label["name"], "bigleaf hydrangea")
        self.assertEqual(hydrangea_label["taxon"], "HY-005")
        self.assertEqual(hydrangea_label["source_listing"], "ESC-0256")
        self.assertEqual(hydrangea_label["status"], "printable")
        self.assertEqual(hydrangea_label["status_zh"], "可照印")
        self.assertTrue(hydrangea_label["printable"])

        # Retrying the original pair number after the event still returns the sheet.
        retry = self.call("create-proof-order",
                          {"order_no": "PROOF-PAIR", "catalog": CATALOG, "at": T0 + 13,
                           "names": ["garden maple", "fullmoon maple"]}, "operator")
        self.assertTrue(retry["replayed"])
        self.assertEqual(retry["covered_species_count"], 2)
        self.assertEqual([label["name"] for label in retry["labels"]],
                         ["garden maple", "fullmoon maple"])
        self.assertEqual(retry["stopped_slots"], [1, 2])

    def test_auto_selection_picks_primary_name_per_shelf(self):
        shelf = self.call("create-proof-order",
                          {"order_no": "PROOF-AUTO", "catalog": CATALOG, "at": T0 + 1},
                          "operator")
        self.assertTrue(shelf["selection_policy"].startswith("auto:one_per_species"))
        self.assertEqual([label["name"] for label in shelf["labels"]],
                         ["fullmoon maple", "bigleaf hydrangea"])

        pair_policy = self.call("create-proof-order",
                                {"order_no": "PROOF-POLICY", "catalog": CATALOG, "at": T0 + 1,
                                 "selection": "synonym_pair"}, "operator")
        self.assertEqual([label["name"] for label in pair_policy["labels"]],
                         ["fullmoon maple", "garden maple"])

    def test_selection_and_role_validation(self):
        self.rejects("forbidden", "create-proof-order",
                     {"order_no": "X", "names": ["garden maple", "fullmoon maple"]},
                     "viewer", 403)
        self.rejects("label_count", "create-proof-order",
                     {"order_no": "X", "names": ["garden maple", "fullmoon maple", "bigleaf hydrangea"]},
                     "operator", 400)
        self.rejects("duplicate_label_name", "create-proof-order",
                     {"order_no": "X", "names": ["garden maple", "GARDEN MAPLE"]},
                     "operator", 400)
        self.rejects("unknown_catalog_name", "create-proof-order",
                     {"order_no": "X", "names": ["silk maple", "bigleaf hydrangea"]},
                     "operator", 404)
        self.rejects("invalid_field", "create-proof-order",
                     {"order_no": "X", "selection": "whatever"}, "operator", 400)
        self.rejects("not_found", "inspect-proof-order", {"order_no": "MISSING"}, "operator", 404)

        # Once the maple is stopped, a new order cannot select it as on sale.
        self.call("revise-taxon", {"code": "AC-002", "expected": 1, "state": "hold",
                                   "at": T0 + 10}, "admin")
        self.rejects("taxon_not_on_sale", "create-proof-order",
                     {"order_no": "PROOF-LATE", "names": ["garden maple", "fullmoon maple"],
                      "at": T0 + 11}, "operator", 409)

    def test_extra_same_name_copies_still_count_as_two_species(self):
        # The nursery may collect more same-named catalogue copies after seeding:
        # species count must stay tied to distinct taxon codes.
        with storage.transaction(self.database) as conn:
            extra = []
            for i in range(10):
                seq = 257 + i
                extra.append((f"ESC-{seq:04d}", CATALOG, seq, "fullmoon maple",
                              "fullmoon maple", "AC-002",
                              f"English Supply Catalogue 2026, extra copy FM-{i:03d}",
                              "catalogue", "approved", T0))
            for i in range(2):
                seq = 267 + i
                extra.append((f"ESC-{seq:04d}", CATALOG, seq, "garden maple",
                              "garden maple", "AC-002",
                              f"English Supply Catalogue 2026, extra garden copy GM-{i:02d}",
                              "catalogue", "approved", T0))
            conn.executemany(
                """INSERT INTO catalog_listings
                   (listing_id,catalog,seq,name,normalized,taxon,reference,source_kind,stance,approved_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""", extra)
        report = self.query()
        self.assertEqual(report["approved_sources"], 268)
        counts = {item["name"]: item["entry_count"] for item in report["names"]}
        self.assertEqual(counts["fullmoon maple"], 264)
        self.assertEqual(counts["garden maple"], 3)
        self.assertEqual(counts["bigleaf hydrangea"], 1)
        self.assertEqual(report["reported_name_count"], 3)
        self.assertEqual(report["covered_species_count"], 2)

    def test_rendered_labels_carry_names_taxon_sources_and_stop_state(self):
        self.open_pair("PROOF-RENDER", at=T0 + 1)
        self.call("create-proof-order",
                  {"order_no": "PROOF-RENDER-SHELF", "names": ["fullmoon maple", "bigleaf hydrangea"],
                   "at": T0 + 1}, "operator")
        rendered = self.call("render-proof-labels", {"order_no": "PROOF-RENDER", "at": T0 + 2}, "viewer")
        self.assertEqual([block["slot"] for block in rendered["print_layout"]], [1, 2])
        block1, block2 = rendered["print_layout"]
        text1 = "\n".join(block1["lines"])
        text2 = "\n".join(block2["lines"])
        self.assertIn("garden maple", text1)
        self.assertIn("种号: AC-002", text1)
        self.assertIn("ESC-0255", text1)
        self.assertIn("fullmoon maple", text1)  # side-by-side synonym
        self.assertIn("可照印", text1)
        self.assertIn("fullmoon maple", text2)
        self.assertIn("种号: AC-002", text2)
        self.assertIn("ESC-0001", text2)
        self.assertIn("garden maple", text2)

        self.call("revise-taxon", {"code": "AC-002", "expected": 1, "state": "hold",
                                   "at": T0 + 10}, "admin")
        after = self.call("render-proof-labels", {"order_no": "PROOF-RENDER", "at": T0 + 12}, "viewer")
        for block in after["print_layout"]:
            joined = "\n".join(block["lines"])
            self.assertIn("停用", joined)
            self.assertNotIn("可照印", joined)
        self.assertEqual(after["stopped_slots"], [1, 2])
        self.assertEqual(after["printable_slots"], [])
        # The shelf variant renders the hydrangea label as still printable.
        shelf = self.call("render-proof-labels",
                          {"order_no": "PROOF-RENDER-SHELF", "at": T0 + 12}, "viewer")
        hyd_text = "\n".join(shelf["print_layout"][1]["lines"])
        self.assertIn("bigleaf hydrangea", hyd_text)
        self.assertIn("种号: HY-005", hyd_text)
        self.assertIn("ESC-0256", hyd_text)
        self.assertIn("可照印", hyd_text)

    def test_query_to_sheet_keeps_order_memory_within_64_kib(self):
        query_body = {"catalog": CATALOG, "at": T0}
        order_body = {
            "order_no": "MEM-ORDER", "catalog": CATALOG, "at": T0 + 1,
            "names": ["garden maple", "fullmoon maple"],
        }
        tracemalloc.start(1)
        try:
            self.call("catalog-source-query", query_body, "operator")
            sheet = self.call("create-proof-order", order_body, "operator")
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(sheet["covered_species_count"], 2)
        self.assertLessEqual(
            peak, catalog_order.MEMORY_BUDGET_BYTES,
            f"query-to-sheet peak traced memory {peak} bytes exceeds 64 KiB",
        )

    def test_full_replay_episode_reports_every_story_check(self):
        with storage.transaction(self.database) as conn:
            episode = catalog_order.run_episode(conn)
        self.assertTrue(episode["all_checks_passed"], episode["story_checks"])
        self.assertLessEqual(episode["memory_peak_bytes"], catalog_order.MEMORY_BUDGET_BYTES)
        self.assertEqual(episode["initial_query"]["approved_sources"], 256)
