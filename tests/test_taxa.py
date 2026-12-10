"""Regression tests for taxa."""
from tests.desk import Desk


class TaxaTests(Desk):
    def test_records_seeded_accepted_name(self):
        row=self.call("inspect-taxon",{"code":"AC-001"})
        self.assertEqual(row["scientific"],"Acer palmatum")
        self.assertEqual(row["genus"],"Acer")
        self.assertEqual(row["family"],"Sapindaceae")
        self.assertTrue(row["orderable"])

    def test_rejects_display_name_as_binomial(self):
        payload={"code":"AC-900","scientific":"japanese maple","family":"Sapindaceae","at":1800000000}
        self.rejects("invalid_binomial","register-taxon",payload,"operator",400)
        browse=self.call("genus-candidates",{"genus":"Acer"})
        self.assertEqual([row["code"] for row in browse["entries"]],["AC-002","AC-001"])

    def test_accepts_infraspecific_draft(self):
        payload={"code":"AC-900","scientific":"Acer palmatum var. amoenum","family":"Sapindaceae","at":1800000000}
        result=self.call("register-taxon",payload,"operator")
        self.assertEqual(result["genus"],"Acer")
        record=self.call("taxon-revisions",{"code":"AC-900"},"operator")
        self.assertEqual(record["revisions"][0]["actor"],"operator")
        self.assertEqual(record["current"]["revision"],1)

    def test_rejects_retired_taxon_reentry(self):
        body={"code":"AC-001","expected":1,"at":1800000000,"state":"retired"}
        retired=self.call("revise-taxon",body,"admin")
        self.assertEqual(retired["revision"],2)
        self.rejects("retired_taxon","revise-taxon",{**body,"expected":2,"state":"active"},"admin")
        record=self.call("inspect-taxon",{"code":"AC-001"})
        self.assertFalse(record["orderable"])
        self.assertEqual(record["state"],"retired")

    def test_rejects_stale_taxon_revision(self):
        body={"code":"AC-001","expected":1,"at":1800000000,"state":"hold"}
        self.call("revise-taxon",body,"admin")
        self.rejects("taxon_revision","revise-taxon",{**body,"state":"active"},"admin")
        row=self.call("inspect-taxon",{"code":"AC-001"})
        self.assertEqual(row["state"],"hold")
        self.assertEqual(row["revision"],2)

    def test_tracks_signed_taxon_change(self):
        body={"code":"AC-001","expected":1,"at":1800000000,"state":"hold"}
        self.call("revise-taxon",body,"admin")
        diff=self.call("compare-taxon",{"code":"AC-001","from_revision":1,"to_revision":2},"operator")
        self.assertEqual(diff["changes"],{"state":["active","hold"]})
        self.assertEqual(diff["revisions"],[1,2])
        group=self.call("genus-candidates",{"genus":"ACER","state":"hold"})
        self.assertEqual([entry["code"] for entry in group["entries"]],["AC-001"])

    def test_keeps_revision_for_identical_mutation(self):
        body={"code":"AC-001","expected":1,"at":1800000000,"state":"active"}
        result=self.call("revise-taxon",body,"admin")
        self.assertEqual(result["revision"],1)
        report=self.call("taxon-revisions",{"code":"AC-001"},"operator")
        self.assertEqual(len(report["revisions"]),1)
        self.assertEqual(report["current"]["state"],"active")

    def test_rejects_registry_time_regression(self):
        body={"code":"AC-001","expected":1,"state":"hold","at":1799990000}
        self.rejects("old_clock","revise-taxon",body,"admin")
        self.assertEqual(self.call("inspect-taxon",{"code":"AC-001"})["state"],"active")

    def test_counts_pending_sheets_for_taxon_change(self):
        sheet={"sheet":"tracking-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",sheet,"operator")
        self.call("add-specimen",{**sheet,"taxon":"AC-001","proof":"ES-001","units":10},"operator")
        impact=self.call("taxon-export-impact",{"code":"AC-001"},"operator")
        self.assertEqual(impact["revision"],1)
        self.assertEqual(impact["sheets"],[{"stage":"draft","sheets":1}])
        self.assertEqual([item["locale"] for item in impact["languages"]],["en","es","ja","zh"])
        self.assertTrue(all(item["approved"]==1 for item in impact["languages"]))
        untouched=self.call("taxon-export-impact",{"code":"AC-002"},"operator")
        self.assertEqual(untouched["sheets"],[])
        self.assertEqual(untouched["languages"][0]["proofs"],3)
