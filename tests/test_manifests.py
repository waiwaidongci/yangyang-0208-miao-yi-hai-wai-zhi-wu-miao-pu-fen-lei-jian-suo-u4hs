"""Regression tests for manifests."""
from tests.desk import Desk


class ManifestsTests(Desk):
    def test_builds_signed_sheet_from_reviewed_japanese_label(self):
        request={"sheet":"sheet-1","target":"ja","at":1800000000}
        draft=self.call("open-identification-sheet",request,"operator")
        self.assertEqual(draft["edition"],1)
        listed=self.call("add-specimen",{**request,"taxon":"AC-001","proof":"JA-001","units":12},"operator")
        self.assertTrue(listed["all_current"])
        self.assertEqual(listed["lines"][0]["translation"],"イロハモミジ")
        signed=self.call("sign-identification-sheet",{**request,"at":1800000020},"admin")
        self.assertEqual(signed["stage"],"signed")
        self.assertEqual(signed["sealed"],1800000020)

    def test_rejects_mismatched_target_language(self):
        request={"sheet":"sheet-1","target":"ja","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        self.rejects("unverified_translation","add-specimen",{**request,"taxon":"AC-001","proof":"ES-001","units":2},"operator")
        view=self.call("inspect-identification-sheet",request,"operator")
        self.assertEqual(view["lines"],[])
        self.assertFalse(view["all_current"])

    def test_rejects_target_withdrawal_before_signature(self):
        request={"sheet":"sheet-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        self.call("add-specimen",{**request,"taxon":"AC-001","proof":"ES-001","units":3},"operator")
        self.call("adjudicate-name",{"proof":"ES-001","expected":2,"stance":"withdrawn",
                  "explanation":"Label was incorrectly linked","at":1800000001},"admin")
        view=self.call("inspect-identification-sheet",request,"operator")
        self.assertFalse(view["all_current"])
        self.assertIsNone(view["lines"][0]["translation"])
        self.assertEqual(view["lines"][0]["status"],"translation_changed")
        self.rejects("incomplete_sheet","sign-identification-sheet",request,"admin")

    def test_rejects_sheet_edit_after_signature(self):
        request={"sheet":"sheet-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        line={**request,"taxon":"AC-001","proof":"ES-001","units":3}
        self.call("add-specimen",line,"operator")
        self.call("sign-identification-sheet",request,"admin")
        self.rejects("sealed_sheet","add-specimen",{**line,"units":7},"operator")
        self.rejects("sealed_sheet","remove-specimen",line,"operator")
        self.assertEqual(self.call("inspect-identification-sheet",request,"operator")["lines"][0]["units"],3)

    def test_degrades_existing_line_after_taxon_hold(self):
        request={"sheet":"sheet-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        self.call("add-specimen",{**request,"taxon":"AC-001","proof":"ES-001","units":3},"operator")
        self.call("revise-taxon",{"code":"AC-001","expected":1,"state":"hold","at":1800000001},"admin")
        view=self.call("inspect-identification-sheet",request,"operator")
        self.assertFalse(view["all_current"])
        self.assertEqual(view["lines"][0]["status"],"taxon_hold")
        self.assertIsNone(view["lines"][0]["name"])

    def test_rejects_empty_identification_sheet(self):
        request={"sheet":"sheet-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        line={**request,"taxon":"AC-001","proof":"ES-001","units":3}
        self.call("add-specimen",line,"operator")
        after=self.call("remove-specimen",line,"operator")
        self.assertEqual(after["lines"],[])
        self.rejects("incomplete_sheet","sign-identification-sheet",request,"admin")

    def test_requires_latest_publication_in_buyer_handoff(self):
        request={"sheet":"sheet-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        line={**request,"taxon":"AC-001","proof":"ES-001","units":3}
        self.call("add-specimen",line,"operator")
        draft=self.call("compile-lexicon",{"at":1800000000},"operator")
        self.call("sign-lexicon",{"version":draft["version"],"at":1800000001},"admin")
        self.rejects("edition_changed","add-specimen",line,"operator")
        stale=self.call("inspect-identification-sheet",request,"operator")
        self.assertEqual(stale["lines"][0]["status"],"edition_changed")
        self.assertIsNone(stale["lines"][0]["translation"])

    def test_rejects_backdated_signature(self):
        request={"sheet":"sheet-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        self.call("add-specimen",{**request,"taxon":"AC-001","proof":"ES-001","units":3},"operator")
        self.rejects("signature_clock","sign-identification-sheet",{**request,"at":1799999999},"admin")
        self.assertEqual(self.call("inspect-identification-sheet",request,"operator")["stage"],"draft")

    def test_refreshes_all_lines_when_signed_proofs_unchanged(self):
        request={"sheet":"migrate-1","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        line={**request,"taxon":"AC-001","proof":"ES-001","units":12}
        first=self.call("add-specimen",line,"operator")
        draft=self.call("compile-lexicon",{"at":1800000000},"operator")
        self.call("sign-lexicon",{"version":draft["version"],"at":1800000001},"admin")
        stale=self.call("inspect-identification-sheet",request,"operator")
        self.assertFalse(stale["all_current"])
        current=self.call("refresh-identification-sheet",request,"operator")
        self.assertEqual(current["edition"],2)
        self.assertTrue(current["all_current"])
        self.assertEqual(current["lines"],first["lines"])

    def test_rejects_refresh_when_replacement_is_not_documented(self):
        request={"sheet":"migrate-2","target":"es","at":1800000000}
        self.call("open-identification-sheet",request,"operator")
        line={**request,"taxon":"AC-001","proof":"ES-001","units":12}
        self.call("add-specimen",line,"operator")
        self.call("adjudicate-name",{"proof":"ES-001","expected":2,"stance":"withdrawn",
                  "explanation":"Withdrawn trading label","at":1800000001},"admin")
        draft=self.call("compile-lexicon",{"at":1800000002},"operator")
        self.call("sign-lexicon",{"version":draft["version"],"at":1800000003},"admin")
        self.rejects("unverified_translation","refresh-identification-sheet",request,"operator")
        stale=self.call("inspect-identification-sheet",request,"operator")
        self.assertEqual(stale["edition"],1)
        self.assertEqual(stale["lines"][0]["units"],12)
        self.assertIsNone(stale["lines"][0]["translation"])
